"""Feature extraction: cut a short window after each keystroke onset and
describe its frequency content with a fixed-length vector.

Why frequency content?
----------------------
Every key sits at a different place on the keyboard plate, so it makes the
plate vibrate slightly differently. That difference shows up mainly in the
*spectrum* (which frequencies are present), not in the loudness. The features
below are therefore designed to ignore loudness: hitting a key harder should
not change its feature vector much.

Two methods are offered:

* **MFCC** (mel-frequency cepstral coefficients): a compact description of the
  spectral shape, widely used in speech recognition. Coefficient 0 (overall
  loudness) is dropped.
* **FFT spectrum**: the plain magnitude spectrum, summed into frequency bands,
  on a log scale and with its average removed (= loudness removed).
"""

from __future__ import annotations

import numpy as np

from . import config


def extract_windows(
    samples: np.ndarray,
    sample_rate: int,
    onset_samples: np.ndarray,
    start_ms: float,
    end_ms: float,
) -> np.ndarray:
    """Cut the window ``[onset + start_ms, onset + end_ms)`` for every onset.

    Returns an array of shape ``(n_onsets, window_length)``. Parts of a window
    that fall outside the recording are filled with zeros, so all windows have
    the same length.
    """
    if end_ms <= start_ms:
        raise ValueError("The analysis window must end after it starts.")
    samples = np.asarray(samples, dtype=np.float32)
    offset = int(round(start_ms * sample_rate / 1000.0))
    length = max(1, int(round((end_ms - start_ms) * sample_rate / 1000.0)))

    windows = np.zeros((len(onset_samples), length), dtype=np.float32)
    for row, onset in enumerate(np.asarray(onset_samples, dtype=int)):
        start = onset + offset
        stop = start + length
        # Clip to the recording and copy into the right place of the row.
        src_start, src_stop = max(start, 0), min(stop, len(samples))
        if src_stop > src_start:
            windows[row, src_start - start : src_stop - start] = samples[src_start:src_stop]
    return windows


def _next_power_of_two(n: int) -> int:
    return 1 << max(0, int(np.ceil(np.log2(max(n, 1)))))


def mfcc_vector(window: np.ndarray, sample_rate: int, n_mfcc: int = config.N_MFCC) -> np.ndarray:
    """MFCC feature vector of one window: mean and standard deviation over time
    of coefficients 1..n_mfcc (length ``2 * n_mfcc``)."""
    import librosa  # imported here because importing librosa is slow

    window = np.asarray(window, dtype=np.float32)
    # A 40 ms window is short, so use short FFT frames (about 10 ms at 44.1 kHz)
    # to still get several frames along time.
    n_fft = min(512, _next_power_of_two(len(window)))
    hop = max(1, n_fft // 4)
    mfcc = librosa.feature.mfcc(
        y=window,
        sr=sample_rate,
        n_mfcc=n_mfcc + 1,  # +1 because coefficient 0 is dropped below
        n_fft=n_fft,
        hop_length=hop,
        n_mels=config.N_MELS,
        fmax=sample_rate / 2,
    )
    mfcc = mfcc[1:]  # drop c0 = overall loudness
    return np.concatenate([mfcc.mean(axis=1), mfcc.std(axis=1)]).astype(np.float64)


def fft_vector(
    window: np.ndarray,
    sample_rate: int,
    n_bands: int = config.N_FFT_BANDS,
    max_frequency: float = config.FFT_MAX_FREQUENCY,
) -> np.ndarray:
    """Log-magnitude spectrum of one window, summed into ``n_bands`` bands.

    Steps: taper the window edges (Hann window) to avoid spectral leakage ->
    FFT -> power per frequency band -> log10 -> subtract the mean so that the
    overall loudness no longer matters.
    """
    window = np.asarray(window, dtype=np.float64)
    tapered = window * np.hanning(len(window))
    n_fft = max(256, _next_power_of_two(len(window)))
    power = np.abs(np.fft.rfft(tapered, n=n_fft)) ** 2
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sample_rate)

    top = min(max_frequency, sample_rate / 2)
    edges = np.linspace(0.0, top, n_bands + 1)
    # Which band does each FFT bin belong to? (-1 / n_bands = outside the range)
    band_of_bin = np.digitize(freqs, edges) - 1
    valid = (band_of_bin >= 0) & (band_of_bin < n_bands)
    band_power = np.bincount(band_of_bin[valid], weights=power[valid], minlength=n_bands)

    log_power = np.log10(band_power + 1e-12)
    return log_power - log_power.mean()


def extract_features(windows: np.ndarray, sample_rate: int, method: str = "mfcc") -> np.ndarray:
    """Compute one feature vector per window. Returns ``(n_windows, n_features)``."""
    if method == "mfcc":
        vector = mfcc_vector
    elif method == "fft":
        vector = fft_vector
    else:
        raise ValueError(f"Unknown feature method: {method!r}")

    if len(windows) == 0:
        return np.zeros((0, 0))
    return np.vstack([vector(w, sample_rate) for w in windows])
