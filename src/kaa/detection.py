"""Keystroke detection: loudness envelope, peak (onset) detection and the
minimum-distance filter.

How it works, step by step
--------------------------
1. **Loudness envelope.** We slide a short window (10 ms) over the signal and
   compute the RMS ("root mean square") energy inside it every 1 ms. RMS is a
   good measure of how loud a short piece of sound is.
2. **Decibels relative to the maximum.** The RMS values are converted to
   decibels with ``20 * log10(rms / max_rms)``. The loudest moment of the
   recording becomes 0 dB, everything else is negative (e.g. -30 dB is about
   1/30 of the loudest amplitude).
3. **Candidate peaks.** A keystroke is a short burst of sound, i.e. a local
   maximum of the envelope. We use :func:`scipy.signal.find_peaks` and keep only
   peaks that are (a) above the dB threshold and (b) sufficiently *prominent*,
   i.e. stand out from their surroundings. The "sensitivity" control sets how
   much prominence is required.
4. **Onset refinement.** The peak of the envelope lies a few milliseconds after
   the moment the key was actually hit. We walk back from the peak to where
   the sound starts (the "attack") and call that the onset.
5. **Minimum distance.** A keystroke makes *two* sounds: the press and, about
   50-150 ms later, the release. Walking through the onsets in time order we
   drop every onset that follows the previously kept one too closely. This
   keeps the press and discards its release.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

from . import config


@dataclass
class Envelope:
    """Moving RMS loudness of a signal, in dB relative to its loudest point."""

    times: np.ndarray  #: time (s) of each envelope value (window centre)
    db: np.ndarray  #: loudness in dB, 0 dB = loudest point
    centers: np.ndarray  #: sample index of each window centre
    frame_length: int  #: RMS window length in samples
    hop_length: int  #: distance between two envelope values in samples


@dataclass
class DetectionResult:
    """Everything the detection step found (and what the GUI needs to plot it)."""

    envelope: Envelope
    threshold_db: float
    onset_samples: np.ndarray  #: sample index of each detected keystroke
    onset_times: np.ndarray  #: time (s) of each detected keystroke
    peak_db: np.ndarray  #: peak loudness (dB) of each detected keystroke
    n_candidates: int  #: number of peaks before the min-distance filter

    @property
    def count(self) -> int:
        return len(self.onset_samples)


def compute_rms_envelope(
    samples: np.ndarray,
    sample_rate: int,
    frame_ms: float = config.RMS_FRAME_MS,
    hop_ms: float = config.RMS_HOP_MS,
) -> Envelope:
    """Compute the moving RMS loudness of ``samples`` in dB (0 dB = maximum).

    The mean of the squared signal inside each window is computed with a
    cumulative sum, which is fast even for long recordings:
    ``sum(x[a:b]**2) == csum[b] - csum[a]``.
    """
    samples = np.asarray(samples, dtype=np.float64)
    n = len(samples)
    frame = max(1, int(round(sample_rate * frame_ms / 1000.0)))
    hop = max(1, int(round(sample_rate * hop_ms / 1000.0)))

    if n == 0:
        empty = np.zeros(0)
        return Envelope(empty, empty, np.zeros(0, dtype=int), frame, hop)

    # Cumulative sum of the squared samples (with a leading 0).
    csum = np.concatenate(([0.0], np.cumsum(samples**2)))

    # Window i is centred on sample centers[i] and spans [start, end).
    centers = np.arange(0, n, hop)
    starts = np.clip(centers - frame // 2, 0, n)
    ends = np.clip(centers - frame // 2 + frame, 0, n)
    lengths = np.maximum(ends - starts, 1)

    mean_square = (csum[ends] - csum[starts]) / lengths
    rms = np.sqrt(np.maximum(mean_square, 0.0))

    # Convert to dB relative to the loudest window: 0 dB = maximum.
    reference = rms.max()
    if reference <= 0:  # completely silent signal
        db = np.full(len(rms), config.DB_FLOOR)
    else:
        with np.errstate(divide="ignore"):
            db = 20.0 * np.log10(rms / reference)
        db = np.maximum(db, config.DB_FLOOR)

    return Envelope(
        times=centers / sample_rate,
        db=db,
        centers=centers,
        frame_length=frame,
        hop_length=hop,
    )


def sensitivity_to_prominence(sensitivity: float) -> float:
    """Map the sensitivity control (0..100 %) to a required peak prominence in dB.

    0 % -> a peak must rise 20 dB above its surroundings (only very clear clicks),
    100 % -> 1 dB is enough (almost every bump counts).
    """
    s = float(np.clip(sensitivity, 0.0, 100.0)) / 100.0
    high = config.PROMINENCE_AT_MIN_SENSITIVITY
    low = config.PROMINENCE_AT_MAX_SENSITIVITY
    return high - (high - low) * s


def apply_min_distance(onset_samples: np.ndarray, min_distance_samples: int) -> np.ndarray:
    """Return the positions (indices into ``onset_samples``) that survive the
    minimum-distance filter.

    Onsets are processed in time order. An onset is kept only if it is at least
    ``min_distance_samples`` after the last *kept* onset. Because the earlier
    sound wins, the press of a key is kept and its release is discarded.
    """
    onset_samples = np.asarray(onset_samples)
    kept: list[int] = []
    last_kept = None
    for i in np.argsort(onset_samples, kind="stable"):
        position = onset_samples[i]
        if last_kept is None or position - last_kept >= max(min_distance_samples, 1):
            kept.append(int(i))
            last_kept = position
    return np.asarray(kept, dtype=int)


def _find_attack_start(db: np.ndarray, peak: int, lookback_frames: int) -> int:
    """Walk back from a peak to the first envelope frame of its attack.

    We go back frame by frame while the loudness stays within
    ``ATTACK_DROP_DB`` of the peak, but at most ``lookback_frames`` frames.
    """
    limit = max(0, peak - lookback_frames)
    floor = db[peak] - config.ATTACK_DROP_DB
    i = peak
    while i > limit and db[i - 1] >= floor:
        i -= 1
    return i


def peak_db_at(envelope: Envelope, onset_samples: np.ndarray, sample_rate: int,
               window_ms: float = config.PEAK_WINDOW_MS) -> np.ndarray:
    """Peak loudness (dB) of each keystroke: the maximum of the envelope from
    the onset to ``window_ms`` after it."""
    if len(envelope.db) == 0:
        return np.full(len(onset_samples), config.DB_FLOOR)
    hop = envelope.hop_length
    width = max(1, int(round(sample_rate * window_ms / 1000.0 / hop)))
    peaks = []
    for onset in np.asarray(onset_samples, dtype=int):
        first = min(max(onset // hop, 0), len(envelope.db) - 1)
        peaks.append(float(envelope.db[first : first + width + 1].max()))
    return np.asarray(peaks)


def refine_onset(samples: np.ndarray, sample_rate: int, time_s: float,
                 search_ms: float = config.SNAP_SEARCH_MS) -> float:
    """Snap a roughly clicked time to the start of the nearest sound.

    Used when the user adds a keystroke by hand: we look for the loudest
    moment within ``search_ms`` around the click and walk back to the start of
    its attack, exactly like the automatic detection does.
    """
    n = len(samples)
    margin = int(round(sample_rate * (search_ms + config.ATTACK_LOOKBACK_MS + config.RMS_FRAME_MS) / 1000.0))
    start = max(0, int(time_s * sample_rate) - margin)
    stop = min(n, int(time_s * sample_rate) + margin)
    if stop - start < 3:
        return float(np.clip(time_s, 0.0, n / sample_rate))

    env = compute_rms_envelope(samples[start:stop], sample_rate)
    frame_times = start / sample_rate + env.times
    in_search = np.abs(frame_times - time_s) <= search_ms / 1000.0
    if not np.any(in_search):
        return float(time_s)
    candidates = np.flatnonzero(in_search)
    peak = int(candidates[np.argmax(env.db[candidates])])
    lookback = max(1, int(round(sample_rate * config.ATTACK_LOOKBACK_MS / 1000.0 / env.hop_length)))
    onset_frame = _find_attack_start(env.db, peak, lookback)
    leading_edge = env.frame_length - env.frame_length // 2
    onset_sample = start + env.centers[onset_frame] + leading_edge
    return float(min(onset_sample, n - 1) / sample_rate)


def detect_keystrokes(
    samples: np.ndarray,
    sample_rate: int,
    threshold_db: float,
    sensitivity: float,
    min_distance_ms: float,
) -> DetectionResult:
    """Detect keystroke onsets in a mono signal (see the module docstring)."""
    envelope = compute_rms_envelope(samples, sample_rate)
    db = envelope.db
    hop = envelope.hop_length

    empty_int = np.zeros(0, dtype=int)
    if len(db) < 3:
        return DetectionResult(envelope, threshold_db, empty_int, np.zeros(0), np.zeros(0), 0)

    # Step 3: local maxima above the threshold that stand out enough.
    prominence_window = max(3, int(round(sample_rate * config.PROMINENCE_WINDOW_MS / 1000.0 / hop)))
    peaks, _ = find_peaks(
        db,
        height=threshold_db,
        prominence=sensitivity_to_prominence(sensitivity),
        wlen=prominence_window,
    )

    # Step 4: move each onset from the envelope peak back to the attack start.
    # The window of frame i covers samples [center - frame/2, center + frame/2),
    # so the moment the sound enters it is at its *leading edge*.
    lookback = max(1, int(round(sample_rate * config.ATTACK_LOOKBACK_MS / 1000.0 / hop)))
    leading_edge = envelope.frame_length - envelope.frame_length // 2
    onset_frames = np.array([_find_attack_start(db, p, lookback) for p in peaks], dtype=int)
    onset_samples = np.clip(
        envelope.centers[onset_frames] + leading_edge, 0, max(len(samples) - 1, 0)
    ).astype(int)

    # Step 5: suppress release sounds / double counts.
    min_distance_samples = int(round(sample_rate * min_distance_ms / 1000.0))
    keep = apply_min_distance(onset_samples, min_distance_samples)

    onset_samples = onset_samples[keep]
    peak_db = db[peaks[keep]] if len(keep) else np.zeros(0)
    return DetectionResult(
        envelope=envelope,
        threshold_db=threshold_db,
        onset_samples=onset_samples,
        onset_times=onset_samples / sample_rate,
        peak_db=peak_db,
        n_candidates=len(peaks),
    )
