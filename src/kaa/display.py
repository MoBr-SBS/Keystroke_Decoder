"""Fast reduction of long signals for drawing (no GUI dependency).

A screen is only a few thousand pixels wide, so drawing millions of samples is
slow and pointless. Like audio editors do, we precompute a *min/max pyramid*:
level 0 is the signal itself, every further level stores the minimum and
maximum of groups of ``factor`` values of the level below. To draw any time
range we pick the coarsest level that still has about one value per pixel and
only touch that small slice. Zooming and scrolling therefore stay fast even
for recordings that are many minutes long.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Overview:
    positions: np.ndarray  #: position of each point, in samples of the original signal
    minima: np.ndarray
    maxima: np.ndarray
    is_raw: bool  #: True if these are the original values (minima is maxima)


class MinMaxPyramid:
    def __init__(self, values: np.ndarray, factor: int = 8, min_length: int = 1024):
        values = np.asarray(values)
        self.length = len(values)
        self.levels: list[tuple[int, np.ndarray, np.ndarray]] = [(1, values, values)]
        mins = maxs = values
        size = 1
        while len(mins) > min_length:
            usable = len(mins) // factor * factor
            mins = mins[:usable].reshape(-1, factor).min(axis=1)
            maxs = maxs[:usable].reshape(-1, factor).max(axis=1)
            size *= factor
            self.levels.append((size, mins, maxs))

    def query(self, start: float, stop: float, max_points: int) -> Overview:
        """Values covering samples ``[start, stop)`` with at most about
        ``max_points`` points (min/max pairs, or raw values when zoomed in)."""
        start = int(max(0, np.floor(start)))
        stop = int(min(self.length, np.ceil(stop)))
        if stop <= start:
            empty = np.zeros(0)
            return Overview(empty, empty, empty, True)

        span = stop - start
        # Coarsest level that still has at least ~max_points values in the range.
        chosen = self.levels[0]
        for level in self.levels:
            if span / level[0] >= max_points:
                chosen = level
            else:
                break
        size, mins, maxs = chosen
        first, last = start // size, min(len(mins), -(-stop // size))
        if size == 1:
            positions = np.arange(first, last, dtype=float)
            raw = mins[first:last]
            return Overview(positions, raw, raw, True)
        lo, hi = mins[first:last], maxs[first:last]
        # The chosen level can still hold up to `factor` times too many values:
        # merge neighbours until we are close to max_points.
        group = max(1, len(lo) // max_points)
        if group > 1:
            usable = len(lo) // group * group
            lo = lo[:usable].reshape(-1, group).min(axis=1)
            hi = hi[:usable].reshape(-1, group).max(axis=1)
            size_out = size * group
        else:
            size_out = size
        positions = first * size + (np.arange(len(lo)) + 0.5) * size_out
        return Overview(positions, lo, hi, False)
