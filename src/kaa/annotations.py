"""Manual corrections ("annotations") that prepare a recording for analysis.

Automatic detection is never perfect, and some keys, especially the space bar,
are easy to recognise by ear. The user can therefore:

* **add** keystrokes the detector missed,
* **remove** detected keystrokes that are not real (noise, double counts),
* **mark spaces**: keystrokes that are the space bar, and
* reject automatically found spaces ("not a space").

All corrections are stored as *times in seconds*, not as list positions. When
the detection settings change, the list of detected keystrokes changes too, but
a correction still applies to whatever keystroke lies at (almost) the same
time. A tolerance of a few milliseconds absorbs tiny onset shifts.

This module is pure Python/numpy (no GUI) and can be saved as JSON next to the
audio file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import config

#: Two times closer than this are considered the same keystroke (seconds).
MATCH_TOLERANCE_S = config.ANNOTATION_MATCH_MS / 1000.0

FILE_VERSION = 1

# Space state of a keystroke.
SPACE_NONE = ""
SPACE_MARKED = "marked"  #: marked by the user
SPACE_AUTO = "auto"  #: found automatically (sounds like the marked spaces)


def _nearest(values: list[float], time_s: float, tolerance: float = MATCH_TOLERANCE_S) -> int | None:
    """Position of the value closest to ``time_s`` if within ``tolerance``."""
    if not values:
        return None
    distances = np.abs(np.asarray(values) - time_s)
    best = int(np.argmin(distances))
    return best if distances[best] <= tolerance else None


def _near_any(times: np.ndarray, marks: list[float], tolerance: float = MATCH_TOLERANCE_S) -> np.ndarray:
    """Boolean mask: which ``times`` lie within ``tolerance`` of any mark."""
    times = np.asarray(times, dtype=float)
    if not marks or len(times) == 0:
        return np.zeros(len(times), dtype=bool)
    marks_arr = np.asarray(marks, dtype=float)
    return np.min(np.abs(times[:, None] - marks_arr[None, :]), axis=1) <= tolerance


@dataclass
class Annotations:
    added: list[float] = field(default_factory=list)  #: manual keystroke onsets
    removed: list[float] = field(default_factory=list)  #: deleted detected keystrokes
    spaces: list[float] = field(default_factory=list)  #: keystrokes marked as space
    not_spaces: list[float] = field(default_factory=list)  #: rejected auto spaces

    # ------------------------------------------------------------- basics

    def copy(self) -> "Annotations":
        return Annotations(list(self.added), list(self.removed), list(self.spaces), list(self.not_spaces))

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.spaces or self.not_spaces)

    def summary(self) -> str:
        return (f"{len(self.added)} added, {len(self.removed)} removed, "
                f"{len(self.spaces)} spaces marked")

    # ------------------------------------------------------------ editing

    def add_keystroke(self, time_s: float) -> None:
        """Add a keystroke at ``time_s`` (undoes a removal at the same place)."""
        index = _nearest(self.removed, time_s)
        if index is not None:
            del self.removed[index]
        if _nearest(self.added, time_s) is None:
            self.added.append(float(time_s))
            self.added.sort()

    def remove_keystroke(self, time_s: float, is_manual: bool) -> None:
        """Remove the keystroke at ``time_s``.

        A manual keystroke is simply deleted again; a detected one is
        remembered as "removed" so it stays gone after re-analysis.
        """
        if is_manual:
            index = _nearest(self.added, time_s)
            if index is not None:
                del self.added[index]
        elif _nearest(self.removed, time_s) is None:
            self.removed.append(float(time_s))
            self.removed.sort()
        for marks in (self.spaces, self.not_spaces):
            index = _nearest(marks, time_s)
            if index is not None:
                del marks[index]

    def toggle_space(self, time_s: float, current: str) -> str:
        """Change the space state of the keystroke at ``time_s``.

        ``current`` is its state in the latest analysis. Returns the new state:
        not a space -> marked space; marked -> not a space;
        auto space -> rejected (not a space).
        """
        if current == SPACE_MARKED:
            index = _nearest(self.spaces, time_s)
            if index is not None:
                del self.spaces[index]
            return SPACE_NONE
        if current == SPACE_AUTO:
            self.not_spaces.append(float(time_s))
            return SPACE_NONE
        index = _nearest(self.not_spaces, time_s)
        if index is not None:
            del self.not_spaces[index]
        self.spaces.append(float(time_s))
        self.spaces.sort()
        return SPACE_MARKED

    def mark_space(self, time_s: float) -> None:
        """Mark the keystroke at ``time_s`` as space (never unmarks)."""
        index = _nearest(self.not_spaces, time_s)
        if index is not None:
            del self.not_spaces[index]
        if _nearest(self.spaces, time_s) is None:
            self.spaces.append(float(time_s))
            self.spaces.sort()

    # ------------------------------------------------------ applying them

    def merge_onsets(self, detected_samples: np.ndarray, sample_rate: int) -> tuple[np.ndarray, np.ndarray]:
        """Combine detected onsets with the manual corrections.

        Returns ``(onset_samples, is_manual)`` sorted by time. Detected onsets
        are dropped if they were removed or if a manual keystroke sits at the
        same place (the manual one wins).
        """
        detected_samples = np.asarray(detected_samples, dtype=int)
        detected_times = detected_samples / sample_rate
        drop = _near_any(detected_times, self.removed) | _near_any(detected_times, self.added)
        kept = detected_samples[~drop]
        manual = np.round(np.asarray(self.added, dtype=float) * sample_rate).astype(int)

        onsets = np.concatenate([kept, manual])
        is_manual = np.concatenate([np.zeros(len(kept), bool), np.ones(len(manual), bool)])
        order = np.argsort(onsets, kind="stable")
        return onsets[order], is_manual[order]

    def marked_spaces(self, onset_times: np.ndarray) -> np.ndarray:
        """Mask of keystrokes the user marked as space."""
        return _near_any(onset_times, self.spaces)

    def rejected_spaces(self, onset_times: np.ndarray) -> np.ndarray:
        """Mask of keystrokes the user said are *not* spaces."""
        return _near_any(onset_times, self.not_spaces)

    # ------------------------------------------------------------- files

    def to_dict(self) -> dict:
        def rounded(values):
            return [round(v, 5) for v in values]

        return {
            "format": "keyboard-acoustic-analyzer annotations",
            "version": FILE_VERSION,
            "added": rounded(self.added),
            "removed": rounded(self.removed),
            "spaces": rounded(self.spaces),
            "not_spaces": rounded(self.not_spaces),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Annotations":
        def times(key):
            values = data.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, (int, float)) for v in values):
                raise ValueError(f"Invalid annotation file: '{key}' must be a list of numbers.")
            return sorted(float(v) for v in values)

        return cls(times("added"), times("removed"), times("spaces"), times("not_spaces"))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "Annotations":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Could not read the annotation file:\n{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("Invalid annotation file.")
        return cls.from_dict(data)


def sidecar_path(audio_path: str | Path) -> Path:
    """Default annotation file for an audio file: ``typing.wav`` ->
    ``typing.wav.annotations.json``."""
    audio_path = Path(audio_path)
    return audio_path.with_name(audio_path.name + ".annotations.json")
