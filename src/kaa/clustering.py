"""Clustering: group acoustically similar keystrokes and give each group an index.

This step is *unsupervised*: we do not know which key made which sound, and we
do not need any training data for a particular keyboard. We only assume that
the same key sounds more similar to itself than to other keys, so its feature
vectors end up close together and form a cluster.

* **k-means** places ``k`` cluster centres so that every keystroke is close to
  its nearest centre.
* **Agglomerative (Ward)** starts with every keystroke as its own cluster and
  repeatedly merges the two most similar clusters until ``k`` remain.

Before clustering, the features are centred (mean 0) and divided by one
*common* standard deviation. We deliberately do not give every feature unit
variance: that would blow up features that only contain background noise
(e.g. frequency bands where a keystroke has no energy) until they drown out the
few features that really distinguish the keys.
"""

from __future__ import annotations

import warnings

import numpy as np
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import silhouette_score

from . import config


def _standardize(features: np.ndarray) -> np.ndarray:
    """Centre every feature and scale all of them by one common factor.

    This keeps the relative importance of the features: features that vary a
    lot between keystrokes (informative) still dominate the distances.
    """
    x = np.asarray(features, dtype=np.float64)
    centred = x - x.mean(axis=0)
    scale = centred.std()
    return centred / scale if scale > 0 else centred


def cluster_features(
    features: np.ndarray,
    n_clusters: int,
    method: str = "kmeans",
    random_state: int = 0,
) -> np.ndarray:
    """Assign a cluster label (0..k-1) to every feature vector.

    ``n_clusters`` is reduced automatically if there are fewer keystrokes than
    clusters.
    """
    features = np.asarray(features)
    n = len(features)
    if n == 0:
        return np.zeros(0, dtype=int)
    k = int(max(1, min(n_clusters, n)))
    if k == 1:
        return np.zeros(n, dtype=int)

    x = _standardize(features)
    with warnings.catch_warnings():
        # Happens when there are fewer *distinct* points than clusters.
        warnings.simplefilter("ignore", ConvergenceWarning)
        if method == "kmeans":
            model = KMeans(n_clusters=k, n_init=10, random_state=random_state)
        elif method == "agglomerative":
            model = AgglomerativeClustering(n_clusters=k, linkage="ward")
        else:
            raise ValueError(f"Unknown clustering method: {method!r}")
        return model.fit_predict(x).astype(int)


def estimate_n_clusters(
    features: np.ndarray,
    method: str = "kmeans",
    k_min: int = config.AUTO_CLUSTERS_MIN,
    k_max: int = config.AUTO_CLUSTERS_MAX,
) -> int:
    """Estimate a good number of clusters with the silhouette score.

    For every candidate ``k`` we cluster the data and compute the silhouette
    score (between -1 and 1): how much closer each point is to its own cluster
    than to the next-best one. The ``k`` with the highest score wins.
    """
    features = np.asarray(features)
    n = len(features)
    if n < 3:
        return max(1, n)
    k_max = min(k_max, n - 1)  # silhouette needs 2 <= k <= n - 1
    k_min = max(2, min(k_min, k_max))

    x = _standardize(features)
    best_k, best_score = k_min, -np.inf
    for k in range(k_min, k_max + 1):
        labels = cluster_features(features, k, method)
        if len(np.unique(labels)) < 2:
            continue
        score = silhouette_score(x, labels)
        if score > best_score:
            best_k, best_score = k, score
    return best_k


def assign_indices(labels: np.ndarray) -> np.ndarray:
    """Renumber cluster labels as 1, 2, 3, ... in order of first appearance.

    The raw labels of k-means are arbitrary. Renumbering them so that the
    first keystroke gets index 1, the next *new* sound index 2, and so on makes
    the output sequence easier to read and deterministic.
    """
    mapping: dict[int, int] = {}
    indices = np.zeros(len(labels), dtype=int)
    for i, label in enumerate(labels):
        if label not in mapping:
            mapping[label] = len(mapping) + 1
        indices[i] = mapping[label]
    return indices
