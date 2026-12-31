from __future__ import annotations

import dataclasses

import pytest

from engine.creator.errors import CreatorError
from engine.creator.grounding import GroundedCandidate
from engine.creator.select import select_words

from conftest import WORDS


def _candidate(answer: str) -> GroundedCandidate:
    meta = WORDS[answer]
    return GroundedCandidate(
        answer=answer,
        display_form=answer.title(),
        article_id=meta["article"],
        article_topic=meta["topic"],
        group=meta["group"],
        evidence_quote=meta["quote"],
        why_newsworthy="n/a",
        answer_type="key_term",
        source_title=meta["title"],
        source_url=f"https://example.com/{meta['article']}",
        source_date="2026-12-30",
    )


FULL_POOL = [_candidate(answer) for answer in WORDS]


def test_composition_is_respected_in_the_placed_words(strategy):
    solve_result, pool, rung, realized = select_words(FULL_POOL, strategy, seed=1)
    assert rung == "exact"
    assert realized == strategy.composition.as_dict()
    placed_answers = {p.answer for p in solve_result.placements}
    assert placed_answers == set(WORDS)

    counts: dict[str, int] = {}
    for c in pool:
        if c.answer in placed_answers:
            counts[c.group] = counts.get(c.group, 0) + 1
    assert counts == strategy.composition.as_dict()


def test_targeted_extraction_rung_used_when_pool_is_short(fast_strategy):
    short_pool = [c for c in FULL_POOL if c.answer not in {"RUPEE", "MERGER"}]
    seen_missing: list[str] = []

    def more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        seen_missing.extend(missing_groups)
        return [_candidate("RUPEE"), _candidate("MERGER")]

    # The merged-back pool is the full known-good 8-word set again, so the
    # final attempt (against the strategy's real composition) succeeds even
    # with a tiny search budget.
    solve_result, pool, rung, realized = select_words(
        short_pool, fast_strategy, seed=1, more_candidates_fn=more_candidates
    )
    assert rung == "targeted_extraction"
    assert realized == fast_strategy.composition.as_dict()
    assert len(solve_result.placements) == 8
    assert "body_current_affairs" in seen_missing
    assert "stretch" in seen_missing


def test_raises_creator_error_when_pool_stays_too_small(fast_strategy):
    short_pool = [c for c in FULL_POOL if c.answer not in {"RUPEE", "MERGER"}]
    with pytest.raises(CreatorError):
        select_words(short_pool, fast_strategy, seed=1)


def test_relaxed_composition_rung_used_when_two_groups_are_empty(fast_strategy):
    # The exact same known-good, reliably-interlocking 8-word set FULL_POOL
    # always uses -- but RUPEE and MERGER are relabelled to "headline" (as
    # if grounding had found them only in some other article's title), so
    # body_current_affairs and stretch have zero real candidates at once.
    # solve_grid can still place all 8 words (nothing about their answers
    # or geometry changed); only the composition the strategy wanted is
    # infeasible, which is exactly what this rung exists to relax.
    pool = [
        dataclasses.replace(c, group="headline") if c.answer in {"RUPEE", "MERGER"} else c
        for c in FULL_POOL
    ]

    solve_result, final_pool, rung, realized = select_words(pool, fast_strategy, seed=1)
    assert rung == "relaxed_composition"
    assert realized != fast_strategy.composition.as_dict()
    assert realized["body_current_affairs"] == 0
    assert realized["stretch"] == 0
    assert sum(realized.values()) == 8
    assert len(solve_result.placements) == 8
    assert {p.answer for p in solve_result.placements} == set(WORDS)
