import numpy as np
import pytest

from kaa import config
from kaa.features import extract_features, extract_windows, fft_vector, mfcc_vector
from helpers import SR, make_click


def test_windows_have_equal_length_and_are_zero_padded():
    samples = np.arange(1, 1001, dtype=np.float32)  # never 0, so padding is visible
    sr = 1000  # 1 sample per ms makes the arithmetic easy
    windows = extract_windows(samples, sr, np.array([0, 500, 990]), start_ms=-5, end_ms=15)
    assert windows.shape == (3, 20)
    # First window starts 5 samples before the signal -> 5 zeros in front.
    assert np.all(windows[0, :5] == 0) and windows[0, 5] == 1
    # Middle window is fully inside the signal.
    np.testing.assert_array_equal(windows[1], samples[495:515])
    # Last window runs past the end -> zeros at the back.
    assert np.all(windows[2, 15:] == 0) and windows[2, 14] == 1000


def test_invalid_window_raises():
    with pytest.raises(ValueError):
        extract_windows(np.zeros(100), 1000, np.array([10]), start_ms=10, end_ms=5)


@pytest.mark.parametrize("vector_fn", [mfcc_vector, fft_vector])
def test_features_ignore_loudness(vector_fn):
    click = make_click(2000)
    quiet = vector_fn(0.5 * click, SR)
    loud = vector_fn(click, SR)
    np.testing.assert_allclose(quiet, loud, atol=1e-3)


@pytest.mark.parametrize("vector_fn", [mfcc_vector, fft_vector])
def test_features_separate_different_sounds(vector_fn):
    low_a = vector_fn(make_click(800, seed=1), SR)
    low_b = vector_fn(make_click(800, seed=2), SR)
    high = vector_fn(make_click(5000, seed=3), SR)
    # Two clicks of the same "key" are closer to each other than to another key.
    assert np.linalg.norm(low_a - low_b) < np.linalg.norm(low_a - high)


def test_feature_matrix_shapes():
    windows = np.vstack([make_click(f)[: int(0.04 * SR)] for f in (500, 1000, 3000)])
    mfcc = extract_features(windows, SR, "mfcc")
    fft = extract_features(windows, SR, "fft")
    assert mfcc.shape == (3, 2 * config.N_MFCC)
    assert fft.shape == (3, config.N_FFT_BANDS)
    assert np.all(np.isfinite(mfcc)) and np.all(np.isfinite(fft))
    assert extract_features(np.zeros((0, 10)), SR, "mfcc").shape[0] == 0


def test_unknown_feature_method_raises():
    with pytest.raises(ValueError):
        extract_features(np.zeros((1, 100)), SR, "wavelets")
