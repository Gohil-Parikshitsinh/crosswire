from engine.grid.clue_rules import clue_contains_answer


def test_clue_contains_answer_true_ignoring_spaces():
    assert clue_contains_answer("ACTOR", "a fact or two") is True


def test_clue_contains_answer_false():
    assert clue_contains_answer("ACTOR", "Performer making his directing debut") is False
