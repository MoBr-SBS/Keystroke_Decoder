"""Audio input and output: loading files, mono conversion, saving, recording
and playback.

This module has no GUI dependency. ``sounddevice`` (which needs the PortAudio
library and a sound card) is imported lazily, so the rest of the package and
the unit tests also work on machines without any audio hardware.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import config


class AudioError(Exception):
    """Raised when audio cannot be loaded, saved, recorded or played."""


@dataclass
class AudioData:
    """A mono audio signal together with its sample rate."""

    samples: np.ndarray  #: 1-D float32 array, values roughly in [-1, 1]
    sample_rate: int  #: samples per second (Hz)
    source: str  #: file name, or "Recording"
    path: str | None = None  #: full file path (None for unsaved recordings)

    @property
    def duration(self) -> float:
        """Length of the signal in seconds."""
        if self.sample_rate <= 0:
            return 0.0
        return len(self.samples) / self.sample_rate


# ---------------------------------------------------------------------------
# Conversion helpers
# ---------------------------------------------------------------------------


def to_mono(samples: np.ndarray) -> np.ndarray:
    """Convert a signal to mono by averaging its channels.

    Accepts shape ``(n,)`` (already mono) or ``(n, channels)``.
    """
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim == 1:
        return arr
    if arr.ndim == 2:
        return arr.mean(axis=1).astype(np.float32)
    raise AudioError(f"Unexpected audio array shape: {arr.shape}")


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def load_audio(path: str | Path) -> AudioData:
    """Load an audio file (WAV, MP3, OGG, FLAC) and convert it to mono.

    ``soundfile`` is tried first (fast, exact). If it cannot decode the file,
    ``librosa`` is used as a fallback (it can use additional decoders).
    The original sample rate is kept.
    """
    path = Path(path)
    if not path.is_file():
        raise AudioError(f"File not found:\n{path}")
    if path.suffix.lower() not in config.SUPPORTED_EXTENSIONS:
        allowed = ", ".join(config.SUPPORTED_EXTENSIONS)
        raise AudioError(f"Unsupported file type '{path.suffix}'. Supported: {allowed}")

    samples: np.ndarray | None = None
    sample_rate = 0
    errors: list[str] = []

    try:
        import soundfile as sf

        data, sample_rate = sf.read(str(path), dtype="float32", always_2d=False)
        samples = to_mono(data)
    except Exception as exc:  # noqa: BLE001 - any decoder error -> try fallback
        errors.append(f"soundfile: {exc}")

    if samples is None:
        try:
            import librosa

            data, sample_rate = librosa.load(str(path), sr=None, mono=True)
            samples = np.asarray(data, dtype=np.float32)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"librosa: {exc}")

    if samples is None:
        raise AudioError("The file could not be decoded:\n" + "\n".join(errors))
    if samples.size == 0:
        raise AudioError("The file does not contain any audio samples.")

    # Replace NaN/inf (corrupt files) so later math does not break.
    samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)
    return AudioData(samples=samples, sample_rate=int(sample_rate), source=path.name, path=str(path))


def save_wav(path: str | Path, audio: AudioData) -> None:
    """Save audio as a 16-bit PCM WAV file."""
    try:
        import soundfile as sf

        sf.write(str(path), audio.samples, audio.sample_rate, subtype="PCM_16")
    except Exception as exc:  # noqa: BLE001
        raise AudioError(f"Could not save the file:\n{exc}") from exc


# ---------------------------------------------------------------------------
# Recording and playback (sounddevice)
# ---------------------------------------------------------------------------


def _sounddevice():
    """Import sounddevice lazily and turn import problems into AudioError."""
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:
        raise AudioError(
            "Audio playback/recording is not available.\n"
            f"The 'sounddevice' package or the PortAudio library could not be loaded: {exc}"
        ) from exc
    return sd


class Recorder:
    """Records from the default microphone until :meth:`stop` is called.

    ``sounddevice`` calls :meth:`_callback` from its own audio thread with
    small blocks of samples; we simply collect those blocks in a list.
    """

    def __init__(self, sample_rate: int = config.RECORD_SAMPLE_RATE, channels: int = 1):
        self.sample_rate = sample_rate
        self.channels = channels
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        """Open the microphone and start collecting samples."""
        sd = _sounddevice()
        self._chunks = []
        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:  # noqa: BLE001 - PortAudioError, no device, ...
            self._stream = None
            raise AudioError(
                "Could not access the microphone.\n"
                "Check that a microphone is connected and that this application is "
                f"allowed to use it (Windows: Settings > Privacy > Microphone).\n\nDetails: {exc}"
            ) from exc

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ARG002
        with self._lock:
            self._chunks.append(indata.copy())

    def elapsed_seconds(self) -> float:
        """Length of the audio recorded so far."""
        with self._lock:
            n = sum(len(chunk) for chunk in self._chunks)
        return n / self.sample_rate

    def stop(self) -> AudioData:
        """Stop recording and return everything recorded as mono audio."""
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if chunks:
            samples = to_mono(np.concatenate(chunks, axis=0))
        else:
            samples = np.zeros(0, dtype=np.float32)
        return AudioData(samples=samples, sample_rate=self.sample_rate, source="Recording")


def play(samples: np.ndarray, sample_rate: int) -> None:
    """Play samples on the default output device (non-blocking).

    Any sound that is still playing is stopped first.
    """
    sd = _sounddevice()
    try:
        sd.stop()
        sd.play(np.asarray(samples, dtype=np.float32), sample_rate)
    except Exception as exc:  # noqa: BLE001
        raise AudioError(f"Playback failed:\n{exc}") from exc


def stop_playback() -> None:
    """Stop any sound that is currently playing (silently ignores errors)."""
    try:
        _sounddevice().stop()
    except Exception:  # noqa: BLE001
        pass


class Player:
    """Plays audio and remembers *where in the recording* the playback is.

    ``sounddevice`` plays in the background without reporting progress, so we
    note the start time and compute the position from the elapsed wall-clock
    time. That is accurate enough to draw a moving playhead.
    """

    def __init__(self) -> None:
        self._started_at: float | None = None
        self._origin_s: float | None = None
        self._length_s = 0.0

    def play(self, samples: np.ndarray, sample_rate: int, origin_s: float | None = None) -> None:
        """Play ``samples``. ``origin_s`` is the time in the recording where
        they start (None if they do not belong to one place, e.g. a cluster)."""
        play(samples, sample_rate)
        self._started_at = time.monotonic()
        self._origin_s = origin_s
        self._length_s = len(samples) / sample_rate

    def _elapsed(self) -> float | None:
        if self._started_at is None:
            return None
        elapsed = time.monotonic() - self._started_at
        return elapsed if elapsed < self._length_s else None

    def is_playing(self) -> bool:
        return self._elapsed() is not None

    def position(self) -> float | None:
        """Current playback position in the recording (s), or None."""
        elapsed = self._elapsed()
        if elapsed is None or self._origin_s is None:
            return None
        return self._origin_s + elapsed

    def stop(self) -> None:
        stop_playback()
        self._started_at = None
