import numpy as np

from kaa.display import MinMaxPyramid


def test_zoomed_in_returns_raw_samples():
    values = np.arange(100_000, dtype=float)
    ov = MinMaxPyramid(values).query(500, 700, max_points=2000)
    assert ov.is_raw
    np.testing.assert_array_equal(ov.maxima, values[500:700])
    np.testing.assert_array_equal(ov.positions, np.arange(500, 700))


def test_zoomed_out_is_small_and_keeps_extremes():
    values = np.zeros(1_000_000)
    values[654_321] = 5.0
    values[123_456] = -3.0
    ov = MinMaxPyramid(values).query(0, len(values), max_points=2000)
    assert not ov.is_raw
    assert 1000 <= len(ov.maxima) <= 2 * 2000
    assert ov.maxima.max() == 5.0 and ov.minima.min() == -3.0
    # Positions are in samples of the original signal.
    assert abs(ov.positions[np.argmax(ov.maxima)] - 654_321) < 1000


def test_range_is_clipped_to_signal():
    pyramid = MinMaxPyramid(np.ones(10))
    assert len(pyramid.query(-5, 50, 100).positions) == 10
    assert len(pyramid.query(20, 30, 100).positions) == 0
