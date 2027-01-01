from __future__ import annotations

import dataclasses

import pytest

from engine.creator.errors import CreatorError
from engine.creator.grounding import GroundedCandidate
from engine.creator.select import _feasible_compositions, select_words
from engine.creator.strategy import GROUP_KEYS, Composition, bounds_with_relaxed_floors, composition_within_bounds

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
    solve_result, pool, rung, realized, floor_relaxed = select_words(FULL_POOL, strategy, seed=1)
    assert floor_relaxed == []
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
    solve_result, pool, rung, realized, floor_relaxed = select_words(
        short_pool, fast_strategy, seed=1, more_candidates_fn=more_candidates
    )
    assert floor_relaxed == []
    assert rung == "targeted_extraction"
    assert realized == fast_strategy.composition.as_dict()
    assert len(solve_result.placements) == 8
    assert "body_current_affairs" in seen_missing
    assert "stretch" in seen_missing


def test_raises_creator_error_when_pool_stays_too_small(fast_strategy):
    short_pool = [c for c in FULL_POOL if c.answer not in {"RUPEE", "MERGER"}]
    with pytest.raises(CreatorError):
        select_words(short_pool, fast_strategy, seed=1)


def test_relaxed_composition_rung_stays_within_bounds_when_stretch_is_empty(fast_strategy):
    # The exact same known-good, reliably-interlocking 8-word set FULL_POOL
    # always uses -- but MERGER is relabelled to "headline" (as if grounding
    # had found it only in some other article's title), so the stretch
    # group has zero real candidates. solve_grid can still place all 8 words;
    # only the target composition is infeasible, and the nearest composition
    # INSIDE the bounds (headline 5, stretch 0) is what the relaxed rung uses.
    pool = [dataclasses.replace(c, group="headline") if c.answer == "MERGER" else c for c in FULL_POOL]

    solve_result, final_pool, rung, realized, floor_relaxed = select_words(pool, fast_strategy, seed=1)
    assert rung == "relaxed_composition"
    assert floor_relaxed == []  # stretch has no floor to relax; no body group is empty
    assert realized == {
        "headline": 5, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 0,
    }
    assert composition_within_bounds(realized)
    assert {p.answer for p in solve_result.placements} == set(WORDS)


def test_empty_body_group_fails_cleanly_instead_of_breaking_its_floor(fast_strategy):
    # RUPEE and MERGER both relabelled "headline": body_current_affairs is
    # empty and headline has 6. Every placeable 8-word grid would need
    # body_current_affairs = 0 (below its floor of 1) or headline = 6 (above
    # its cap of 5), so after the targeted extra-candidate call for the
    # missing group comes back empty, selection must raise -- never
    # silently place an out-of-bounds grid.
    pool = [
        dataclasses.replace(c, group="headline") if c.answer in {"RUPEE", "MERGER"} else c
        for c in FULL_POOL
    ]
    asked_for: list[str] = []

    def more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        asked_for.extend(missing_groups)
        return []

    # body_current_affairs' floor does relax (the group is empty even after
    # the targeted call), but the only placeable grid still needs headline
    # 6 > 5, and headline is never relaxed -- so this still fails cleanly.
    with pytest.raises(CreatorError, match="within the composition bounds") as info:
        select_words(pool, fast_strategy, seed=1, more_candidates_fn=more_candidates)
    assert "body_current_affairs" in asked_for  # (stretch is short of its target too)
    assert "floor_relaxed ['body_current_affairs']" in str(info.value)


def test_round4_case_two_stretch_words_is_never_placed(fast_strategy):
    # Run 3 round 4 (2026-12-27): too few headline candidates, and the old
    # fill-in placed headline 3 + stretch 2. Reproduce the shape: ALBUM
    # relabelled to "stretch" leaves headline 3 and stretch 2 -- the only
    # placeable 8-word grid. Stretch is capped at 1, so this must fail
    # (after asking for more headline candidates), not exceed the cap.
    pool = [dataclasses.replace(c, group="stretch") if c.answer == "ALBUM" else c for c in FULL_POOL]
    asked_for: list[str] = []

    def more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        asked_for.extend(missing_groups)
        return []

    with pytest.raises(CreatorError):
        select_words(pool, fast_strategy, seed=1, more_candidates_fn=more_candidates)
    assert asked_for == ["headline"]


def test_target_outside_bounds_is_refused(fast_strategy):
    out_of_bounds = Composition(
        headline=4, body_sports=1, body_entertainment=1, body_current_affairs=0, stretch=2
    )
    strategy = fast_strategy.model_copy(update={"composition": out_of_bounds})
    with pytest.raises(CreatorError, match="outside the hard bounds"):
        select_words(FULL_POOL, strategy, seed=1)


def test_feasible_compositions_never_leave_the_bounds():
    plenty = {g: 8 for g in GROUP_KEYS}
    target = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    compositions = _feasible_compositions(target, plenty)
    assert compositions, "the bounds admit many compositions"
    assert all(composition_within_bounds(c) for c in compositions)
    assert compositions[0] == target
    for c in compositions:
        assert 3 <= c["headline"] <= 5
        assert c["stretch"] <= 1
        assert min(c["body_sports"], c["body_entertainment"], c["body_current_affairs"]) >= 1


# --- soft body floors --------------------------------------------------------


def test_empty_body_group_after_targeted_call_relaxes_only_that_floor(fast_strategy):
    # MEDAL relabelled "headline": body_sports has no candidate at all. The
    # targeted call is asked for it and returns nothing, so body_sports'
    # floor drops to 0 for this puzzle: headline 5 (cap), the other body
    # groups 1 each (floors kept), stretch 1.
    pool = [dataclasses.replace(c, group="headline") if c.answer == "MEDAL" else c for c in FULL_POOL]
    asked_for: list[str] = []

    def more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        asked_for.extend(missing_groups)
        return []

    solve_result, _pool, rung, realized, floor_relaxed = select_words(
        pool, fast_strategy, seed=1, more_candidates_fn=more_candidates
    )
    assert "body_sports" in asked_for
    assert floor_relaxed == ["body_sports"]
    assert rung == "relaxed_composition"
    assert realized == {
        "headline": 5, "body_sports": 0, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1,
    }
    assert not composition_within_bounds(realized)
    assert composition_within_bounds(realized, bounds_with_relaxed_floors(["body_sports"]))
    assert len(solve_result.placements) == 8


def test_targeted_call_that_finds_the_missing_body_word_means_no_floor_relaxed(fast_strategy):
    short_pool = [c for c in FULL_POOL if c.answer != "MEDAL"]

    def more_candidates(missing_groups: list[str]) -> list[GroundedCandidate]:
        return [_candidate("MEDAL")] if "body_sports" in missing_groups else []

    *_rest, realized, floor_relaxed = select_words(short_pool, fast_strategy, seed=1, more_candidates_fn=more_candidates)
    assert floor_relaxed == []
    assert realized == fast_strategy.composition.as_dict()


def test_only_body_floors_can_be_relaxed():
    relaxed = bounds_with_relaxed_floors(["body_sports", "body_entertainment"])
    assert relaxed["body_sports"] == (0, 8) and relaxed["body_entertainment"] == (0, 8)
    assert relaxed["headline"] == (3, 5) and relaxed["stretch"] == (0, 1)
    assert relaxed["body_current_affairs"] == (1, 8)
    with pytest.raises(ValueError):
        bounds_with_relaxed_floors(["headline"])
