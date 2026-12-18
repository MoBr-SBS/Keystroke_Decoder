# Keyboard Acoustic Analyzer

**Can you find out what someone typed just by listening to the keyboard?**

The Keyboard Acoustic Analyzer is a desktop application (Python + PyQt) built
for a school IT-security project on **keyboard acoustic emanations**. It takes a
recording of someone typing, finds every keystroke, groups keystrokes that
*sound alike*, and turns the recording into a sequence of numbers. A language
model can then often reconstruct the original text from that sequence.

![Main window of the Keyboard Acoustic Analyzer](docs/images/main-window.png)

<sub>Screenshot: a synthetic recording of the sentence "the quick brown fox jumps
over the lazy dog …". The shaded bands are words; the coloured numbers are the
sound groups ("indices") of the keystrokes.</sub>

> [!IMPORTANT]
> **Ethics.** Use this tool only with your own recordings, or with recordings of
> people who have explicitly agreed. Recording other people's typing without
> their consent is an invasion of privacy and may be illegal.

---

## Contents

- [The idea in 30 seconds](#the-idea-in-30-seconds)
- [Features](#features)
- [Screenshots](#screenshots)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Keyboard and mouse](#keyboard-and-mouse)
- [Documentation](#documentation)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Limitations](#limitations)

---

## The idea in 30 seconds

Every key on a keyboard sounds slightly different: it sits at a different
position on the plate, has a different spring and hits the case at a different
angle. A microphone can pick up these differences.

```mermaid
flowchart LR
    A["🎙️ Recording"] --> B["Find keystrokes<br/>(loudness peaks)"]
    B --> C["Describe each sound<br/>(MFCC fingerprint)"]
    C --> D["Group similar sounds<br/>(k-means clustering)"]
    D --> E["Number sequence<br/>1 2 3 | 4 5 6 7 8"]
    E --> F["🤖 Language model<br/>the quick ..."]
```

The app never learns which key is which. It only knows that all keystrokes with
the same number *sound the same*. The result is a **substitution cipher**:

```
1 2 3 | 4 5 6 7 8 | 9 10 11 12 13 | 14 11 12 | 15 5 16 17 18
t h e   q u i c k   b  r  o  w  n   f  o  x   j  u  m  p  s
```

Letter frequencies and word patterns (for example `1 2 3` appearing again and
again → *the*) let a language model break this cipher, just like a classic
cryptogram puzzle. (Notice the mistake: *w* and *x* both got the number 12.
Errors like this are normal.)

A full explanation of every step is in **[docs/method.md](docs/method.md)**.

---

## Features

| | |
|---|---|
| **Audio input** | Load WAV, MP3, OGG or FLAC, or record directly from the microphone. Save recordings as WAV. |
| **Fast, smooth plot** | Waveform and loudness curve with mouse-wheel zoom and drag scrolling, even for long recordings (~10 ms per frame). |
| **Orientation strip** | A fixed overview of the whole recording below the plot. The bright window shows where you are; drag it to scroll. |
| **Keystroke detection** | Adjustable dB threshold (also draggable in the plot), sensitivity and minimum distance. An *expected keystrokes* field tells you when the count matches. |
| **Manual preparation** | Add missed keystrokes (they snap to the sound), remove false ones, and mark space-bar presses, even live while listening by pressing **S**. Undo/redo and saving included. |
| **Word view** | Words between spaces are shaded and labelled (`word 3 · 9 10 11 12 13`). Jump between words with **Ctrl+←/→**. |
| **Sound grouping** | MFCC or FFT features, k-means or agglomerative clustering, fixed or automatically estimated number of groups. |
| **Listening tools** | Play the whole file, the visible part, a single keystroke, or every keystroke of one group in a row. |
| **Output** | Copy the sequence, copy it together with a ready-made prompt for a language model, or export it as `.txt` / `.csv`. |

---

## Screenshots

| Words and editing | Whole recording |
|---|---|
| ![Word regions and edit modes](docs/images/editing.png) | ![Whole recording with orientation strip](docs/images/full-recording.png) |
| Words are shaded in alternating colours. White markers are space-bar presses. Edit modes sit above the plot. | Zoomed out, keystrokes become short ticks and the overview strip shows the whole recording. |

| Settings | Result |
|---|---|
| ![Detection and grouping settings](docs/images/controls.png) | ![Keystroke table and index sequence](docs/images/output.png) |
| Detection, grouping and output settings. | Every keystroke with its index, and the finished sequence. |

> **Adding your own screenshots:** put PNG files into
> [`docs/images/`](docs/images/) and link them like
> `![Description](docs/images/my-screenshot.png)`. The file
> [docs/images/README.md](docs/images/README.md) lists the existing images and
> has tips for good screenshots.

<!--
  Space for screenshots of your own experiments, for example:

  ### My first real recording
  ![My recording](docs/images/my-recording.png)
-->

---

## Installation

Requires **Python 3.10 or newer** (tested with 3.12 on Windows).

```powershell
git clone <repository-url>
cd Keystroke_Decoder
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

PyQt6 is preferred. If only PyQt5 is available, replace `PyQt6` with `PyQt5` in
`requirements.txt`; the app detects which one is installed. Set
`KAA_QT_API=pyqt5` to force PyQt5 when both are installed.

## Quick start

```powershell
python main.py
```

1. **Open** a recording (Ctrl+O) or **Record** one (Ctrl+R). Type a known
   sentence, so you can check the result later.
2. Enter the number of characters you typed as **Expected keystrokes**, and move
   the **dB threshold** until the *Keystrokes* tile turns green.
3. **Clean up:** zoom in, add missed keystrokes (key **2**), remove wrong ones
   (key **3**). Then play the recording and press **S** right after each space
   bar you hear.
4. Set **Number of clusters** to roughly the number of different keys you used.
5. Click **Copy with LLM prompt** and paste it into a chat with a language
   model.

The complete walkthrough with all options is in the
**[user guide](docs/user-guide.md)**.

## Keyboard and mouse

| Input | Action |
|---|---|
| Mouse wheel | Zoom around the mouse pointer |
| Drag, Shift + wheel | Scroll |
| Double-click | Show the whole recording |
| Right-click | Edit menu (add, remove, mark space) |
| **Space** | Play / pause |
| **S** | Mark the keystroke you just heard (or the selected one) as space |
| **1 2 3 4** | Edit mode: Navigate, Add keystroke, Remove, Mark space |
| **Ctrl + ← / →** | Previous / next word |
| **Delete** | Remove the selected keystroke |
| **Ctrl+Z / Ctrl+Y** | Undo / redo |
| **Ctrl+S** | Save your edits next to the audio file |
| **F5** | Re-analyze |

---

## Documentation

The [`docs/`](docs/) folder explains the project in depth:

| Document | Content |
|---|---|
| [docs/method.md](docs/method.md) | **The method:** background, every processing step with formulas and parameters, why it works, limitations, countermeasures, sources |
| [docs/user-guide.md](docs/user-guide.md) | **User guide:** every function of the app, step by step, with tips for good recordings |
| [docs/architecture.md](docs/architecture.md) | **Code documentation:** structure, data flow, every module, threading, file formats, how to extend the program |

---

## Project structure

```
├── main.py              # start the app
├── src/kaa/             # signal processing and analysis (no GUI code)
│   └── gui/             # PyQt user interface
├── tests/               # automated tests with synthetic keystroke sounds
└── docs/                # documentation and screenshots
```

The analysis modules do not import PyQt, so they can be tested and reused
without the GUI. See [docs/architecture.md](docs/architecture.md) for details.

## Testing

```powershell
python -m pytest
```

The tests generate synthetic "keystrokes" (short decaying clicks at different
pitches) and check detection, features, clustering, editing and the output
sequence. No sound card or screen is needed.

## Limitations

- Keys that sit next to each other sound very similar and are often grouped
  together. Expect a partly wrong sequence; the language model has to cope with
  that.
- Background noise, music, a different keyboard or microphone position change
  the sounds. Each recording is analysed on its own: nothing is learned across
  recordings.
- Shift, Backspace and other non-letter keys appear as numbers of their own.
- This is a teaching tool. Research attacks use trained neural networks and
  reach much higher accuracy (see the sources in
  [docs/method.md](docs/method.md#sources)).
