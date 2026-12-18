"""Default parameters and constants used throughout the application.

Everything that a user might want to tune lives in :class:`AnalysisParams`.
Fixed implementation constants (frame sizes, value ranges for the GUI, ...)
are module-level constants below.
"""

from __future__ import annotations

from dataclasses import dataclass

APP_NAME = "Keyboard Acoustic Analyzer"

# ---------------------------------------------------------------------------
# Audio input / output
# ---------------------------------------------------------------------------

#: File extensions offered in the "Load audio file" dialog.
SUPPORTED_EXTENSIONS = (".wav", ".mp3", ".ogg", ".flac")

#: Sample rate used for microphone recordings (Hz).
RECORD_SAMPLE_RATE = 44_100

#: Number of min/max buckets used to draw a long waveform quickly.
WAVEFORM_DISPLAY_BUCKETS = 4_000

# ---------------------------------------------------------------------------
# Loudness envelope (detection.py)
# ---------------------------------------------------------------------------

#: Length of the moving RMS window (ms). Short enough to separate keystrokes,
#: long enough to smooth out the individual oscillations of a click.
RMS_FRAME_MS = 10.0

#: Hop between two RMS values (ms). 1 ms gives a fine time resolution.
RMS_HOP_MS = 1.0

#: Lowest value the dB envelope may take (avoids log(0) = -infinity).
DB_FLOOR = -120.0

#: The onset of a keystroke is placed where the loudness first rises to within
#: this many dB of the keystroke's peak (i.e. the start of the "attack").
ATTACK_DROP_DB = 10.0

#: How far back from a peak we search for the start of its attack (ms).
ATTACK_LOOKBACK_MS = 20.0

#: Prominence (dB) required of a peak at sensitivity 0 % and 100 %.
#: Higher sensitivity -> smaller prominence needed -> more peaks found.
PROMINENCE_AT_MIN_SENSITIVITY = 20.0
PROMINENCE_AT_MAX_SENSITIVITY = 1.0

#: Prominence is measured inside a local window of this length (ms), so that a
#: loud keystroke far away does not influence a quiet one.
PROMINENCE_WINDOW_MS = 300.0

# ---------------------------------------------------------------------------
# Features (features.py)
# ---------------------------------------------------------------------------

FEATURE_METHODS = {
    "mfcc": "MFCC (recommended)",
    "fft": "FFT spectrum",
}

#: Number of MFCC coefficients (excluding coefficient 0, which only encodes
#: overall loudness and is therefore dropped).
N_MFCC = 20

#: Number of mel bands used before the MFCC's cosine transform.
N_MELS = 40

#: Number of frequency bands in the FFT feature vector.
N_FFT_BANDS = 64

#: Highest frequency (Hz) used by the FFT feature vector.
FFT_MAX_FREQUENCY = 12_000.0

# ---------------------------------------------------------------------------
# Clustering (clustering.py)
# ---------------------------------------------------------------------------

CLUSTERING_METHODS = {
    "kmeans": "k-means",
    "agglomerative": "Agglomerative (Ward)",
}

#: Range searched when the number of clusters is estimated automatically.
AUTO_CLUSTERS_MIN = 2
AUTO_CLUSTERS_MAX = 40

# ---------------------------------------------------------------------------
# Manual annotations (annotations.py)
# ---------------------------------------------------------------------------

#: A correction applies to a keystroke whose onset is at most this far away (ms).
ANNOTATION_MATCH_MS = 20.0

#: When adding a keystroke by clicking, search this far (ms) around the click
#: for the actual sound and snap to its start.
SNAP_SEARCH_MS = 40.0

#: Peak loudness of a keystroke is measured from its onset over this many ms.
PEAK_WINDOW_MS = 20.0

#: When "marking spaces while listening" (key S during playback), the most
#: recent keystroke that started within this many seconds before the playhead
#: is marked (people react with some delay).
LISTEN_MARK_WINDOW_S = 0.8

# ---------------------------------------------------------------------------
# Output (sequence.py)
# ---------------------------------------------------------------------------

#: Token inserted into the index sequence when a long pause is detected.
WORD_SEPARATOR = "|"

#: A word's shaded region in the plot starts this long before its first
#: keystroke and ends this long after its last one (at most halfway to the
#: neighbouring keystroke).
WORD_PAD_BEFORE_S = 0.03
WORD_PAD_AFTER_S = 0.12

LLM_PROMPT_TEMPLATE = """\
This is text where each letter has been replaced by a number. The same number \
means the same key. '{separator}' separates words. Find the most likely English \
plaintext.

Additional notes:
- The numbers come from automatically grouping keyboard sounds, so the mapping \
can contain errors: one key may sometimes appear under two different numbers, \
or two keys may share a number.
- '{separator}' marks word boundaries: space-bar presses that were identified \
and/or noticeable pauses while typing. Unidentified space-bar presses, Backspace \
or Shift may still appear as numbers of their own.
- The sequence has {n_keystrokes} keystrokes and {n_distinct} distinct numbers.

Sequence:
{sequence}
"""

# ---------------------------------------------------------------------------
# GUI timing
# ---------------------------------------------------------------------------

#: Delay (ms) after the last slider movement before a live re-analysis starts.
LIVE_UPDATE_DELAY_MS = 300

#: Silence (ms) inserted between keystrokes when playing a whole cluster.
CLUSTER_PLAYBACK_GAP_MS = 250.0


@dataclass
class AnalysisParams:
    """All user-adjustable parameters of one analysis run."""

    # --- Detection ---------------------------------------------------------
    #: Loudness threshold in dB relative to the loudest point (0 dB).
    threshold_db: float = -30.0
    #: Peak-detection sensitivity in percent (0..100).
    sensitivity: float = 50.0
    #: Minimum time between two keystrokes (ms). Suppresses the "release"
    #: sound that follows every "press" sound by ~50-150 ms.
    min_distance_ms: float = 100.0

    # --- Features ----------------------------------------------------------
    #: Start/end of the analysis window relative to the onset (ms).
    window_start_ms: float = 0.0
    window_end_ms: float = 40.0
    #: Key of :data:`FEATURE_METHODS`.
    feature_method: str = "mfcc"

    # --- Clustering --------------------------------------------------------
    n_clusters: int = 30
    auto_clusters: bool = False
    #: Key of :data:`CLUSTERING_METHODS`.
    clustering_method: str = "kmeans"
    #: Also treat keystrokes that sound like the user's marked spaces as spaces.
    auto_spaces: bool = False

    # --- Output ------------------------------------------------------------
    #: Pauses longer than this (ms) are marked as word separators.
    word_gap_ms: float = 500.0
    #: Whether long pauses produce word separators at all.
    use_word_gap: bool = True

    def validate(self) -> None:
        """Raise ``ValueError`` with a readable message if a value is invalid."""
        if not 0.0 <= self.sensitivity <= 100.0:
            raise ValueError("Sensitivity must be between 0 and 100 %.")
        if self.min_distance_ms < 0:
            raise ValueError("The minimum distance must not be negative.")
        if self.window_end_ms <= self.window_start_ms:
            raise ValueError("The analysis window must end after it starts.")
        if self.feature_method not in FEATURE_METHODS:
            raise ValueError(f"Unknown feature method: {self.feature_method!r}")
        if self.clustering_method not in CLUSTERING_METHODS:
            raise ValueError(f"Unknown clustering method: {self.clustering_method!r}")
        if self.n_clusters < 1:
            raise ValueError("The number of clusters must be at least 1.")
        if self.word_gap_ms <= 0:
            raise ValueError("The word gap must be positive.")
