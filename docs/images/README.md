# Screenshots

Images used in the README and the documentation. The current ones were taken
from a **synthetic** recording (the sentence "the quick brown fox jumps over the
lazy dog …" generated as clicks of different pitch), so they contain no real
typing.

| File | Shows | Used in |
|---|---|---|
| `main-window.png` | The whole window, zoomed into the first words | README, user guide |
| `editing.png` | Plot card with edit modes, word regions and orientation strip | README, user guide, method |
| `word-regions.png` | Waveform and loudness curve with threshold and word regions | method |
| `full-recording.png` | Whole recording zoomed out, with the orientation strip | README, user guide |
| `controls.png` | Sidebar with all settings | README, user guide |
| `output.png` | Keystroke table and index sequence | README, user guide |

## Adding your own screenshots

1. Take the screenshot, e.g. with **Win + Shift + S** (Snipping Tool), and save
   it as PNG in this folder. Use lowercase names with hyphens, e.g.
   `my-first-recording.png`.
2. Link it in a Markdown file. From the main README:

   ```markdown
   ![What the screenshot shows](docs/images/my-first-recording.png)
   ```

   From a file inside `docs/`:

   ```markdown
   ![What the screenshot shows](images/my-first-recording.png)
   ```

3. To replace an existing image, just save your file under the same name.

The main README has a commented-out block at the end of the *Screenshots*
section where you can add images of your own experiments.

**Tips:** maximise the window first; zoom into a few words so the markers and
labels are readable; make sure no real passwords or private text are visible in
the sequence; keep each image below ~1 MB.
