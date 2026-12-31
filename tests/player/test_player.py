import pytest

from engine.models import Puzzle
from engine.player import player
from fake_llm import ScriptedLLM
from tools.check_puzzle import check

from conftest import correct_guess_script


def _all_miss_llm() -> ScriptedLLM:
    return ScriptedLLM(guesses={})  # every clue -> empty candidates -> always a miss


def test_give_up_stops_attempts_exactly_at_the_limit_sports(puzzle, corpus):
    play_obj, trace = player.play(puzzle, corpus, "sports_fan", llm=_all_miss_llm())
    assert len(play_obj.attempts) == 3  # sports_fan miss_limit
    assert play_obj.gave_up is True
    assert play_obj.words_solved == 0
    assert all(a.guess == "" for a in play_obj.attempts)


def test_give_up_stops_attempts_exactly_at_the_limit_entertainment(puzzle, corpus):
    play_obj, _ = player.play(puzzle, corpus, "entertainment_fan", llm=_all_miss_llm())
    assert len(play_obj.attempts) == 4
    assert play_obj.gave_up is True


def test_give_up_stops_attempts_exactly_at_the_limit_current_affairs(puzzle, corpus):
    play_obj, _ = player.play(puzzle, corpus, "current_affairs_fan", llm=_all_miss_llm())
    assert len(play_obj.attempts) == 6
    assert play_obj.gave_up is True


def test_no_word_is_attempted_twice(puzzle, corpus):
    llm = _all_miss_llm()
    play_obj, _ = player.play(puzzle, corpus, "current_affairs_fan", llm=llm)
    words = [a.word for a in play_obj.attempts]
    assert len(words) == len(set(words))


def test_all_correct_solves_everything_without_giving_up(puzzle, corpus):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle))
    play_obj, trace = player.play(puzzle, corpus, "sports_fan", llm=llm)
    assert play_obj.words_solved == 8
    assert play_obj.gave_up is False
    assert len(play_obj.attempts) == 8
    assert all(a.guess == words_by_id(puzzle)[a.word].answer for a in play_obj.attempts)


def words_by_id(puzzle: Puzzle) -> dict:
    return {w.id: w for w in puzzle.words}


def test_ordering_reflects_known_crossing_letters(puzzle, corpus):
    # 1D, 4D and 5D are tied on the highest triage score; 5D is shortest so
    # it goes first. Solving it immediately promotes 3A (which crosses it)
    # ahead of the still-untried, higher-triage-score 1D/4D, because known
    # crossing letters outrank triage score in the ordering.
    llm = ScriptedLLM(
        guesses=correct_guess_script(puzzle),
        triage_scores={"1D": 3, "4D": 3, "5D": 3},
        default_triage_score=0,
    )
    play_obj, trace = player.play(puzzle, corpus, "sports_fan", llm=llm)
    order = trace.order
    assert order[0] == "5D"
    assert order[1] == "3A"
    assert order.index("3A") < order.index("1D")
    assert order.index("3A") < order.index("4D")


def test_closed_book_uses_empty_context_and_skips_grounding(puzzle, corpus):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle))
    _, trace = player.play(puzzle, corpus, "sports_fan", llm=llm, closed_book=True)
    assert trace.context_token_estimate == 0
    assert trace.visible_body_words == 0
    # the calls made must have carried an empty context string: nothing but
    # whitespace between "NEWS CONTEXT:" and "CLUE:".
    import re

    guess_calls = [c for c in llm.calls if "candidates" in (c["schema"] or {}).get("properties", {})]
    assert guess_calls
    assert all(re.search(r"NEWS CONTEXT:\s*CLUE:", c["user"]) for c in guess_calls)


def test_player_never_sees_source_url(puzzle, corpus):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle), default_triage_score=1)
    player.play(puzzle, corpus, "sports_fan", llm=llm)
    for call in llm.calls:
        for w in puzzle.words:
            assert w.source.url not in call["user"]


def test_triage_prompt_never_leaks_an_answer_via_code(puzzle):
    # Use a corpus whose article text has nothing to do with any answer, so
    # a leak here could only come from the code itself injecting an
    # answer -- never from incidental overlap between a headline and the
    # word it happens to source.
    from datetime import date, datetime, timezone

    from engine.news.models import DayCorpus

    from conftest import make_article

    bland_corpus = DayCorpus(
        date=date(2026, 12, 30),
        articles=[
            make_article(f"{w.id.lower()}-a", "Local weather stays mild today", "Nothing notable happened.", topic=w.topic)
            for w in puzzle.words
        ],
        corpus_sha256="0" * 64,
        fetched_at=datetime.now(timezone.utc),
    )
    llm = ScriptedLLM()
    player.play(puzzle, bland_corpus, "sports_fan", llm=llm)
    triage_calls = [c for c in llm.calls if "ratings" in (c["schema"] or {}).get("properties", {})]
    assert triage_calls
    for call in triage_calls:
        for w in puzzle.words:
            assert w.answer not in call["user"].upper()


def test_same_inputs_produce_same_output(puzzle, corpus):
    llm1 = ScriptedLLM(guesses=correct_guess_script(puzzle))
    llm2 = ScriptedLLM(guesses=correct_guess_script(puzzle))
    play1, trace1 = player.play(puzzle, corpus, "sports_fan", llm=llm1, seed=7)
    play2, trace2 = player.play(puzzle, corpus, "sports_fan", llm=llm2, seed=7)
    assert play1.model_dump() == play2.model_dump()
    assert trace1.to_dict() == trace2.to_dict()


def test_play_all_returns_three_plays_one_per_persona(puzzle, corpus, tmp_path):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle))
    results = player.play_all(puzzle, corpus, llm=llm, traces_dir=tmp_path)
    personas = sorted(p.persona for p, _ in results)
    assert personas == ["current_affairs_fan", "entertainment_fan", "sports_fan"]


def test_play_all_saves_trace_files(puzzle, corpus, tmp_path):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle))
    player.play_all(puzzle, corpus, llm=llm, traces_dir=tmp_path)
    for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan"):
        path = tmp_path / f"{persona}.json"
        assert path.exists()
        import json

        data = json.loads(path.read_text())
        assert data["persona"] == persona
        assert data["puzzle_id"] == puzzle.puzzle_id


def test_fully_solved_output_passes_official_checker(puzzle_dict, puzzle, corpus, tmp_path):
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle))
    results = player.play_all(puzzle, corpus, llm=llm, traces_dir=tmp_path)
    puzzle_dict["plays"] = [p.model_dump() for p, _ in results]
    errors = check(puzzle_dict)
    assert errors == []


def test_partial_give_up_output_still_passes_official_checker(puzzle_dict, puzzle, corpus, tmp_path):
    # sports_fan only ever gets the two sports words right; everything else
    # is a scripted miss, so it should give up partway through.
    sports_answers = {w.clue: w.answer for w in puzzle.words if w.topic == "sports"}
    guesses = {
        clue: [{"answer": answer, "evidence_quote": next(w.source.title for w in puzzle.words if w.answer == answer)}]
        for clue, answer in sports_answers.items()
    }
    llm_sports = ScriptedLLM(guesses=guesses)
    llm_full = ScriptedLLM(guesses=correct_guess_script(puzzle))

    sports_play, _ = player.play(puzzle, corpus, "sports_fan", llm=llm_sports)
    ent_play, _ = player.play(puzzle, corpus, "entertainment_fan", llm=llm_full)
    ca_play, _ = player.play(puzzle, corpus, "current_affairs_fan", llm=llm_full)

    assert sports_play.gave_up is True
    assert sports_play.words_solved == 2
    assert len(sports_play.attempts) < 8

    puzzle_dict["plays"] = [sports_play.model_dump(), ent_play.model_dump(), ca_play.model_dump()]
    errors = check(puzzle_dict)
    assert errors == []


def test_empty_puzzle_words_list_is_rejected(puzzle_dict, corpus):
    puzzle_dict["words"] = []
    puzzle_dict["plays"] = []
    empty_puzzle = Puzzle.model_validate(puzzle_dict)
    with pytest.raises(ValueError, match="puzzle.words is empty"):
        player.play(empty_puzzle, corpus, "sports_fan", llm=_all_miss_llm())


def test_llm_error_counts_as_a_miss_and_is_recorded(puzzle, corpus):
    clue = puzzle.words[0].clue
    llm = ScriptedLLM(guesses=correct_guess_script(puzzle), malformed_for_clues={clue})
    play_obj, trace = player.play(puzzle, corpus, "sports_fan", llm=llm)
    attempt_trace = next(a for a in trace.attempts if a["word"] == puzzle.words[0].id)
    assert attempt_trace["llm_error"] is True
    assert attempt_trace["guess"] == ""
    assert attempt_trace["rejections"] == [{"reason": "llm_error"}]
