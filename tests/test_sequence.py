import pytest

from kaa.sequence import build_llm_prompt, build_tokens, format_tokens


def test_word_gaps_are_marked():
    times = [0.0, 0.2, 0.4, 1.2, 1.4, 2.5]
    indices = [7, 3, 12, 3, 7, 9]
    tokens = build_tokens(times, indices, word_gap_s=0.5)
    assert format_tokens(tokens) == "7 3 12 | 3 7 | 9"


def test_spaces_and_pauses_never_double_separators():
    times = [0.0, 0.2, 0.4, 1.5, 1.7, 1.9]
    indices = [1, 2, 0, 3, 0, 4]
    spaces = [False, False, True, False, True, False]
    # The space at 0.4 is followed by a long pause: still only one separator.
    assert format_tokens(build_tokens(times, indices, 0.5, spaces)) == "1 2 | 3 | 4"
    # Without pause detection only the spaces count.
    assert format_tokens(build_tokens([0, 5, 10], [1, 2, 3], None)) == "1 2 3"
    # A leading/trailing space does not produce a separator at the edges.
    assert format_tokens(build_tokens([0, 1, 2], [0, 5, 0], None, [True, False, True])) == "5"


def test_tokens_are_sorted_by_time():
    tokens = build_tokens([1.0, 0.0, 0.5], [3, 1, 2], word_gap_s=10)
    assert tokens == [1, 2, 3]


def test_prompt_contains_sequence_and_counts():
    prompt = build_llm_prompt("1 2 | 3", n_keystrokes=3, n_distinct=3)
    assert "1 2 | 3" in prompt
    assert "same number means the same key" in prompt
    assert "3 keystrokes" in prompt


def test_words_match_the_sequence_and_have_time_ranges():
    from kaa.sequence import find_words

    times = [0.0, 0.2, 0.4, 0.6, 0.8, 2.0, 2.2]
    indices = [1, 2, 0, 3, 4, 5, 6]
    spaces = [False, False, True, False, False, False, False]
    words = find_words(times, indices, 0.5, spaces, pad_before_s=0.03, pad_after_s=0.12)
    assert [w.text for w in words] == ["1 2", "3 4", "5 6"]
    assert format_tokens(build_tokens(times, indices, 0.5, spaces)) == "1 2 | 3 4 | 5 6"
    assert [w.rows for w in words] == [(0, 1), (3, 4), (5, 6)]
    # Range: a bit before the first and after the last keystroke, but never
    # past half the distance to the neighbouring (space) keystroke.
    assert words[0].start_s == 0.0
    assert words[0].end_s == pytest.approx(0.2 + 0.1)  # space at 0.4 -> half gap 0.1
    assert words[1].start_s == pytest.approx(0.6 - 0.03)
    assert words[1].end_s == pytest.approx(0.8 + 0.12)
