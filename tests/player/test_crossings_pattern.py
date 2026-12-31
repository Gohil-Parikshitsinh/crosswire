from engine.player import crossings, pattern


def test_known_letters_for_album_from_three_solved_crossings(puzzle):
    # 3A ALBUM crosses 1D TRAILER (pos3='A'), 4D BUDGET (pos1='B'), 5D MEDAL (pos1='M')
    solved = {"1D": "TRAILER", "4D": "BUDGET", "5D": "MEDAL"}
    known = crossings.known_letters(puzzle, "3A", solved)
    assert known == {1: "A", 3: "B", 5: "M"}


def test_known_letters_empty_when_nothing_solved(puzzle):
    assert crossings.known_letters(puzzle, "3A", {}) == {}


def test_known_letters_ignores_unrelated_solved_words(puzzle):
    # 2D WICKET doesn't cross 3A ALBUM at all.
    solved = {"2D": "WICKET"}
    assert crossings.known_letters(puzzle, "3A", solved) == {}


def test_count_known_crossings(puzzle):
    solved = {"1D": "TRAILER", "4D": "BUDGET"}
    assert crossings.count_known_crossings(puzzle, "3A", solved) == 2


def test_render_pattern_matches_spec_example():
    known = {1: "W", 3: "C", 5: "E"}
    assert (
        pattern.render_pattern(6, known)
        == "Length 6. Pattern: W _ C _ E _ . Known: letter 1 = W, letter 3 = C, letter 5 = E"
    )


def test_render_pattern_no_known_letters():
    assert pattern.render_pattern(3, {}) == "Length 3. Pattern: _ _ _ . Known: none"


def test_pattern_for_word_uses_persona_solved_only(puzzle):
    solved = {"1D": "TRAILER", "4D": "BUDGET", "5D": "MEDAL"}
    text = pattern.pattern_for_word(puzzle, "3A", solved)
    assert text == "Length 5. Pattern: A _ B _ M . Known: letter 1 = A, letter 3 = B, letter 5 = M"
