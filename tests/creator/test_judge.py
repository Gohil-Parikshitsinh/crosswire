from __future__ import annotations

from engine.creator.judge import judge_puzzle, recheck_clue_locally

from creator_fake_llm import ScriptedCreatorLLM

WORDS_META = [
    {
        "id": "1A",
        "answer": "ACTOR",
        "source_title": "Performer to make directing debut this year",
        "visible_body": "The actor spoke about moving behind the camera for the first time.",
    },
    {
        "id": "2D",
        "answer": "BUDGET",
        "source_title": "City council approves new school funding plan",
        "visible_body": "The new budget raises school funding substantially this year.",
    },
]
CLUE_MAP = {
    "1A": "He'll step behind the camera for the first time",
    "2D": "New spending plan that raises school funding",
}


def test_judge_passes_a_fair_well_supported_word():
    llm = ScriptedCreatorLLM(judge_by_answer={})  # default verdict is all-pass
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].passed is True
    assert verdicts["2D"].passed is True
    assert llm.judge_calls == 1


def test_judge_failure_path_flags_unsupported_word():
    llm = ScriptedCreatorLLM(
        judge_by_answer={"ACTOR": {"supported": False, "fairness": 1}},
    )
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].passed is False
    assert verdicts["1A"].supported is False
    assert verdicts["2D"].passed is True


def test_judge_failure_path_flags_leaked_answer():
    llm = ScriptedCreatorLLM(judge_by_answer={"BUDGET": {"leaks_answer": True}})
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["2D"].passed is False


def test_judge_failure_path_flags_low_fairness():
    llm = ScriptedCreatorLLM(judge_by_answer={"ACTOR": {"fairness": 1}})
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].passed is False


def test_judge_failure_path_flags_non_news_specific_clue():
    llm = ScriptedCreatorLLM(judge_by_answer={"ACTOR": {"news_specific": False}})
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].passed is False
    assert verdicts["1A"].news_specific is False
    assert verdicts["2D"].passed is True


def test_judge_failure_path_flags_unsupported_claims():
    llm = ScriptedCreatorLLM(judge_by_answer={"BUDGET": {"all_claims_supported": False}})
    verdicts, _ = judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["2D"].passed is False
    assert verdicts["2D"].all_claims_supported is False
    assert verdicts["1A"].passed is True


def test_a_second_judge_call_is_refused_by_the_fake():
    llm = ScriptedCreatorLLM()
    judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    try:
        judge_puzzle(WORDS_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
        assert False, "expected a second judge call to be rejected"
    except AssertionError as exc:
        assert "more than once" in str(exc)


def test_recheck_clue_locally_matches_validate_clue():
    assert recheck_clue_locally("ACTOR", "Give it a fact or two", "some title") is False
    assert recheck_clue_locally("ACTOR", "He'll step behind the camera", "some title") is True


HEADLINE_META = [
    dict(WORDS_META[0], group="headline", visible_body=""),
    dict(WORDS_META[1], group="body_current_affairs"),
]


def test_headline_word_failing_solvable_from_title_fails():
    llm = ScriptedCreatorLLM(judge_by_answer={"ACTOR": {"solvable_from_title": False}})
    verdicts, _ = judge_puzzle(HEADLINE_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].passed is False
    assert verdicts["1A"].solvable_from_title is False


def test_solvable_from_title_is_ignored_for_non_headline_words():
    llm = ScriptedCreatorLLM(judge_by_answer={"BUDGET": {"solvable_from_title": False}})
    verdicts, _ = judge_puzzle(HEADLINE_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["2D"].passed is True


def test_judge_sees_no_body_for_headline_words():
    llm = ScriptedCreatorLLM()
    judge_puzzle(HEADLINE_META, CLUE_MAP, llm, seed=0, prompt_version="v1")
    user = llm.calls[-1]["user"]
    headline_line = next(line for line in user.splitlines() if "id=1A" in line)
    body_line = next(line for line in user.splitlines() if "id=2D" in line)
    assert "visible_body" not in headline_line
    assert 'visibility="headline"' in headline_line
    assert "visible_body" in body_line


def test_obituary_sourced_word_always_fails_breakfast_ok_in_code():
    # The judge model says all-pass, but the word comes from an obituary:
    # code forces breakfast_ok False, so the word never passes.
    obituary_meta = [
        dict(
            WORDS_META[0],
            source_url="https://www.theguardian.com/film/2026/dec/23/clint-eastwood-obituary",
            source_title="Clint Eastwood obituary",
        ),
        dict(WORDS_META[1], source_url="https://www.theguardian.com/uk-news/2026/dec/23/school-funding"),
    ]
    llm = ScriptedCreatorLLM(judge_by_answer={})
    verdicts, _ = judge_puzzle(obituary_meta, CLUE_MAP, llm, seed=0, prompt_version="v1")
    assert verdicts["1A"].breakfast_ok is False
    assert verdicts["1A"].passed is False
    assert verdicts["2D"].passed is True
