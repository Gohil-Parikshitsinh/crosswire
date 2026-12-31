from engine.player.normalize import normalize_answer, normalize_loose


def test_normalize_answer_strips_non_letters_and_uppercases():
    assert normalize_answer("Wicket!") == "WICKET"
    assert normalize_answer("  trailer  ") == "TRAILER"


def test_normalize_answer_strips_diacritics():
    assert normalize_answer("café") == "CAFE"
    assert normalize_answer("MBAPPÉ") == "MBAPPE"


def test_normalize_answer_strips_apostrophe():
    assert normalize_answer("O'Brien") == "OBRIEN"


def test_normalize_answer_strips_hyphen():
    assert normalize_answer("Jean-Paul") == "JEANPAUL"


def test_normalize_answer_strips_digits():
    assert normalize_answer("F1") == "F"
    assert normalize_answer("2026") == ""
    assert normalize_answer("Covid19") == "COVID"


def test_normalize_answer_empty():
    assert normalize_answer("") == ""
    assert normalize_answer(None) == ""


def test_normalize_loose_collapses_whitespace_and_lowercases():
    assert normalize_loose("  Hello   World  ") == "hello world"
    assert normalize_loose("A\nB\tC") == "a b c"
