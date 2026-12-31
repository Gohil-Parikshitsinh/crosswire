from engine.player.normalize import normalize_answer, normalize_loose


def test_normalize_answer_strips_non_letters_and_uppercases():
    assert normalize_answer("Wicket!") == "WICKET"
    assert normalize_answer("  trailer  ") == "TRAILER"


def test_normalize_answer_strips_diacritics():
    assert normalize_answer("café") == "CAFE"


def test_normalize_answer_empty():
    assert normalize_answer("") == ""
    assert normalize_answer(None) == ""


def test_normalize_loose_collapses_whitespace_and_lowercases():
    assert normalize_loose("  Hello   World  ") == "hello world"
    assert normalize_loose("A\nB\tC") == "a b c"
