import numpy as np
import pytest
from sklearn.datasets import make_blobs
from sklearn.metrics import adjusted_rand_score

from kaa import pipeline
from kaa.clustering import assign_indices, cluster_features, estimate_n_clusters
from kaa.config import AnalysisParams
from helpers import SR, make_click, make_signal


def test_assign_indices_by_first_appearance():
    assert assign_indices(np.array([5, 2, 5, 0, 2])).tolist() == [1, 2, 1, 3, 2]
    assert assign_indices(np.array([], dtype=int)).tolist() == []


@pytest.mark.parametrize("method", ["kmeans", "agglomerative"])
def test_well_separated_groups_are_found(method):
    x, truth = make_blobs(n_samples=60, centers=4, cluster_std=0.3, random_state=1)
    labels = cluster_features(x, 4, method)
    assert adjusted_rand_score(truth, labels) == pytest.approx(1.0)


def test_cluster_count_is_capped_by_number_of_samples():
    labels = cluster_features(np.random.default_rng(0).normal(size=(3, 5)), n_clusters=30)
    assert sorted(labels.tolist()) == [0, 1, 2]
    assert cluster_features(np.zeros((0, 5)), 30).tolist() == []
    assert cluster_features(np.ones((1, 5)), 30).tolist() == [0]


def test_estimate_n_clusters():
    x, _ = make_blobs(n_samples=80, centers=4, cluster_std=0.3, random_state=2)
    assert estimate_n_clusters(x, k_max=10) == 4


@pytest.mark.parametrize("feature_method", ["mfcc", "fft"])
def test_full_pipeline_groups_same_keys_together(feature_method):
    """Three synthetic "keys" with different frequencies, typed in random
    order with varying strength, must end up in three clean clusters."""
    rng = np.random.default_rng(42)
    key_frequencies = [700, 2500, 6000]
    true_keys = rng.permutation(np.repeat([0, 1, 2], 8))
    events = []
    for i, key in enumerate(true_keys):
        amplitude = rng.uniform(0.5, 1.0)
        events.append((0.3 + 0.3 * i, make_click(key_frequencies[key], amplitude, seed=i)))
    signal = make_signal(events, duration_s=0.3 + 0.3 * len(true_keys) + 0.5)

    params = AnalysisParams(
        threshold_db=-30, min_distance_ms=100, n_clusters=3, feature_method=feature_method
    )
    result = pipeline.analyze(signal, SR, params)

    assert result.n_keystrokes == len(true_keys)
    indices = [k.index for k in result.keystrokes]
    assert adjusted_rand_score(true_keys, indices) == pytest.approx(1.0)
    assert indices[0] == 1  # indices are numbered by first appearance
