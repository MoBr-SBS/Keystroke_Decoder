# Code documentation

This document describes how the source code is organised, how data flows through
the program, and what each module does. It is meant for readers who want to
understand, check or extend the code. The method itself is explained in
[method.md](method.md).

**Contents**

1. [Design principles](#1-design-principles)
2. [Folder structure](#2-folder-structure)
3. [Layers and dependencies](#3-layers-and-dependencies)
4. [Data flow of one analysis](#4-data-flow-of-one-analysis)
5. [Core modules (`src/kaa/`)](#5-core-modules-srckaa)
6. [GUI modules (`src/kaa/gui/`)](#6-gui-modules-srckaagui)
7. [Threading: keeping the window responsive](#7-threading-keeping-the-window-responsive)
8. [Fast drawing of long recordings](#8-fast-drawing-of-long-recordings)
9. [File formats](#9-file-formats)
10. [Tests](#10-tests)
11. [How to extend the program](#11-how-to-extend-the-program)

---

## 1. Design principles

- **Analysis without GUI.** Every signal-processing module is plain Python +
  NumPy/SciPy/librosa/scikit-learn and does not import PyQt. It can be used from a
  script or a notebook and is tested without a screen.
- **One entry point for the GUI.** The GUI calls `pipeline.analyze()` and the
  functions of `audio_io`, nothing else from the analysis.
- **Immutable results.** An analysis produces a new `AnalysisResult` object; the
  GUI only displays it. Cheap changes (e.g. the word gap) create a modified copy
  with `dataclasses.replace` instead of re-running everything.
- **Settings in one place.** All defaults and constants live in `config.py`.
- **The UI never freezes.** Loading and analysing run in background threads
  (`QThreadPool`).
- **Clarity over cleverness.** Code is commented; names are descriptive.

---

## 2. Folder structure

```
Keystroke_Decoder/
├── main.py                    # entry point: adds src/ to the path and starts the GUI
├── requirements.txt           # dependencies for pip
├── pyproject.toml             # package metadata, pytest settings, "kaa" start command
├── src/kaa/                   # the package ("kaa" = keyboard acoustic analyzer)
│   ├── __init__.py            # version number
│   ├── config.py              # defaults, constants, AnalysisParams, LLM prompt
│   ├── audio_io.py            # load, save, record, play
│   ├── detection.py           # loudness envelope and keystroke detection
│   ├── annotations.py         # manual corrections and their JSON file
│   ├── features.py            # windows and feature vectors (MFCC, FFT)
│   ├── clustering.py          # k-means / agglomerative, number estimation, indices
│   ├── sequence.py            # index sequence, words, prompt, export
│   ├── pipeline.py            # runs all steps: analyze()
│   ├── display.py             # min/max pyramid for fast plotting
│   └── gui/
│       ├── main_window.py     # main window: toolbar, sidebar, editing, playback
│       ├── waveform_view.py   # interactive plot (pyqtgraph) and orientation strip
│       ├── widgets.py         # LabeledSlider, Card, StatTile
│       ├── theme.py           # colours, style sheet, painted icons
│       ├── worker.py          # background jobs (QRunnable)
│       └── qt_compat.py       # PyQt6 / PyQt5 compatibility layer
├── tests/                     # pytest tests with synthetic signals
└── docs/                      # this documentation and screenshots
```

---

## 3. Layers and dependencies

```mermaid
flowchart TB
    subgraph GUI["GUI layer (PyQt, pyqtgraph)"]
        MW[main_window.py]
        WV[waveform_view.py]
        W[widgets.py · theme.py · worker.py · qt_compat.py]
    end
    subgraph CORE["Analysis layer (no PyQt)"]
        P[pipeline.py]
        DET[detection.py]
        ANN[annotations.py]
        FEAT[features.py]
        CL[clustering.py]
        SEQ[sequence.py]
        DISP[display.py]
        IO[audio_io.py]
        CFG[config.py]
    end
    MW --> P
    MW --> IO
    MW --> ANN
    MW --> WV
    MW --> W
    WV --> DISP
    P --> DET
    P --> ANN
    P --> FEAT
    P --> CL
    P --> SEQ
    DET --> CFG
    FEAT --> CFG
    CL --> CFG
    SEQ --> CFG
```

Arrows mean "imports". There are no arrows from the analysis layer to the GUI
layer.

**External libraries**

| Library | Used for |
|---|---|
| NumPy | All numeric arrays |
| SciPy | `find_peaks` for the detection |
| librosa | MFCC computation, fallback for loading MP3/OGG |
| soundfile | Loading and saving WAV/FLAC/OGG |
| sounddevice | Recording and playback |
| scikit-learn | k-means, agglomerative clustering, silhouette score |
| PyQt6 / PyQt5 | Window, widgets, threads, clipboard |
| pyqtgraph | Fast interactive plots |

---

## 4. Data flow of one analysis

```mermaid
sequenceDiagram
    participant U as User
    participant MW as MainWindow
    participant T as Worker thread
    participant P as pipeline.analyze
    participant WV as WaveformView

    U->>MW: moves a slider / edits a keystroke
    MW->>MW: wait 300 ms (live update timer)
    MW->>T: start job n with params, annotations.copy()
    T->>P: analyze(samples, sr, params, annotations, cache)
    P-->>T: AnalysisResult
    T-->>MW: finished(job n, result)
    MW->>MW: ignore if a newer job exists
    MW->>WV: set_result(result)
    MW->>MW: update tiles, table, sequence
```

Inside `pipeline.analyze()`:

| # | Step | Function | Output |
|---|---|---|---|
| 1 | Loudness and peaks | `detection.detect_keystrokes` | `DetectionResult` (envelope, onset samples) |
| 2 | Apply manual edits | `Annotations.merge_onsets` | onsets + "is manual" flags |
| 3 | Peak loudness per keystroke | `detection.peak_db_at` | dB values for the table |
| 4 | Cut windows | `features.extract_windows` | array *(n, window length)* |
| 5 | Features | `FeatureCache.features` → `features.extract_features` | array *(n, 40)* |
| 6 | Spaces | `Annotations.marked_spaces` / `rejected_spaces` (+ clustering for "find more spaces") | space flags |
| 7 | Clustering | `clustering.cluster_features`, `estimate_n_clusters`, `assign_indices` | index per keystroke |
| 8 | Sequence and words | `rebuild_sequence` → `sequence.build_tokens`, `find_words` | tokens, text, words |

---

## 5. Core modules (`src/kaa/`)

### `config.py`

All defaults and constants (sample rate for recording, envelope window, attack
search, MFCC sizes, cluster limits, word padding, GUI timing …) plus:

- **`AnalysisParams`** (dataclass): every user setting of one analysis:
  `threshold_db`, `sensitivity`, `min_distance_ms`, `window_start_ms`,
  `window_end_ms`, `feature_method`, `n_clusters`, `auto_clusters`,
  `clustering_method`, `auto_spaces`, `word_gap_ms`, `use_word_gap`.
  `validate()` raises `ValueError` with a readable message for invalid values.
- **`LLM_PROMPT_TEMPLATE`**: the text around the sequence for *Copy with LLM
  prompt*.

### `audio_io.py`

| Name | Purpose |
|---|---|
| `AudioData(samples, sample_rate, source, path)` | Mono float samples plus metadata; `duration` property |
| `load_audio(path)` | Loads with soundfile, falls back to librosa (MP3 etc.), converts to mono |
| `save_wav(path, audio)` | Saves as 16-bit PCM WAV |
| `to_mono(samples)` | Averages the channels |
| `Recorder` | Microphone recording with a `sounddevice.InputStream` callback; `start()`, `stop()` → `AudioData` |
| `Player` | Playback that knows its current position (`position()`), used for the playhead and the **S** key |
| `AudioError` | Raised with a user-readable message |

`sounddevice` is imported lazily, so the analysis and the tests work on machines
without audio devices.

### `detection.py`

| Name | Purpose |
|---|---|
| `compute_rms_envelope(samples, sr)` | Moving RMS in dB (10 ms window, 1 ms hop) via cumulative sum → `Envelope` |
| `sensitivity_to_prominence(s)` | 0…100 % → 20…1 dB prominence |
| `detect_keystrokes(samples, sr, params)` | Peaks above threshold, attack start, min distance → `DetectionResult` |
| `apply_min_distance(onsets, min_samples)` | Keeps the earlier of two close onsets (press, not release) |
| `peak_db_at(envelope, onsets, sr)` | Loudest dB value after each onset |
| `refine_onset(samples, sr, time)` | Snap a click to the attack start of the loudest sound within ±40 ms |

### `annotations.py`

`Annotations` holds the user's corrections as four lists of **times in
seconds**: `added`, `removed`, `spaces`, `not_spaces`. A time matches a keystroke
within ±20 ms (`config.ANNOTATION_MATCH_MS`).

| Method | Purpose |
|---|---|
| `add_keystroke(t)`, `remove_keystroke(t, is_manual)` | Edit keystrokes (removing a manual one just deletes it from `added`) |
| `toggle_space(t, current)` | Cycles *none → marked → none*, or *found → rejected* |
| `mark_space(t)` | Always marks (used by the **S** key) |
| `merge_onsets(detected, sr)` | Detected onsets minus removed plus added → final onset list |
| `marked_spaces(times)`, `rejected_spaces(times)` | Boolean masks for the keystrokes |
| `save(path)`, `load(path)`, `to_dict()`, `from_dict()` | JSON file (validated when loading) |
| `copy()`, `is_empty()`, `summary()` | Undo stack, UI text |

`sidecar_path(audio_path)` gives `<audio file>.annotations.json`.

### `features.py`

| Name | Purpose |
|---|---|
| `extract_windows(samples, onsets, sr, start_ms, end_ms)` | Cuts one window per keystroke (zero-padded at the end of the file) |
| `mfcc_vector(window, sr)` | 20 MFCCs (c1–c20), mean and std over time → 40 values |
| `fft_vector(window, sr)` | 64 log-spaced bands up to 12 kHz, in dB, mean removed |
| `extract_features(windows, sr, method)` | Applies one of the above to every window |

### `clustering.py`

| Name | Purpose |
|---|---|
| `cluster_features(features, n_clusters, method)` | k-means (`n_init=10`, `random_state=0`) or Ward clustering after global scaling; *k* is capped at the number of keystrokes |
| `estimate_n_clusters(features, method)` | Tries 2…40 clusters, returns the best by silhouette score |
| `assign_indices(labels)` | Renumbers groups 1, 2, 3 … in order of first appearance |

### `sequence.py`

| Name | Purpose |
|---|---|
| `group_words(times, word_gap_s, is_space)` | Splits keystrokes into words (rows), at spaces and long pauses |
| `build_tokens(times, indices, word_gap_s, is_space)` | The sequence as a list like `[1, 2, '|', 3]` |
| `find_words(...)` | `Word` objects with number, rows, indices and **time range** (for the plot) |
| `format_tokens(tokens)` | `"1 2 | 3"` |
| `build_llm_prompt(text, n_keystrokes, n_distinct)` | Fills the prompt template |
| `save_text`, `export_keystrokes_csv` | Export |

`build_tokens` and `find_words` both use `group_words`, so the words in the plot
always match the `|` separators in the output.

### `pipeline.py`

| Name | Purpose |
|---|---|
| `Keystroke` | One row of the table: number, onset sample, time, peak dB, index, `is_manual`, `space` (`""`, `"marked"`, `"auto"`) |
| `AnalysisResult` | Everything produced by one analysis: params, detection, keystrokes, windows, features, cluster info, tokens, text, words. Properties `n_keystrokes`, `n_distinct`, `n_spaces`, `n_word_separators`; `word_at(t)` |
| `FeatureCache` | Remembers each keystroke's features by onset sample. After adding one keystroke only that one is computed again. Thread-safe (lock). |
| `analyze(samples, sr, params, annotations, cache)` | The full pipeline (section 4) |
| `rebuild_sequence(result, word_gap_ms, use_word_gap)` | Recomputes only sequence and words; used when the word gap changes |
| `llm_prompt(result)` | Prompt for the clipboard |
| `cluster_audio(result, index)` | Concatenates all keystrokes of one index with short gaps, for *Same index* |

### `display.py`

`MinMaxPyramid(values)` pre-computes minimum and maximum of the signal in blocks
of 8, 64, 512 … samples. `query(start, stop, max_points)` returns the coarsest
level that still has about two points per screen pixel. See
[section 8](#8-fast-drawing-of-long-recordings).

---

## 6. GUI modules (`src/kaa/gui/`)

### `main_window.py`, class `MainWindow`

The main window builds the layout and connects everything.

| Area | Key members |
|---|---|
| Toolbar | `_build_toolbar()`, actions for open, record, save, play, zoom, re-analyze |
| Sidebar | `LabeledSlider`s for the detection parameters, combo boxes for grouping, `live_checkbox` |
| Header tiles | `StatTile`s for keystrokes, distinct keys, spaces, words |
| Edit bar | Mode buttons (`set_mode`), snap checkbox, undo/redo, *Edits* menu |
| Plot | `WaveformView` (signals `clicked`, `contextRequested`, `thresholdChanged`) |
| Table / sequence | `QTableWidget` with keystrokes; sequence text and copy/export buttons |

Important behaviour:

- **Editing:** every edit goes through `_edit(change, message)`. It pushes a copy
  of the annotations on the undo stack, applies the change and starts a new
  analysis (`_after_annotation_change`).
- **Live update:** slider changes restart a 300 ms single-shot timer; the
  analysis runs when the user stops moving the slider.
- **Playback:** a `Player` plays the audio; a timer moves the playhead.
  `on_space_key()` uses the player position to find the keystroke just heard.
- **Words:** `goto_word(step)` moves the cursor and the view to the previous or
  next word (Ctrl+←/→).
- **Unsaved edits:** `_confirm_discard_edits()` asks before opening another file
  or closing.
- **Errors:** every failure is shown in a `QMessageBox` with a readable message.

### `waveform_view.py`, class `WaveformView`

The interactive plot, built with pyqtgraph.

| Part | Implementation |
|---|---|
| Waveform and loudness | Two linked plots (`wave_plot`, `db_plot`) with custom `_TimeViewBox`es: zoom/scroll only in time, Shift+wheel scrolls, clicks emit signals |
| Data curves | Drawn from `MinMaxPyramid`s for the visible range only (`_update_data`) |
| Keystroke markers | One `PlotCurveItem` per colour, `connect="pairs"`; short ticks when more than 200 are visible (`_draw_markers`) |
| Index labels | Pool of `TextItem`s, shown when ≤ 120 keystrokes are visible |
| Word regions | `BarGraphItem`s in two alternating colours; labels that shorten to fit (`_draw_words`, `_update_word_labels`) |
| Threshold | Draggable `InfiniteLine` → `thresholdChanged` |
| Cursor, playhead, highlight | `InfiniteLine`s and `LinearRegionItem`s |
| Orientation strip | Separate `PlotWidget` with an `_OverviewViewBox` that never zooms; its `LinearRegionItem` and the main view keep each other in sync (`_sync_overview_region`, `_on_overview_region_changed`) |

### Other GUI modules

| Module | Content |
|---|---|
| `widgets.py` | `LabeledSlider` (title, value box, slider; supports decimal steps such as 0.1 dB), `Card` (rounded panel with title), `StatTile` (number tile with sub-text and good/warning state) |
| `theme.py` | Colour constants, the Qt style sheet, `apply_theme(app)` (Fusion style, dark palette, font), `make_icon(name)` paints all toolbar icons with `QPainter` (no image files) and `cluster_color(index)` |
| `worker.py` | `Worker(QRunnable)` runs a function in the thread pool and reports `finished`, `failed` or `skipped` |
| `qt_compat.py` | Imports PyQt6 or PyQt5 and provides the enum constants that differ between them (`qt_enum`) |

---

## 7. Threading: keeping the window responsive

Loading a file and analysing it can take seconds. Both run in a
`QThreadPool` via `Worker`:

1. Every job gets an increasing **job id**.
2. Before a job runs, `should_run()` checks whether a newer analysis was
   requested meanwhile; outdated jobs are *skipped*.
3. When a job finishes, the result is used only if it belongs to the newest job.

The worker receives a **copy** of the annotations, so the user can keep editing
while an analysis runs. `FeatureCache` is shared between jobs and protected by a
lock. Qt signals deliver the results to the GUI thread, where all widgets are
updated.

---

## 8. Fast drawing of long recordings

A 2-minute recording at 44.1 kHz has 5.3 million samples, but the plot is only
about 1,200 pixels wide. Drawing every sample would be slow and pointless.

`MinMaxPyramid` stores, for blocks of 8, 64, 512 … samples, the minimum and the
maximum. To draw a range, the level with about two blocks per pixel is chosen,
and each block is drawn as a vertical line from its minimum to its maximum.
This looks exactly like drawing all samples, because no peak is lost. When
zoomed in far enough, the raw samples are drawn instead.

Further optimisations: markers are grouped into a few curves instead of
hundreds of separate lines; opaque colours and integer line widths use Qt's
fast drawing path.

| Version | Time per frame (2-minute recording) |
|---|---|
| matplotlib (first version) | 70–500 ms |
| pyqtgraph + pyramid (current) | 7–16 ms |

---

## 9. File formats

### Edits: `<audio file>.annotations.json`

```json
{
  "format": "keyboard-acoustic-analyzer annotations",
  "version": 1,
  "added": [12.34512],
  "removed": [3.20105],
  "spaces": [0.98021, 2.11873],
  "not_spaces": [5.40022]
}
```

All values are times in seconds. `not_spaces` are keystrokes that *Find more
spaces by sound* suggested and the user rejected. Unknown or malformed files are
rejected with an error message.

### Exports

- **Sequence** (`.txt`): the sequence text, e.g. `1 2 3 | 4 5 6 7 8`.
- **Keystroke table** (`.csv`): columns `number, time_s, index, peak_db,
  source, space`.

---

## 10. Tests

```powershell
python -m pytest
```

| File | Tests |
|---|---|
| `tests/helpers.py` | `make_click` (decaying sine burst at a given pitch), `make_signal`, `make_typing`: synthetic "keyboards" |
| `test_detection.py` | Envelope, peak detection, min distance (press kept, release dropped), threshold behaviour |
| `test_features.py` | Window extraction, feature shapes, independence from loudness |
| `test_clustering.py` | Clicks of the same pitch end up in the same group; numbering; estimation |
| `test_sequence.py` | Word gaps, spaces as separators, words and their time ranges, prompt |
| `test_annotations.py` | Adding, removing, spaces, saving/loading, snapping, the full pipeline with edits, feature cache |
| `test_display.py` | Min/max pyramid keeps every peak |

Because the "true" key of every synthetic click is known, the tests can check
that the clustering finds the right groups.

---

## 11. How to extend the program

| Idea | Where |
|---|---|
| A new feature type (e.g. spectral centroid) | Add a function in `features.py`, register it in `extract_features` and `config.FEATURE_METHODS` |
| A new clustering algorithm (e.g. DBSCAN, GMM) | `clustering.cluster_features` and `config.CLUSTERING_METHODS` |
| A different language for the LLM prompt | `config.LLM_PROMPT_TEMPLATE` |
| A new default value | `config.py` / `AnalysisParams` |
| Supervised mode (train on labelled keystrokes) | New module using the windows/features from `AnalysisResult`; the annotations file could store labels next to times |
| New edit actions | `Annotations` (data), `MainWindow._edit` (undo), `WaveformView` (display) |

Run `python -m pytest` after every change.
