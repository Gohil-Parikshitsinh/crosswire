from __future__ import annotations

import json

from datetime import date, datetime, timezone

from engine.creator.creator import create_puzzle
from engine.models import Attempt, Play
from engine.news.models import Article, DayCorpus
from tools.check_puzzle import check

from conftest import WORDS, raw_candidates_payload
from creator_fake_llm import ScriptedCreatorLLM

# Clues written in different words from their source titles, grounded in
# the right title/body, none containing their own answer or a 4+ letter
# chunk of it.
GOOD_CLUES = {
    "SINGER": "A chart-topping performer just extended a sold-out run",
    "WICKET": "A single delivery decided a nail-biting finish",
    "ALBUM": "A group's unannounced new record landed right after dark",
    "LEAGUE": "Fresh five-side competition kicks off with hopes of bigger crowds",
    "MEDAL": "Her stunning final lap earned a first-ever podium finish",
    "ACTOR": "He's stepping behind the camera for the very first time",
    "RUPEE": "Currency that held firm against the dollar overnight",
    "MERGER": "Quiet deal joins two rival companies into one",
}


def _all_correct_plays(puzzle) -> list[Play]:
    return [
        Play(
            persona=persona,
            attempts=[Attempt(word=w.id, guess=w.answer) for w in puzzle.words],
            gave_up=False,
            words_solved=len(puzzle.words),
        )
        for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan")
    ]


def _check_with_scripted_plays(puzzle) -> list[str]:
    puzzle_dict = puzzle.model_dump()
    puzzle_dict["plays"] = [p.model_dump() for p in _all_correct_plays(puzzle)]
    return check(puzzle_dict)


def test_create_puzzle_happy_path_passes_official_checker(synthetic_corpus, strategy, tmp_path):
    llm = ScriptedCreatorLLM(extract_responses=[raw_candidates_payload()], clue_by_answer=GOOD_CLUES)
    puzzle, trace = create_puzzle(synthetic_corpus, strategy, llm, puzzle_id="test-1", seed=1, traces_dir=tmp_path)

    assert {w.answer for w in puzzle.words} == set(WORDS)
    assert len(puzzle.words) == 8
    assert trace.selection_rung == "exact"
    assert trace.llm_calls == {"creator_bulk": 2, "creator_polish": 1, "judge": 1}
    assert llm.polish_calls == 1
    assert llm.judge_calls == 1
    assert trace.target_composition == strategy.composition.as_dict()
    assert trace.realized_composition == trace.target_composition
    saved = json.loads((tmp_path / "test-1.json").read_text(encoding="utf-8"))
    assert saved["target_composition"] == trace.target_composition
    assert saved["realized_composition"] == trace.realized_composition
    assert saved["composition_bounds"]["headline"] == [3, 5]
    assert saved["composition_bounds"]["stretch"] == [0, 1]

    assert _check_with_scripted_plays(puzzle) == []


def test_same_seed_produces_the_same_puzzle(synthetic_corpus, strategy, tmp_path):
    def _create(traces_dir):
        llm = ScriptedCreatorLLM(extract_responses=[raw_candidates_payload()], clue_by_answer=GOOD_CLUES)
        return create_puzzle(synthetic_corpus, strategy, llm, puzzle_id="det", seed=7, traces_dir=traces_dir)

    puzzle1, trace1 = _create(tmp_path / "a")
    puzzle2, trace2 = _create(tmp_path / "b")

    assert puzzle1.model_dump() == puzzle2.model_dump()
    assert trace1.selection_rung == trace2.selection_rung
    assert trace1.placed_words == trace2.placed_words


def _corpus_with_extra_article(base_corpus: DayCorpus, article: Article) -> DayCorpus:
    return DayCorpus(
        date=base_corpus.date,
        articles=list(base_corpus.articles) + [article],
        corpus_sha256=base_corpus.corpus_sha256,
        fetched_at=base_corpus.fetched_at,
    )


def test_structural_clue_violation_excludes_word_before_the_judge_ever_sees_it(synthetic_corpus, fast_strategy, tmp_path):
    # MERGER's clue is deliberately bad (contains its own answer), and the
    # fake always returns that same scripted clue for MERGER no matter how
    # many times it's asked -- so build_valid_clues' own redraft can't fix
    # it either. A clue that still leaks its own answer must never reach
    # the judge or the final puzzle, so it is excluded and replaced by a
    # fresh STARTUP candidate (fetched through the one targeted
    # creator_bulk call) before the judge is ever called.
    startup_article = Article(
        id="other-2",
        title="Local firm announces new workspace expansion plans",
        url="https://example.com/other-2",
        published_at_utc=datetime(2026, 12, 30, 6, tzinfo=timezone.utc),
        published_date_ist=date(2026, 12, 30),
        section_id="other", topic="other", subtopic="misc", tag_source="section",
        trail_text="Local firm announces new workspace expansion plans",
        body="The startup raised fresh funding this quarter to expand its team.",
        word_count=12,
    )
    corpus = _corpus_with_extra_article(synthetic_corpus, startup_article)

    clue_by_answer = dict(GOOD_CLUES)
    clue_by_answer["MERGER"] = "A merger deal joins two rival firms"
    clue_by_answer["STARTUP"] = "Fresh funding helped the new venture grow its team"

    startup_payload = {
        "candidates": [
            {
                "answer": "STARTUP",
                "display_form": "Startup",
                "article_id": "other-2",
                "evidence_quote": startup_article.body,
                "why_newsworthy": "Local funding news matters to readers.",
                "answer_type": "key_term",
            }
        ]
    }

    llm = ScriptedCreatorLLM(
        extract_responses=[raw_candidates_payload(), startup_payload],
        clue_by_answer=clue_by_answer,
    )

    puzzle, trace = create_puzzle(corpus, fast_strategy, llm, puzzle_id="judge-fail", seed=3, traces_dir=tmp_path)

    answers = {w.answer for w in puzzle.words}
    assert "MERGER" not in answers
    assert "STARTUP" in answers
    assert len(puzzle.words) == 8
    assert trace.selection_rung == "targeted_extraction"
    # The judge never even saw MERGER -- there was nothing left for it to
    # reject, since the structural check caught the leak first.
    assert trace.excluded_after_judge == []
    assert llm.judge_calls == 1
    assert llm.polish_calls == 1

    assert _check_with_scripted_plays(puzzle) == []


def test_judge_rejection_of_an_otherwise_clean_clue_excludes_word_and_recovers(synthetic_corpus, fast_strategy, tmp_path):
    # MERGER's clue is structurally clean (no leak), so it reaches the
    # judge; the judge alone flags it (a purely semantic rejection the
    # structural check can't catch), the single post-judge regeneration
    # can't fix it either (the fake always returns the same scripted clue
    # for a given answer), and it must be excluded and replaced by a fresh
    # STARTUP candidate fetched through the one targeted creator_bulk call.
    startup_article = Article(
        id="other-2",
        title="Local firm announces new workspace expansion plans",
        url="https://example.com/other-2",
        published_at_utc=datetime(2026, 12, 30, 6, tzinfo=timezone.utc),
        published_date_ist=date(2026, 12, 30),
        section_id="other", topic="other", subtopic="misc", tag_source="section",
        trail_text="Local firm announces new workspace expansion plans",
        body="The startup raised fresh funding this quarter to expand its team.",
        word_count=12,
    )
    corpus = _corpus_with_extra_article(synthetic_corpus, startup_article)

    clue_by_answer = dict(GOOD_CLUES)
    clue_by_answer["STARTUP"] = "Fresh funding helped the new venture grow its team"

    startup_payload = {
        "candidates": [
            {
                "answer": "STARTUP",
                "display_form": "Startup",
                "article_id": "other-2",
                "evidence_quote": startup_article.body,
                "why_newsworthy": "Local funding news matters to readers.",
                "answer_type": "key_term",
            }
        ]
    }

    llm = ScriptedCreatorLLM(
        extract_responses=[raw_candidates_payload(), startup_payload],
        clue_by_answer=clue_by_answer,
        # The post-judge regeneration returns a clue that still leaks the
        # answer, distinct from MERGER's clean initial draft above, so
        # the local recheck (structural only) correctly rejects it.
        redraft_clue_by_answer={"MERGER": "A merger deal joins two rival firms"},
        judge_by_answer={"MERGER": {"leaks_answer": True, "fairness": 1}},
    )

    puzzle, trace = create_puzzle(corpus, fast_strategy, llm, puzzle_id="judge-fail-2", seed=3, traces_dir=tmp_path)

    answers = {w.answer for w in puzzle.words}
    assert "MERGER" not in answers
    assert "STARTUP" in answers
    assert len(puzzle.words) == 8
    assert trace.selection_rung == "targeted_extraction"
    assert len(trace.excluded_after_judge) == 1
    assert llm.judge_calls == 1
    assert llm.polish_calls == 1

    assert _check_with_scripted_plays(puzzle) == []
