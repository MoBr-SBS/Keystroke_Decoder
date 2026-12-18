"""Build the time-ordered index sequence, insert word-gap markers, and export.

Example output: ``7 3 12 3 | 7 3 9`` where ``|`` marks a pause that is longer
than the "word gap" setting.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np

from . import config

Token = int | str


def build_tokens(
    onset_times: Sequence[float],
    indices: Sequence[int],
    word_gap_s: float | None,
    is_space: Sequence[bool] | None = None,
    separator: str = config.WORD_SEPARATOR,
) -> list[Token]:
    """Return the indices in time order with word separators.

    A separator is inserted
    * for every keystroke flagged in ``is_space`` (the space bar itself), and
    * wherever the time between two consecutive keystrokes exceeds
      ``word_gap_s`` (pass None to ignore pauses).
    Separators never appear twice in a row, at the start or at the end.
    """
    indices = np.asarray(indices, dtype=int)
    tokens: list[Token] = []
    for group in group_words(onset_times, word_gap_s, is_space):
        if tokens:
            tokens.append(separator)
        tokens.extend(int(indices[row]) for row in group)
    return tokens


def group_words(
    onset_times: Sequence[float],
    word_gap_s: float | None,
    is_space: Sequence[bool] | None = None,
) -> list[list[int]]:
    """Split the keystrokes into words.

    Returns one list of keystroke positions (rows) per word, in time order.
    A word ends at a space keystroke or at a pause longer than ``word_gap_s``
    (None = ignore pauses). Space keystrokes themselves belong to no word.
    """
    onset_times = np.asarray(onset_times, dtype=float)
    spaces = np.zeros(len(onset_times), bool) if is_space is None else np.asarray(is_space, dtype=bool)
    if len(onset_times) != len(spaces):
        raise ValueError("onset_times and is_space must have the same length.")

    words: list[list[int]] = []
    current: list[int] = []
    previous_time = None
    for i in np.argsort(onset_times, kind="stable"):
        long_pause = (
            word_gap_s is not None
            and previous_time is not None
            and onset_times[i] - previous_time > word_gap_s
        )
        if (spaces[i] or long_pause) and current:
            words.append(current)
            current = []
        if not spaces[i]:
            current.append(int(i))
        previous_time = onset_times[i]
    if current:
        words.append(current)
    return words


@dataclass(frozen=True)
class Word:
    """One word of the sequence and the time range it covers."""

    number: int  #: 1-based position in the sequence
    rows: tuple[int, ...]  #: positions of its keystrokes in the keystroke list
    indices: tuple[int, ...]  #: cluster indices of its keystrokes
    start_s: float  #: shortly before its first keystroke
    end_s: float  #: shortly after its last keystroke

    @property
    def text(self) -> str:
        return format_tokens(self.indices)


def find_words(
    onset_times: Sequence[float],
    indices: Sequence[int],
    word_gap_s: float | None,
    is_space: Sequence[bool] | None = None,
    pad_before_s: float = config.WORD_PAD_BEFORE_S,
    pad_after_s: float = config.WORD_PAD_AFTER_S,
) -> list[Word]:
    """Words with their time ranges, e.g. for drawing them in the plot.

    A word's range starts a little before its first keystroke and ends a
    little after its last one (the sound continues after the onset), but
    never reaches more than halfway to the neighbouring keystroke.
    """
    times = np.asarray(onset_times, dtype=float)
    indices = np.asarray(indices, dtype=int)
    sorted_times = np.sort(times)
    words = []
    for number, rows in enumerate(group_words(times, word_gap_s, is_space), start=1):
        first, last = times[rows[0]], times[rows[-1]]
        before = sorted_times[sorted_times < first]
        after = sorted_times[sorted_times > last]
        pad0 = min(pad_before_s, (first - before[-1]) / 2) if len(before) else pad_before_s
        pad1 = min(pad_after_s, (after[0] - last) / 2) if len(after) else pad_after_s
        words.append(Word(
            number=number,
            rows=tuple(rows),
            indices=tuple(int(indices[r]) for r in rows),
            start_s=max(0.0, float(first - pad0)),
            end_s=float(last + pad1),
        ))
    return words


def format_tokens(tokens: Iterable[Token]) -> str:
    """Join tokens with spaces, e.g. ``"7 3 12 3 | 7 3 9"``."""
    return " ".join(str(token) for token in tokens)


def build_llm_prompt(sequence_text: str, n_keystrokes: int, n_distinct: int) -> str:
    """Wrap the sequence in an explanatory prompt for a language model."""
    return config.LLM_PROMPT_TEMPLATE.format(
        separator=config.WORD_SEPARATOR,
        n_keystrokes=n_keystrokes,
        n_distinct=n_distinct,
        sequence=sequence_text,
    )


def save_text(path: str | Path, text: str) -> None:
    """Write text to a UTF-8 file."""
    Path(path).write_text(text, encoding="utf-8")


def export_keystrokes_csv(path: str | Path, rows: Iterable[Sequence]) -> None:
    """Write a keystroke table: one row per keystroke
    ``(number, time_s, index, peak_db, source, space)``."""
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["number", "time_s", "index", "peak_db", "source", "space"])
        for number, time_s, index, peak_db, source, space in rows:
            writer.writerow([number, f"{time_s:.4f}", index, f"{peak_db:.2f}", source, space])
