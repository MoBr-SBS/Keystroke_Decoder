# User guide

This guide walks through every function of the Keyboard Acoustic Analyzer, in
the order you normally use them. For the theory behind each step see
[method.md](method.md).

**Contents**

1. [The window at a glance](#1-the-window-at-a-glance)
2. [Making a good recording](#2-making-a-good-recording)
3. [Loading or recording audio](#3-loading-or-recording-audio)
4. [Navigating and listening](#4-navigating-and-listening)
5. [Calibrating the detection](#5-calibrating-the-detection)
6. [Preparing the recording by hand](#6-preparing-the-recording-by-hand)
7. [Marking spaces and words](#7-marking-spaces-and-words)
8. [Grouping the sounds](#8-grouping-the-sounds)
9. [Checking the groups by ear](#9-checking-the-groups-by-ear)
10. [Getting the result](#10-getting-the-result)
11. [Saving your work](#11-saving-your-work)
12. [All shortcuts](#12-all-shortcuts)
13. [Troubleshooting](#13-troubleshooting)

---

## 1. The window at a glance

![Main window](images/main-window.png)

| Area | Content |
|---|---|
| **Toolbar** (top) | Open, Record, Save audio, playback buttons, zoom, *Follow playback*, Re-analyze |
| **Sidebar** (left) | All analysis settings: *Keystroke detection*, *Grouping*, *Output* |
| **Header** (top right) | File name, sample rate, duration and four tiles: keystrokes, distinct keys, spaces, words |
| **Edit bar** | Edit modes, *Snap to sound*, undo/redo, *Edits* menu |
| **Plot** | Waveform (top), loudness in dB with the threshold (bottom), orientation strip below |
| **Keystrokes** (bottom left) | Table of all keystrokes; click a row to hear it |
| **Index sequence** (bottom right) | The result and the copy/export buttons |

With **Live update** (bottom of the sidebar) every change of a setting
re-analyses the recording automatically after a short pause. Otherwise click
**Re-analyze** (F5).

---

## 2. Making a good recording

- Quiet room, no music, no fans if possible.
- Microphone (or phone) close to the keyboard, always in the same position.
- **Type a known text** for your experiments, so you can measure how good the
  result is. Count its characters including spaces.
- Type at a steady pace. Very fast typing makes keystrokes overlap.
- **Longer texts work better.** The language model needs enough letters to use
  letter frequencies (e.g. *e*, *t*, *a* are common in English). A paragraph is
  much better than a sentence.
- Avoid Shift, Backspace and Enter in the first experiments: they appear as
  extra numbers.

---

## 3. Loading or recording audio

- **Open** (Ctrl+O): WAV, MP3, OGG or FLAC. Stereo files are converted to mono.
- **Record** (Ctrl+R): records from the default microphone until you click
  **Stop recording**. Then **Save audio** (Ctrl+Shift+S) keeps it as WAV.

The header shows the sample rate, channels and duration. The analysis starts
automatically.

---

## 4. Navigating and listening

| Action | How |
|---|---|
| Zoom | Mouse wheel over the plot (around the mouse pointer), magnifier buttons, Ctrl + / Ctrl − |
| Scroll | Drag the plot, **Shift + wheel**, or a horizontal touchpad swipe |
| Show everything | Double-click the plot, ↔ button, or Ctrl+0 |
| Set the play cursor (green line) | Click in the plot (Navigate mode) |
| Play | **Play all**, **Play** (from the cursor), **Play visible**; **Stop** / Esc |
| Play / pause | **Space**; stopping leaves the cursor where playback stopped |
| Previous / next word | **Ctrl + ←** / **Ctrl + →** |

During playback an orange playhead moves through the plot; with **Follow
playback** the view scrolls along.

### The orientation strip

![Whole recording with orientation strip](images/full-recording.png)

The strip below the plot always shows the **whole recording** and is never
zoomed. The bright window is the part you currently see in the plot; the rest is
dimmed.

- **Drag the window** to scroll.
- **Drag one of its edges** to zoom.
- **Click** anywhere in the strip to jump there.
- The mouse wheel over the strip zooms the plot.

The green line is the play cursor, the orange line the playhead.

### Reading the markers

| Marker | Meaning |
|---|---|
| Coloured line with a number | A keystroke and its index; same colour = same index |
| White line with `␣` | A space-bar press |
| Dashed line | Added by hand, or a space found by sound |
| Red ✕ at the bottom | A keystroke you removed |

When you zoom out far, keystrokes become short ticks along the top edge, so the
waveform stays readable.

---

## 5. Calibrating the detection

Enter the number of characters you typed (including spaces) as **Expected
keystrokes**. The *Keystrokes* tile turns green with "✓ matches expected" when
the detected count is right.

![Settings](images/controls.png)

| Control | Effect | Too many detections? | Too few? |
|---|---|---|---|
| **dB threshold** | Only sounds louder than this count (0 dB = loudest point). You can also drag the red line in the loudness plot. | Raise it (e.g. −30 → −20 dB) | Lower it |
| **Sensitivity** | How much a peak has to stand out from its surroundings. | Lower it | Raise it |
| **Min distance** | Smallest gap between two keystrokes. Every key makes a *press* and a *release* sound ~50–150 ms apart; this keeps only the press. | Raise it | Lower it (fast typists) |

Below the controls you see how many peaks were found and how many were dropped
by the minimum distance. If many are dropped, you may be detecting key releases.

> **Tip:** First get the count roughly right with the sliders, then fix the last
> few mistakes by hand (next section). That is faster than searching for perfect
> slider values.

---

## 6. Preparing the recording by hand

![Edit modes](images/editing.png)

Choose an edit mode in the bar above the plot (or press **1–4**):

| Mode (key) | Click in the plot … |
|---|---|
| **Navigate** (1) | on a marker: listen to it; elsewhere: set the play cursor |
| **Add keystroke** (2) | where a keystroke was missed |
| **Remove** (3) | on a wrong marker (noise, release sound, double count) |
| **Mark space** (4) | on a marker to mark it as space bar; click again to unmark |

- **Snap to sound:** a new keystroke moves to the start of the loudest sound
  within ±40 ms of your click, so you do not have to hit it exactly. A short
  snippet is played so you can check it.
- **Right-click** in the plot opens the same actions as a menu.
- In the keystroke table, **Delete** removes the selected keystroke and **S**
  marks it as space.
- **Undo / redo:** Ctrl+Z / Ctrl+Y (or the arrow buttons).
- The text next to the undo buttons summarises your edits (e.g. "2 added ·
  1 removed · 12 spaces").

Your edits are stored as *times*, so they stay valid when you change the
detection settings afterwards.

---

## 7. Marking spaces and words

Spaces are the most valuable information for decoding: they reveal word lengths
and repeated words. The space bar is also the easiest key to recognise by ear:
it is deeper and louder.

**Fastest way:** press **Space** to play the recording and press **S** right
after you hear a space bar. The keystroke you just heard (within the last
0.8 s) is marked.

Other ways:

- **Mark space** mode (4): click the markers.
- **Find more spaces by sound** (sidebar, *Grouping*): mark two or three spaces
  by hand, then tick this option. Every keystroke that sounds like your marked
  spaces is treated as a space as well (shown dashed, "space (found)" in the
  table). Clicking a found space in *Mark space* mode rejects it.
- **Mark long pauses as word breaks** (sidebar, *Output*): every pause longer
  than the **Word gap** also separates words.

Every word (the keystrokes between two spaces or long pauses) is shaded in the
plot in alternating colours and labelled, e.g. `word 9 · 24 11 25`. The label
shows the part of the index sequence that belongs to this word. Use
**Ctrl + ← / →** to step through the words one by one and check them.

---

## 8. Grouping the sounds

| Setting | Meaning |
|---|---|
| **Number of clusters** | How many different sounds (keys) to look for. Use roughly the number of different keys in your text: about 20–30 for an English paragraph. |
| **Estimate automatically** | Tries 2–40 groups and picks the best by silhouette score. Good as a starting point. |
| **Features** | *MFCC* (recommended) describes the tone colour; *FFT* uses the raw spectrum. |
| **Algorithm** | *k-means* (recommended) or *agglomerative* (Ward). |
| **Window** | Which part of each keystroke is analysed, in ms after its start. Default 0–40 ms. Shorten it for fast typing. |

The tiles show how many distinct indices occur and how many clusters were used.

---

## 9. Checking the groups by ear

- Click a row in the **Keystrokes** table (or a marker in Navigate mode) to hear
  that keystroke.
- **Same index** plays every keystroke with the same index, one after another.
  If they all sound alike, the grouping works for that key.

This is also a good way to **document** the method in your project: record
which groups sound clean and which are mixed.

---

## 10. Getting the result

![Result](images/output.png)

- **Copy:** copies the sequence, e.g. `1 2 3 | 4 5 6 7 8`.
- **Copy with LLM prompt:** copies the sequence together with an explanation for
  a language model (what the numbers mean, that `|` separates words, that the
  mapping may contain errors). Paste it into ChatGPT, Claude or another model.
- **Export…:** saves the sequence as `.txt` or the keystroke table as `.csv`
  (number, time, index, peak dB, source, space), e.g. for a spreadsheet.

> **Tip:** If the language model struggles, tell it the language of the text,
> or a few letters you are sure of ("12 is probably *e*").

---

## 11. Saving your work

- **Edits → Save edits** (Ctrl+S) stores all manual corrections next to the
  audio file as `<file>.annotations.json`. When you open the same audio file
  again, they are loaded automatically.
- **Save edits as…** and **Load edits…** in the same menu let you choose another
  file; **Clear all edits** starts over.
- When you open another file or close the app with unsaved edits, you are
  asked whether to save them.
- The window title shows `•` while there are unsaved edits.

---

## 12. All shortcuts

| Key | Action |
|---|---|
| Ctrl+O | Open audio |
| Ctrl+R | Start / stop recording |
| Ctrl+Shift+S | Save audio as WAV |
| Space | Play / pause |
| Esc | Stop |
| Ctrl + / Ctrl − / Ctrl+0 | Zoom in / out / show all |
| Ctrl + ← / → | Previous / next word |
| 1 / 2 / 3 / 4 | Navigate / Add keystroke / Remove / Mark space |
| S | Mark the keystroke just heard (or the selected one) as space |
| Delete | Remove the selected keystroke |
| Ctrl+Z / Ctrl+Y | Undo / redo |
| Ctrl+S | Save edits |
| F5 | Re-analyze |

---

## 13. Troubleshooting

| Problem | Solution |
|---|---|
| Far too many keystrokes | Raise the dB threshold, lower the sensitivity, or raise the min distance (release sounds are being counted). |
| Far too few keystrokes | Lower the dB threshold or raise the sensitivity. Add single missing ones by hand. |
| Every letter gets its own number, nothing repeats | Too many clusters: lower *Number of clusters*. |
| Very different letters share a number | Too few clusters, or noisy recording: raise *Number of clusters*, try the other features/algorithm, or shorten the window. |
| *Find more spaces by sound* marks letters as spaces | Mark more real spaces, reject the wrong ones in *Mark space* mode, or turn the option off and mark spaces by hand. |
| No sound when playing | Check the default output device in Windows. |
| Recording does not start | Check the default microphone and the Windows microphone permission for Python. |
