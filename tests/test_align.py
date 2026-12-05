from meeting_scribe.align import UNKNOWN, assign_speakers
from meeting_scribe.asr import Word


def names(segs):
    return [(s["participant"]["name"], " ".join(w["text"] for w in s["words"])) for s in segs]


def test_words_follow_speaking_timeline_with_lag():
    words = [Word(0.0, 0.4, "a"), Word(0.5, 0.9, "b"), Word(2.0, 2.4, "c"), Word(2.5, 2.9, "d")]
    # indicator turns on ~0.3 s after speech starts
    events = [{"t": 0.3, "speaking": ["Dana"]}, {"t": 1.5, "speaking": []},
              {"t": 2.3, "speaking": ["Yossi"]}, {"t": 3.2, "speaking": []}]
    assert names(assign_speakers(words, events)) == [("Dana", "a b"), ("Yossi", "c d")]


def test_gap_without_indicator_and_island_smoothing():
    words = [Word(i, i + 0.5, f"w{i}") for i in range(8)]
    events = [{"t": 0, "speaking": ["Dana"]}, {"t": 3.1, "speaking": ["Yossi"]},  # 1-word blip
              {"t": 3.9, "speaking": ["Dana"]}, {"t": 6.0, "speaking": []}]
    out = names(assign_speakers(words, events, lag=0))
    assert out == [("Dana", " ".join(f"w{i}" for i in range(8)))]


def test_crosstalk_picks_the_one_speaking_longest_over_the_word():
    words = [Word(1.0, 2.0, "x")]
    events = [{"t": 0.0, "speaking": ["A"]}, {"t": 1.8, "speaking": ["A", "B"]}, {"t": 3, "speaking": []}]
    assert names(assign_speakers(words, events, lag=0)) == [("A", "x")]


def test_no_timeline_marks_unknown_and_splits_on_long_pause():
    words = [Word(0, 0.5, "a"), Word(5, 5.5, "b")]
    assert names(assign_speakers(words, [])) == [(UNKNOWN, "a"), (UNKNOWN, "b")]
