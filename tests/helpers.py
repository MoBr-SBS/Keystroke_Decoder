"""Synthetic test signals: simple "clicks" that imitate keystrokes."""

from __future__ import annotations

import numpy as np

SR = 22_050


def make_click(
    frequency: float,
    amplitude: float = 1.0,
    duration_ms: float = 30.0,
    decay_ms: float = 5.0,
    sample_rate: int = SR,
    seed: int = 0,
) -> np.ndarray:
    """An exponentially decaying tone with a little noise: a crude keystroke."""
    rng = np.random.default_rng(seed)
    t = np.arange(int(sample_rate * duration_ms / 1000)) / sample_rate
    tone = np.sin(2 * np.pi * frequency * t) + 0.2 * rng.standard_normal(len(t))
    return (amplitude * np.exp(-t / (decay_ms / 1000)) * tone).astype(np.float32)


def make_signal(
    events: list[tuple[float, np.ndarray]],
    duration_s: float,
    noise_level: float = 1e-3,
    sample_rate: int = SR,
    seed: int = 0,
) -> np.ndarray:
    """Place clicks at the given times on top of a quiet noise floor."""
    rng = np.random.default_rng(seed)
    signal = noise_level * rng.standard_normal(int(duration_s * sample_rate))
    for time_s, click in events:
        start = int(time_s * sample_rate)
        end = min(start + len(click), len(signal))
        signal[start:end] += click[: end - start]
    return signal.astype(np.float32)


def make_typing(
    press_times: list[float],
    release_delay_s: float = 0.08,
    release_amplitude: float = 0.4,
    duration_s: float | None = None,
) -> np.ndarray:
    """Each keystroke = loud press click + quieter release click shortly after."""
    events = []
    for i, t in enumerate(press_times):
        events.append((t, make_click(1500, 1.0, seed=i)))
        events.append((t + release_delay_s, make_click(1500, release_amplitude, seed=100 + i)))
    duration = duration_s if duration_s is not None else max(press_times) + 0.5
    return make_signal(events, duration)
