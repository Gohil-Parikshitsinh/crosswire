from __future__ import annotations

from engine.creator.clues import build_valid_clues, validate_clue

from creator_fake_llm import ScriptedCreatorLLM

WORD = {
    "id": "1A",
    "answer": "ACTOR",
    "topic": "entertainment",
    "group": "body_entertainment",
    "source_title": "Performer to make directing debut this year",
    "evidence_quote": "The actor spoke about moving behind the camera for the first time.",
}


def test_clue_containing_the_answer_is_rejected():
    # "a fact or two" -> "afactortwo", which contains "actor" verbatim once
    # punctuation/spacing is stripped -- the official check_puzzle.py rule.
    assert "contains_answer" in validate_clue("ACTOR", "Give it a fact or two before deciding", "title")


def test_clue_with_a_four_letter_chunk_of_the_answer_is_rejected():
    assert "chunk_leak" in validate_clue("BUDGET", "Spending plan with a BUDG prefix in it", "title")


def test_clue_too_long_is_rejected():
    long_clue = "x" * 91
    assert "too_long" in validate_clue("ACTOR", long_clue, "title")


def test_clue_near_copy_of_title_is_rejected():
    title = "Performer to make directing debut this year"
    assert "near_copy_of_title" in validate_clue("ACTOR", title, title)


def test_clean_clue_has_no_violations():
    clue = "He'll step behind the camera for the first time"
    assert validate_clue("ACTOR", clue, WORD["source_title"]) == []


def test_bad_draft_clue_is_regenerated_once(strategy):
    # An empty clue always fails validation, so the draft call and its one
    # allowed retry both fire (MAX_DRAFT_TRIES == 2 creator_bulk calls),
    # and it is still recorded as failing afterwards.
    llm = ScriptedCreatorLLM(clue_by_answer={})
    clue_map, llm_results, violations = build_valid_clues([WORD], strategy, llm, seed=0, prompt_version="v1")
    assert len(llm_results) == 2
    assert violations["1A"] == ["empty"]


def test_good_draft_clue_needs_no_retry(strategy):
    llm = ScriptedCreatorLLM(clue_by_answer={"ACTOR": "He'll step behind the camera for the first time"})
    clue_map, llm_results, violations = build_valid_clues([WORD], strategy, llm, seed=0, prompt_version="v1")
    assert len(llm_results) == 1
    assert violations["1A"] == []
    assert clue_map["1A"] == "He'll step behind the camera for the first time"


def test_headline_words_are_drafted_from_their_title_only():
    from engine.creator.clues import _build_words_block

    words = [
        {"id": "1A", "answer": "SINGER", "topic": "entertainment", "group": "headline",
         "source_title": "Singer adds five tour dates", "evidence_quote": "body text that must not appear"},
        {"id": "2D", "answer": "MEDAL", "topic": "sports", "group": "body_sports",
         "source_title": "Sprinter wins", "evidence_quote": "She took home the medal"},
    ]
    block = _build_words_block(words).splitlines()
    assert 'clue_from="title only"' in block[0]
    assert "evidence=" not in block[0]
    assert "body text that must not appear" not in block[0]
    assert 'evidence="She took home the medal"' in block[1]
