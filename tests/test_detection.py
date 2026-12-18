import numpy as np
import pytest

from kaa.detection import (
    apply_min_distance,
    compute_rms_envelope,
    detect_keystrokes,
    sensitivity_to_prominence,
)
from helpers import SR, make_signal, make_typing

PRESSES = [0.5, 1.0, 1.4, 2.0, 2.7]


def test_envelope_is_zero_db_at_the_loudest_point():
    signal = make_typing(PRESSES)
    env = compute_rms_envelope(signal, SR)
    assert env.db.max() == pytest.approx(0.0)
    assert env.db.min() >= -120.0
    # The loudest point should be inside one of the press clicks.
    loudest = env.times[np.argmax(env.db)]
    assert min(abs(loudest - p) for p in PRESSES) < 0.02


def test_envelope_of_silence_is_floor():
    env = compute_rms_envelope(np.zeros(SR), SR)
    assert np.all(env.db == -120.0)


def test_min_distance_suppresses_release_sounds():
    signal = make_typing(PRESSES, release_delay_s=0.08)
    result = detect_keystrokes(signal, SR, threshold_db=-30, sensitivity=50, min_distance_ms=120)
    assert result.count == len(PRESSES)
    # Press + release were both candidates before the filter.
    assert result.n_candidates == 2 * len(PRESSES)
    # Onsets are placed at the start of each press (within a few ms).
    np.testing.assert_allclose(result.onset_times, PRESSES, atol=0.003)


def test_small_min_distance_counts_press_and_release():
    signal = make_typing(PRESSES, release_delay_s=0.08)
    result = detect_keystrokes(signal, SR, threshold_db=-30, sensitivity=50, min_distance_ms=30)
    assert result.count == 2 * len(PRESSES)


def test_threshold_removes_quiet_sounds():
    # Release clicks are about -8 dB relative to the press clicks.
    signal = make_typing(PRESSES, release_amplitude=0.4)
    result = detect_keystrokes(signal, SR, threshold_db=-4, sensitivity=50, min_distance_ms=10)
    assert result.count == len(PRESSES)


def test_noise_only_gives_no_keystrokes():
    signal = make_signal([], duration_s=2.0)
    result = detect_keystrokes(signal, SR, threshold_db=-3, sensitivity=0, min_distance_ms=100)
    assert result.count == 0


def test_apply_min_distance_keeps_first_of_close_pair():
    onsets = np.array([0, 50, 300, 320, 1000])
    kept = apply_min_distance(onsets, 100)
    assert onsets[kept].tolist() == [0, 300, 1000]


def test_sensitivity_mapping_is_monotonic():
    values = [sensitivity_to_prominence(s) for s in (0, 25, 50, 75, 100)]
    assert values == sorted(values, reverse=True)
    assert values[0] == pytest.approx(20.0)
    assert values[-1] == pytest.approx(1.0)
