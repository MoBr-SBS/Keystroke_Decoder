# The method: from typing sounds to text

This document explains **how the Keyboard Acoustic Analyzer works** and **why
it works**, step by step. It is written for readers without a background in
signal processing; formulas are included for those who want the details.

**Contents**

1. [Background: keyboard acoustic emanations](#1-background-keyboard-acoustic-emanations)
2. [Overview of the pipeline](#2-overview-of-the-pipeline)
3. [Step 1: Loudness envelope](#3-step-1-loudness-envelope)
4. [Step 2: Finding the keystrokes](#4-step-2-finding-the-keystrokes)
5. [Step 3: Manual corrections](#5-step-3-manual-corrections)
6. [Step 4: A fingerprint for every sound](#6-step-4-a-fingerprint-for-every-sound)
7. [Step 5: Grouping similar sounds (unsupervised learning)](#7-step-5-grouping-similar-sounds-unsupervised-learning)
8. [Step 6: Spaces and words](#8-step-6-spaces-and-words)
9. [Step 7: Breaking the substitution cipher](#9-step-7-breaking-the-substitution-cipher)
10. [Where AI is used, and where it is not](#10-where-ai-is-used-and-where-it-is-not)
11. [Limitations and sources of error](#11-limitations-and-sources-of-error)
12. [Countermeasures](#12-countermeasures)
13. [Glossary](#13-glossary)
14. [Sources](#sources)

---

## 1. Background: keyboard acoustic emanations

A **side-channel attack** does not break a system directly (for example by
guessing a password). Instead it uses information that *leaks* as a side
effect: power consumption, electromagnetic radiation, timing, or **sound**.

Keyboards are noisy. When a key is pressed, the keycap hits the switch, the
switch hits the plate, and the plate vibrates. Each key does this at a
different place on the plate, so each key produces a slightly different sound,
a bit like hitting a table at different spots. Asonov and Agrawal showed in 2004
that these differences are large enough to tell keys apart with a computer.
Zhuang, Zhou and Tygar showed in 2005 that this even works **without any
training data**, by grouping similar sounds and using the statistics of the
English language. This project follows that second, simpler approach.

**Threat model:** an attacker has a recording of someone typing, for example
from a phone lying on the desk, a video call, or a hidden microphone. They do
not know which key makes which sound.

---

## 2. Overview of the pipeline

```mermaid
flowchart TD
    A[Audio recording] --> B["1 · Loudness envelope<br/><i>RMS in dB, every 1 ms</i>"]
    B --> C["2 · Keystroke detection<br/><i>peaks, threshold, min distance</i>"]
    C --> D["3 · Manual corrections<br/><i>add / remove / mark spaces</i>"]
    D --> E["4 · Features<br/><i>0–40 ms window → MFCC vector</i>"]
    E --> F["5 · Clustering<br/><i>k-means → index per keystroke</i>"]
    F --> G["6 · Sequence and words<br/><i>1 2 3 | 4 5 6 7 8</i>"]
    G --> H["7 · Language model<br/><i>substitution cipher → text</i>"]
```

Steps 1–6 run inside the app (code in `src/kaa/`); step 7 is done by pasting the
result into a language model. The following sections take the steps one by one.

---

## 3. Step 1: Loudness envelope

**Code:** `detection.compute_rms_envelope`

A recording is a long list of numbers (*samples*), typically 44,100 per second,
each describing the air pressure at one moment. Keystrokes are short, loud
bursts in this signal. To find them we first compute *how loud* the signal is
over time.

For every millisecond we take a 10 ms window around that moment and compute the
**RMS** (root mean square, the "average strength" of the signal):

$$
\text{RMS}(t) = \sqrt{\frac{1}{N}\sum_{n \in \text{window}(t)} x[n]^2}
$$

and convert it to **decibels** relative to the loudest moment of the recording:

$$
L(t) = 20 \cdot \log_{10}\frac{\text{RMS}(t)}{\max_\tau \text{RMS}(\tau)} \quad [\text{dB}]
$$

So **0 dB is the loudest point**, and quieter moments have negative values
(e.g. −40 dB). The decibel scale is logarithmic like human hearing, which makes
thresholds intuitive: every −20 dB means "10 times weaker".

*Implementation detail:* the sums are computed with a cumulative sum
(`sum(x[a:b]²) = csum[b] − csum[a]`), so a 10-minute recording takes only
milliseconds.

| Parameter | Value | Why |
|---|---|---|
| Window length | 10 ms | Short enough to separate keystrokes, long enough to smooth out single oscillations |
| Step (hop) | 1 ms | Gives an exact position for each keystroke |

---

## 4. Step 2: Finding the keystrokes

**Code:** `detection.detect_keystrokes`

![Loudness curve with threshold](images/word-regions.png)

*Lower panel: the loudness curve (white) and the threshold (red dashed line).
Every peak above the line is a candidate keystroke.*

### 4.1 Peaks above the threshold

A keystroke is a **local maximum** (peak) of the loudness curve that is

1. **louder than the dB threshold** (default −30 dB), and
2. **prominent enough**: it must stand out from its surroundings by a certain
   number of decibels. This is controlled by the *sensitivity* slider:

$$
\text{prominence} = 20\,\text{dB} - 19\,\text{dB} \cdot \frac{\text{sensitivity}}{100\,\%}
$$

At 0 % sensitivity a peak must rise 20 dB above its surroundings (only very
clear clicks count); at 100 % 1 dB is enough. The surroundings are a 300 ms
window around the peak. The peak search uses `scipy.signal.find_peaks`.

### 4.2 Moving back to the attack

The *maximum* of a click is not its *start*. Every peak is therefore moved back
to where its loudness begins to rise (the **attack**): we walk back millisecond
by millisecond as long as the loudness is within 10 dB of the peak, for at most
20 ms. The resulting position is the **onset** of the keystroke. All later
steps cut their windows from this onset, so every keystroke is aligned the same
way.

### 4.3 Press and release: the minimum distance

Every key makes **two sounds**: one when it is pressed and one when it is
released, about 50–150 ms later. Only the press is wanted. The *min distance*
filter (default 100 ms) goes through the onsets in time order and drops every
onset that comes less than 100 ms after the last kept one. Because the earlier
sound always wins, the press is kept and the release is dropped.

```
loudness  ▲   press        release      next press
          │    █             ▄            █
          │    █▄            █            █▄
          └────┴──────────────┴────────────┴──────► time
               kept   < 100 ms: dropped    kept
```

### 4.4 Calibration

Because the right values depend on the keyboard, microphone and room, the app
lets you enter the **number of expected keystrokes** (the length of the text you
typed) and shows when the detected count matches. Then the detection is
calibrated for this recording.

---

## 5. Step 3: Manual corrections

**Code:** `annotations.py`

Automatic detection is never perfect: a soft keystroke may be missed, a cough or
a chair noise may be detected. The app therefore lets you **prepare** the
recording by hand:

| Correction | Effect |
|---|---|
| **Add keystroke** | A click in the plot adds a keystroke. With *snap to sound* the position moves to the attack start of the loudest sound within ±40 ms (`detection.refine_onset`). |
| **Remove** | The detected keystroke is ignored from now on. |
| **Mark space** | The keystroke is the space bar (see [section 8](#8-step-6-spaces-and-words)). |

All corrections are stored as **times in seconds**, not as "keystroke number
17". That is important: if you later change the threshold, the list of detected
keystrokes is recomputed and the numbers change, but the times stay valid. A
correction applies to the detected keystroke within ±20 ms of its time.

The corrections are saved as a small JSON file next to the recording
(`recording.wav.annotations.json`) and loaded automatically the next time.

---

## 6. Step 4: A fingerprint for every sound

**Code:** `features.py`

To compare keystrokes, every keystroke sound is turned into a list of numbers, a
**feature vector**. Think of it as a fingerprint: similar sounds should have
similar fingerprints, and the fingerprint should *not* depend on how hard the
key was hit.

### 6.1 The window

From every onset a short window is cut out, by default **0–40 ms**. This covers
the "hit" of the key (the most key-specific part) and leaves out the release
and the next keystroke.

### 6.2 MFCC (default)

**MFCC** (Mel-Frequency Cepstral Coefficients) are the classic features for
describing sounds, used in speech recognition for decades. In simple terms they
describe the **tone colour** (timbre) of a sound: is it dull or bright, which
frequency ranges are strong?

How they are computed (`features.mfcc_vector`, using `librosa`):

```mermaid
flowchart LR
    A["40 ms window"] --> B["Short-time spectrum<br/>(FFT)"]
    B --> C["40 mel bands<br/>(frequency scale like the human ear)"]
    C --> D["Logarithm<br/>(loudness → dB)"]
    D --> E["Cosine transform (DCT)<br/>→ 21 coefficients c0…c20"]
    E --> F["drop c0, take mean and<br/>standard deviation over time"]
    F --> G["40 numbers"]
```

- **c0** describes the overall loudness. It is dropped, so a hard and a soft
  hit on the same key get the same fingerprint.
- **c1–c20** describe the shape of the spectrum: c1 roughly "dark vs. bright",
  higher coefficients finer details.
- The window is split into several short frames; for every coefficient the
  **mean** and the **standard deviation** over these frames are stored. This
  also captures how the sound *changes* during the 40 ms.

Result: **40 numbers per keystroke**.

### 6.3 FFT bands (alternative)

`features.fft_vector`: the magnitude spectrum of the window is computed with an
FFT and summarised in **64 logarithmically spaced bands up to 12 kHz**. The
values are converted to dB and the mean is subtracted (again removing
loudness). This is more direct than MFCC but more sensitive to noise.

---

## 7. Step 5: Grouping similar sounds (unsupervised learning)

**Code:** `clustering.py`

Now every keystroke is a point in a 40-dimensional space. Keystrokes of the
same key should lie close together. Finding these groups ("clusters") is a task
for **unsupervised machine learning**: the algorithm is *not* told which key is
which; it only looks for groups of similar points.

### 7.1 Scaling

Before clustering, the features are centred (mean removed) and divided by **one
common** standard deviation (`clustering._standardize`). The usual per-feature
scaling (each feature to standard deviation 1) was tested first and performed
much worse: it inflates features that contain only noise (for example empty
high-frequency bands) to the same weight as the meaningful ones. On synthetic
test data, the agreement with the true keys (adjusted Rand index) went from
0.45 to 1.0 with the common scaling.

### 7.2 k-means (default)

k-means splits the points into *k* groups:

1. Place *k* centres at random points.
2. Assign every point to its nearest centre.
3. Move every centre to the mean of its points.
4. Repeat 2–3 until nothing changes.

Mathematically it minimises the sum of squared distances of the points to
their group centres:

$$
\min \sum_{j=1}^{k} \sum_{x \in C_j} \lVert x - \mu_j \rVert^2
$$

Because the result depends on the random start, the algorithm is run 10 times
and the best result is kept (`n_init=10`, fixed `random_state=0` so results are
reproducible).

**Alternative: agglomerative clustering (Ward).** Starts with every point as its
own group and repeatedly merges the two groups whose merge increases the spread
the least. Deterministic, often good for small numbers of keystrokes.

### 7.3 How many groups?

*k* should be roughly the number of different keys typed (for an English
sentence often 20–30). If unknown, *Estimate automatically* tries every *k*
from 2 to 40 and picks the one with the best **silhouette score**, which
measures how much closer each point is to its own group than to the nearest
other group (from −1 = wrong to +1 = perfect).

### 7.4 Numbering

The groups are numbered **in order of first appearance**: the first keystroke
gets index 1, the next keystroke with a different sound gets 2, and so on
(`clustering.assign_indices`). The numbers themselves have no meaning; only
"same number = same sound" matters.

---

## 8. Step 6: Spaces and words

**Code:** `pipeline.analyze`, `sequence.py`

Word boundaries are extremely valuable for breaking the cipher: they reveal
word lengths and repeated words like *the*, *and*, *is*.

There are three ways to find them:

| Source | How |
|---|---|
| **Marked spaces** | You mark space-bar presses by hand. The space bar is usually the easiest key to recognise by ear: it is longer, deeper and louder. Fastest: play the recording and press **S** right after you hear it. |
| **Found by sound** | With *Find more spaces by sound*, all keystrokes are clustered, and every keystroke in the same group as one of your marked spaces is treated as a space too. Two or three examples are often enough. |
| **Long pauses** | Optionally, every pause longer than the *word gap* (default 500 ms) counts as a word boundary. |

Spaces are taken out of the clustering of the letters (they get index 0) and
become the separator `|` in the output. Everything between two separators is a
**word**; the app shades every word in the plot (`sequence.find_words`) so you
can check them visually.

![Word regions](images/editing.png)

---

## 9. Step 7: Breaking the substitution cipher

The output looks like this:

```
1 2 3 | 4 5 6 7 8 | 9 10 11 12 13 | 14 11 12 | 15 5 16 17 18 | ...
```

This is a **monoalphabetic substitution cipher**: every letter has been
replaced by a number. Such ciphers are broken with:

- **Letter frequencies:** in English, *e* (~12 %), *t* (~9 %), *a*, *o*, *i*,
  *n* are the most common letters. The most frequent number is probably *e*.
- **Word patterns:** a three-letter word that appears very often is probably
  *the*; a one-letter word is *a* or *I*; `1 2 3 3` has the pattern of *tell*,
  *ball*, *will*.
- **Context:** once a few letters are known, the rest follows from the words
  that make sense.

Language models are very good at this, because they have learned letter and
word statistics from huge amounts of text. *Copy with LLM prompt* wraps the
sequence in an explanation (see `config.LLM_PROMPT_TEMPLATE`) that tells the
model what the numbers mean and that the mapping may contain errors.

Longer texts are much easier to decode: a single sentence gives too few
statistics, a paragraph is often enough.

---

## 10. Where AI is used, and where it is not

| Part | Technique | "AI"? |
|---|---|---|
| Loudness, peaks, windows | Classic signal processing (fixed formulas) | No |
| MFCC / FFT features | Classic signal processing | No |
| Grouping (k-means, agglomerative) | **Unsupervised machine learning** (scikit-learn) | Machine learning, but no neural network |
| Choosing *k* (silhouette) | Statistics | No |
| Decoding the text | **Large language model**, outside the app | Yes |

The app runs completely offline. No data is sent anywhere; the language model is
only used if you paste the sequence into it yourself.

---

## 11. Limitations and sources of error

| Problem | Effect | What helps |
|---|---|---|
| Neighbouring keys sound alike | Two letters share a number (e.g. *w* and *x* in the screenshot) | More clusters; the language model can often still guess |
| One key, two groups | A letter appears under two numbers | Fewer clusters; listen with *Same index* |
| Background noise | False keystrokes, worse features | Quiet room, remove false keystrokes by hand |
| Fast typing | Keystrokes overlap, the release of one key falls into the window of the next | Shorter window (e.g. 0–25 ms), smaller min distance |
| Shift, Backspace, Enter | Extra numbers that are not letters | Remove them by hand, or mention them in the prompt |
| Short text | Not enough statistics to break the cipher | Type at least a few sentences |

Research systems reach much higher accuracy by **training** a neural network
on labelled recordings of the target keyboard (supervised learning). Harrison,
Toreini and Mehrnezhad (2023) report about 95 % accuracy from a phone recording.
This project deliberately uses the simpler unsupervised approach, which needs no
training data but is less accurate.

---

## 12. Countermeasures

- **Quiet keyboards** (e.g. membrane or "silent" switches) and soft desk mats
  reduce the signal.
- **Background noise** or white noise masks the keystrokes.
- **Muting the microphone** while typing passwords in video calls.
- **Password managers** and autofill avoid typing secrets at all.
- **Two-factor authentication** makes a captured password far less useful.
- **Random typing patterns** (e.g. typing in a different order and moving the
  cursor) break the word structure.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **Sample / sample rate** | One measured value of the audio signal; 44,100 samples per second is CD quality |
| **RMS** | Root mean square: average strength of a signal |
| **dB (decibel)** | Logarithmic loudness scale; here 0 dB = loudest point of the recording |
| **Onset** | The start of a keystroke sound |
| **Prominence** | How much a peak rises above its surroundings |
| **Feature vector** | A list of numbers describing one sound |
| **FFT** | Fast Fourier transform: splits a signal into its frequencies |
| **MFCC** | Mel-frequency cepstral coefficients: compact description of the tone colour |
| **Clustering** | Grouping similar data points without knowing the right answer |
| **k-means** | Clustering algorithm that finds *k* group centres |
| **Silhouette score** | Quality measure for a clustering (−1 … +1) |
| **Substitution cipher** | Encryption where every letter is replaced by another symbol |
| **Side channel** | Unintended leak of information (sound, power, timing …) |

---

## Sources

1. D. Asonov, R. Agrawal: *Keyboard Acoustic Emanations.* IEEE Symposium on
   Security and Privacy, 2004.
2. L. Zhuang, F. Zhou, J. D. Tygar: *Keyboard Acoustic Emanations Revisited.*
   ACM Conference on Computer and Communications Security (CCS), 2005.
   The unsupervised approach (clustering + language statistics) used here.
3. J. Harrison, E. Toreini, M. Mehrnezhad: *A Practical Deep Learning-Based
   Acoustic Side Channel Attack on Keyboards.* IEEE European Symposium on
   Security and Privacy Workshops, 2023.
4. B. McFee et al.: *librosa: Audio and Music Signal Analysis in Python.*
   Proceedings of the 14th Python in Science Conference, 2015. (MFCC computation)
5. F. Pedregosa et al.: *Scikit-learn: Machine Learning in Python.* Journal of
   Machine Learning Research 12, 2011. (k-means, agglomerative clustering,
   silhouette score)
