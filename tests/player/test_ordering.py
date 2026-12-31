from engine.player import ordering
from fake_llm import ScriptedLLM


def test_triage_clues_uses_scripted_scores_and_defaults_missing_to_zero(puzzle):
    llm = ScriptedLLM(triage_scores={"1D": 3, "2D": 1}, default_triage_score=0)
    scores = ordering.triage_clues(puzzle, "sports_fan", "some context", "v1", llm=llm)
    assert scores["1D"] == 3
    assert scores["2D"] == 1
    for w in puzzle.words:
        if w.id not in ("1D", "2D"):
            assert scores[w.id] == 0
    assert set(scores) == {w.id for w in puzzle.words}


def test_triage_prompt_never_contains_any_answer(puzzle):
    llm = ScriptedLLM()
    ordering.triage_clues(puzzle, "sports_fan", "ctx", "v1", llm=llm)
    assert len(llm.calls) == 1
    user_text = llm.calls[0]["user"]
    for w in puzzle.words:
        assert w.answer not in user_text.upper()


def test_triage_clamps_out_of_range_scores(monkeypatch, puzzle):
    class WeirdLLM:
        def __call__(self, **kwargs):
            from fake_llm import FakeResult

            return FakeResult(data={"ratings": {"1D": 99, "2D": -5, "3A": "oops"}})

    scores = ordering.triage_clues(puzzle, "sports_fan", "ctx", "v1", llm=WeirdLLM())
    assert scores["1D"] == 3
    assert scores["2D"] == 0
    assert scores["3A"] == 0  # unparsable -> left at default 0


def test_triage_malformed_response_defaults_all_to_zero(puzzle):
    from fake_llm import FakeResult

    llm = lambda **kwargs: FakeResult(data=None)
    scores = ordering.triage_clues(puzzle, "sports_fan", "ctx", "v1", llm=llm)
    assert all(v == 0 for v in scores.values())


def test_choose_next_word_prefers_most_known_crossings(puzzle):
    # 3A crosses 1D/4D/5D; give it 2 known letters vs 0 for everything else.
    solved = {"1D": "TRAILER", "4D": "BUDGET"}
    remaining = [w.id for w in puzzle.words]
    triage_scores = {w.id: 0 for w in puzzle.words}
    chosen = ordering.choose_next_word(puzzle, remaining, solved, triage_scores)
    assert chosen == "3A"


def test_choose_next_word_tie_breaks_on_triage_then_length_then_id(puzzle):
    remaining = [w.id for w in puzzle.words]
    triage_scores = {w.id: 0 for w in puzzle.words}
    triage_scores["7A"] = 3  # ACTOR, length 5, highest triage score among ties
    chosen = ordering.choose_next_word(puzzle, remaining, {}, triage_scores)
    assert chosen == "7A"


def test_choose_next_word_falls_back_to_shorter_length_then_id(puzzle):
    remaining = [w.id for w in puzzle.words]
    triage_scores = {w.id: 0 for w in puzzle.words}
    # No known crossings, all triage scores tied at 0: shortest length first,
    # then lowest id. Shortest answers are length 5: 3A, 5D, 7A -> "3A" wins.
    chosen = ordering.choose_next_word(puzzle, remaining, {}, triage_scores)
    assert chosen == "3A"


def test_choose_next_word_never_repeats(puzzle):
    remaining = [w.id for w in puzzle.words]
    triage_scores = {w.id: 0 for w in puzzle.words}
    solved: dict[str, str] = {}
    chosen_order = []
    while remaining:
        next_id = ordering.choose_next_word(puzzle, remaining, solved, triage_scores)
        assert next_id not in chosen_order
        chosen_order.append(next_id)
        remaining.remove(next_id)
    assert sorted(chosen_order) == sorted(w.id for w in puzzle.words)
