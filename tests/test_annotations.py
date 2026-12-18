import numpy as np
import pytest

from kaa import pipeline
from kaa.annotations import SPACE_AUTO, SPACE_MARKED, SPACE_NONE, Annotations, sidecar_path
from kaa.config import AnalysisParams
from kaa.detection import refine_onset
from helpers import SR, make_click, make_signal

PRESSES = [0.5, 1.0, 1.5, 2.0, 2.5]


def typing_signal(extra_quiet_at=None):
    events = [(t, make_click(1500, 1.0, seed=i)) for i, t in enumerate(PRESSES)]
    if extra_quiet_at is not None:  # a click too quiet for the -30 dB threshold
        events.append((extra_quiet_at, make_click(1500, 0.01, seed=99)))
    return make_signal(events, 3.0)


def test_merge_adds_and_removes_by_time():
    ann = Annotations()
    ann.add_keystroke(0.25)
    ann.remove_keystroke(1.001, is_manual=False)  # 1 ms off still matches
    onsets, manual = ann.merge_onsets(np.array([int(t * SR) for t in PRESSES]), SR)
    assert np.round(onsets / SR, 3).tolist() == [0.25, 0.5, 1.5, 2.0, 2.5]
    assert manual.tolist() == [True, False, False, False, False]


def test_manual_keystroke_replaces_detected_one_at_same_place():
    ann = Annotations(added=[0.505])
    onsets, manual = ann.merge_onsets(np.array([int(0.5 * SR)]), SR)
    assert len(onsets) == 1 and manual[0]


def test_removing_a_manual_keystroke_deletes_it():
    ann = Annotations()
    ann.add_keystroke(1.2)
    ann.remove_keystroke(1.2, is_manual=True)
    assert ann.is_empty()


def test_toggle_space_states():
    ann = Annotations()
    assert ann.toggle_space(1.0, SPACE_NONE) == SPACE_MARKED and ann.spaces == [1.0]
    assert ann.toggle_space(1.0, SPACE_MARKED) == SPACE_NONE and ann.spaces == []
    assert ann.toggle_space(2.0, SPACE_AUTO) == SPACE_NONE and ann.not_spaces == [2.0]


def test_mark_space_confirms_and_never_unmarks():
    ann = Annotations(not_spaces=[3.0])
    ann.mark_space(3.0)
    ann.mark_space(3.001)
    assert ann.spaces == [3.0] and ann.not_spaces == []


def test_save_and_load_roundtrip(tmp_path):
    ann = Annotations(added=[0.1], removed=[0.2], spaces=[0.3], not_spaces=[0.4])
    path = sidecar_path(tmp_path / "typing.wav")
    assert path.name == "typing.wav.annotations.json"
    ann.save(path)
    assert Annotations.load(path) == ann


def test_load_rejects_garbage(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"added": "nope"}', encoding="utf-8")
    with pytest.raises(ValueError):
        Annotations.load(path)


def test_refine_onset_snaps_to_click_start():
    signal = typing_signal()
    assert refine_onset(signal, SR, 1.02) == pytest.approx(1.0, abs=0.003)
    assert refine_onset(signal, SR, 0.98) == pytest.approx(1.0, abs=0.003)


def test_pipeline_uses_manual_keystrokes():
    signal = typing_signal(extra_quiet_at=2.8)
    params = AnalysisParams(threshold_db=-30, n_clusters=2)
    assert pipeline.analyze(signal, SR, params).n_keystrokes == 5  # quiet click missed

    ann = Annotations(added=[2.8], removed=[1.0])
    result = pipeline.analyze(signal, SR, params, ann)
    assert [round(k.time_s, 2) for k in result.keystrokes] == [0.5, 1.5, 2.0, 2.5, 2.8]
    assert [k.is_manual for k in result.keystrokes] == [False] * 4 + [True]


def test_marked_spaces_become_separators_and_are_not_clustered():
    signal = typing_signal()
    ann = Annotations(spaces=[1.5])
    params = AnalysisParams(threshold_db=-30, n_clusters=10, use_word_gap=False)
    result = pipeline.analyze(signal, SR, params, ann)
    assert [k.space for k in result.keystrokes] == ["", "", "marked", "", ""]
    assert result.keystrokes[2].index == 0
    assert result.sequence_text == "1 2 | 3 4"
    assert result.n_distinct == 4


def test_auto_spaces_find_keystrokes_that_sound_like_marked_spaces():
    # Letters at 700/2500 Hz, "space bar" at 6000 Hz.
    rng = np.random.default_rng(3)
    kinds = ["a", "b", "space", "a", "space", "b", "a", "space", "b"]
    freqs = {"a": 700, "b": 2500, "space": 6000}
    events = [(0.3 + 0.3 * i, make_click(freqs[k], rng.uniform(0.6, 1.0), seed=i))
              for i, k in enumerate(kinds)]
    signal = make_signal(events, 0.3 + 0.3 * len(kinds) + 0.5)
    times = [t for t, _ in events]

    ann = Annotations(spaces=[times[2]])  # mark only the first space
    params = AnalysisParams(threshold_db=-30, n_clusters=3, auto_spaces=True, use_word_gap=False)
    result = pipeline.analyze(signal, SR, params, ann)
    states = [k.space for k in result.keystrokes]
    assert states == ["", "", "marked", "", "auto", "", "", "auto", ""]
    assert result.sequence_text == "1 2 | 1 | 2 1 | 2"

    # Rejecting one auto space turns it back into a normal keystroke.
    ann.not_spaces.append(times[7])
    result = pipeline.analyze(signal, SR, params, ann)
    assert result.keystrokes[7].space == "" and result.keystrokes[7].index > 0


def test_feature_cache_gives_same_result():
    signal = typing_signal()
    params = AnalysisParams(threshold_db=-30, n_clusters=3)
    cache = pipeline.FeatureCache()
    first = pipeline.analyze(signal, SR, params, cache=cache)
    second = pipeline.analyze(signal, SR, params, Annotations(added=[2.8]), cache=cache)
    plain = pipeline.analyze(signal, SR, params)
    np.testing.assert_allclose(first.features, plain.features)
    assert second.n_keystrokes == 6
