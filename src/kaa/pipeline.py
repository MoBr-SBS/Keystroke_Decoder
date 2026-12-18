"""Orchestrates the full analysis:

    detection -> manual corrections -> features -> spaces -> clustering -> sequence

This is the only module the GUI calls for analysis. It contains no signal
processing math of its own; it runs the steps in order and bundles the results.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field, replace

import numpy as np

from . import clustering, config, detection, features, sequence
from .annotations import SPACE_AUTO, SPACE_MARKED, SPACE_NONE, Annotations
from .config import AnalysisParams


@dataclass(frozen=True)
class Keystroke:
    """One keystroke (detected automatically or added by hand)."""

    number: int  #: position in time order, starting at 1
    onset_sample: int  #: sample index of the onset
    time_s: float  #: onset time in seconds
    peak_db: float  #: peak loudness in dB (0 dB = loudest point)
    index: int  #: cluster index (1-based); 0 for spaces
    is_manual: bool = False  #: added by the user
    space: str = SPACE_NONE  #: "", "marked" or "auto"

    @property
    def is_space(self) -> bool:
        return self.space != SPACE_NONE

    @property
    def source(self) -> str:
        return "manual" if self.is_manual else "detected"


@dataclass
class AnalysisResult:
    """Everything produced by one call of :func:`analyze`."""

    params: AnalysisParams
    sample_rate: int
    detection: detection.DetectionResult
    keystrokes: list[Keystroke]
    windows: np.ndarray  #: the audio window of each keystroke (n, window_length)
    features: np.ndarray  #: the feature vector of each keystroke (n, n_features)
    n_clusters_used: int
    clusters_estimated: bool  #: True if the number of clusters was estimated
    tokens: list[sequence.Token]
    sequence_text: str
    words: list[sequence.Word] = field(default_factory=list)  #: words with time ranges

    def word_at(self, time_s: float) -> sequence.Word | None:
        """The word whose time range contains ``time_s`` (or None)."""
        for word in self.words:
            if word.start_s <= time_s <= word.end_s:
                return word
        return None

    @property
    def n_keystrokes(self) -> int:
        return len(self.keystrokes)

    @property
    def n_distinct(self) -> int:
        """Number of different (non-space) indices that actually occur."""
        return len({k.index for k in self.keystrokes if not k.is_space})

    @property
    def n_spaces(self) -> int:
        return sum(1 for k in self.keystrokes if k.is_space)

    @property
    def n_word_separators(self) -> int:
        return sum(1 for t in self.tokens if t == config.WORD_SEPARATOR)


class FeatureCache:
    """Remembers the feature vector of every keystroke.

    When the user adds or removes a single keystroke, only that keystroke's
    features need to be computed again, which keeps editing responsive.
    The cache empties itself when the audio or feature settings change.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: tuple | None = None
        self._store: dict[int, np.ndarray] = {}

    def clear(self) -> None:
        with self._lock:
            self._key, self._store = None, {}

    def features(self, samples: np.ndarray, sample_rate: int, onsets: np.ndarray,
                 windows: np.ndarray, params: AnalysisParams) -> np.ndarray:
        key = (id(samples), len(samples), sample_rate, params.window_start_ms,
               params.window_end_ms, params.feature_method)
        with self._lock:
            if key != self._key:
                self._key, self._store = key, {}
            store = self._store
        missing = [i for i, onset in enumerate(onsets) if int(onset) not in store]
        if missing:
            computed = features.extract_features(windows[missing], sample_rate, params.feature_method)
            for row, i in enumerate(missing):
                store[int(onsets[i])] = computed[row]
        if len(onsets) == 0:
            return np.zeros((0, 0))
        return np.vstack([store[int(onset)] for onset in onsets])


def _cluster(feats: np.ndarray, params: AnalysisParams) -> tuple[np.ndarray, int]:
    """Cluster feature vectors with the requested or estimated cluster count."""
    if params.auto_clusters:
        k = clustering.estimate_n_clusters(feats, params.clustering_method)
    else:
        k = min(params.n_clusters, len(feats))
    return clustering.cluster_features(feats, k, params.clustering_method), k


def analyze(
    samples: np.ndarray,
    sample_rate: int,
    params: AnalysisParams,
    annotations: Annotations | None = None,
    cache: FeatureCache | None = None,
) -> AnalysisResult:
    """Run the complete analysis on a mono signal."""
    params.validate()
    annotations = annotations or Annotations()

    # 1. Find the keystrokes automatically.
    det = detection.detect_keystrokes(
        samples,
        sample_rate,
        threshold_db=params.threshold_db,
        sensitivity=params.sensitivity,
        min_distance_ms=params.min_distance_ms,
    )

    # 2. Apply the user's corrections (added / removed keystrokes).
    onsets, is_manual = annotations.merge_onsets(det.onset_samples, sample_rate)
    times = onsets / sample_rate
    peak_db = detection.peak_db_at(det.envelope, onsets, sample_rate)

    # 3. Cut a short window after each onset and describe it by a feature vector.
    windows = features.extract_windows(
        samples, sample_rate, onsets, params.window_start_ms, params.window_end_ms
    )
    if cache is not None:
        feats = cache.features(samples, sample_rate, onsets, windows, params)
    else:
        feats = features.extract_features(windows, sample_rate, params.feature_method)

    # 4. Spaces and clustering.
    n = len(onsets)
    marked = annotations.marked_spaces(times)
    auto = np.zeros(n, dtype=bool)
    labels = np.zeros(n, dtype=int)
    if params.auto_spaces and marked.any():
        # Cluster *all* keystrokes. Every cluster that contains a marked space
        # is "the space-bar sound", so its other members are spaces too.
        labels, k = _cluster(feats, params)
        space_clusters = np.unique(labels[marked])
        auto = np.isin(labels, space_clusters) & ~marked & ~annotations.rejected_spaces(times)
        # Keystrokes the user rejected as spaces form a group of their own
        # instead of sharing an index with nothing else in that cluster.
        rejected = ~(marked | auto) & np.isin(labels, space_clusters)
        if rejected.any():
            labels[rejected] = labels.max() + 1
    else:
        letters = ~marked
        k = 0
        if letters.any():
            labels[letters], k = _cluster(feats[letters], params)

    is_space = marked | auto
    indices = np.zeros(n, dtype=int)
    indices[~is_space] = clustering.assign_indices(labels[~is_space])

    keystrokes = [
        Keystroke(
            number=i + 1,
            onset_sample=int(onsets[i]),
            time_s=float(times[i]),
            peak_db=float(peak_db[i]),
            index=int(indices[i]),
            is_manual=bool(is_manual[i]),
            space=SPACE_MARKED if marked[i] else (SPACE_AUTO if auto[i] else SPACE_NONE),
        )
        for i in range(n)
    ]

    # 5. Build the output sequence.
    result = AnalysisResult(
        params=params,
        sample_rate=sample_rate,
        detection=det,
        keystrokes=keystrokes,
        windows=windows,
        features=feats,
        n_clusters_used=int(k),
        clusters_estimated=params.auto_clusters,
        tokens=[],
        sequence_text="",
    )
    return rebuild_sequence(result, params.word_gap_ms, params.use_word_gap)


def rebuild_sequence(result: AnalysisResult, word_gap_ms: float,
                     use_word_gap: bool = True) -> AnalysisResult:
    """Recompute only the output sequence and the words (cheap, no signal processing)."""
    columns = (
        [k.time_s for k in result.keystrokes],
        [k.index for k in result.keystrokes],
        word_gap_ms / 1000.0 if use_word_gap else None,
        [k.is_space for k in result.keystrokes],
    )
    tokens = sequence.build_tokens(*columns)
    return replace(
        result,
        params=replace(result.params, word_gap_ms=word_gap_ms, use_word_gap=use_word_gap),
        tokens=tokens,
        sequence_text=sequence.format_tokens(tokens),
        words=sequence.find_words(*columns),
    )


def llm_prompt(result: AnalysisResult) -> str:
    """The sequence wrapped in an explanatory prompt for a language model."""
    letters = result.n_keystrokes - result.n_spaces
    return sequence.build_llm_prompt(result.sequence_text, letters, result.n_distinct)


def cluster_audio(
    result: AnalysisResult, index: int, gap_ms: float = config.CLUSTER_PLAYBACK_GAP_MS
) -> np.ndarray:
    """Concatenate the windows of all keystrokes with the given index (0 =
    spaces), separated by short silences, so they can be compared by ear."""
    gap = np.zeros(int(round(result.sample_rate * gap_ms / 1000.0)), dtype=np.float32)
    parts: list[np.ndarray] = []
    for keystroke, window in zip(result.keystrokes, result.windows):
        if keystroke.index == index:
            parts.extend([window, gap])
    if not parts:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(parts)
