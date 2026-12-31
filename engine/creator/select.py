"""Grid selection: map grounded candidates to their visibility group and
call solve_grid with the strategy's exact composition as per-group
min==max limits, walking a fallback ladder when the exact composition
can't be placed.
"""
from __future__ import annotations

from typing import Callable

from engine.grid.solver import Candidate, SolveResult, solve_grid

from .errors import CreatorError
from .grounding import GroundedCandidate
from .strategy import GROUP_KEYS, Strategy


def _candidates_for_solver(pool: list[GroundedCandidate]) -> list[Candidate]:
    return [Candidate(answer=c.answer, topic=c.group) for c in pool]


def _attempt(
    pool: list[GroundedCandidate],
    topic_limits: dict,
    strategy: Strategy,
    seed: int,
    restarts: int | None = None,
    time_budget: float | None = None,
) -> SolveResult | None:
    return solve_grid(
        _candidates_for_solver(pool),
        seed=seed,
        restarts=restarts or strategy.grid.restarts,
        time_budget=time_budget or strategy.grid.time_budget_s,
        topic_limits=topic_limits,
    )


MAX_RELAXED_VARIANTS = 6


def _relaxed_limit_sets(composition: dict[str, int]) -> list[dict[str, dict[str, int]]]:
    """Alternate topic_limits, each shifting one group down by 1 and another
    up by 1 so the total stays 8: the fallback ladder's second rung. Tries
    relaxing the hardest-to-fill groups first (stretch down before
    headline down), capped at a handful of variants so a pool that can
    never reach 8 candidates fails this rung quickly rather than walking
    every combinatorial relaxation."""
    preferred_down = ["stretch", "body_current_affairs", "body_entertainment", "body_sports", "headline"]
    preferred_up = ["headline", "body_sports", "body_entertainment", "body_current_affairs", "stretch"]
    variants = []
    for down in preferred_down:
        if composition.get(down, 0) <= 0:
            continue
        for up in preferred_up:
            if up == down:
                continue
            limits = {key: {"min": value, "max": value} for key, value in composition.items()}
            limits[down] = {"min": composition[down] - 1, "max": composition[down] - 1}
            limits[up] = {"min": composition[up] + 1, "max": composition[up] + 1}
            variants.append(limits)
            if len(variants) >= MAX_RELAXED_VARIANTS:
                return variants
    return variants


def _group_shortfalls(pool: list[GroundedCandidate], composition: dict[str, int]) -> list[str]:
    counts: dict[str, int] = {}
    for c in pool:
        counts[c.group] = counts.get(c.group, 0) + 1
    return [g for g in GROUP_KEYS if counts.get(g, 0) < composition.get(g, 0)]


def select_words(
    pool: list[GroundedCandidate],
    strategy: Strategy,
    seed: int,
    more_candidates_fn: Callable[[list[str]], list[GroundedCandidate]] | None = None,
) -> tuple[SolveResult, list[GroundedCandidate], str]:
    """Run solve_grid against the strategy's exact composition, walking the
    fallback ladder (more restarts -> relax each group by +/-1 -> one
    targeted creator_bulk call for the short groups -> CreatorError) until
    one of them succeeds. Returns (solve_result, final candidate pool used,
    the rung name that succeeded)."""
    composition = strategy.composition.as_dict()
    exact_limits = strategy.topic_limits()

    result = _attempt(pool, exact_limits, strategy, seed)
    if result is not None:
        return result, pool, "exact"

    result = _attempt(
        pool, exact_limits, strategy, seed,
        restarts=strategy.grid.restarts * 2, time_budget=strategy.grid.time_budget_s * 1.5,
    )
    if result is not None:
        return result, pool, "more_restarts"

    for limits in _relaxed_limit_sets(composition):
        result = _attempt(pool, limits, strategy, seed)
        if result is not None:
            return result, pool, "relaxed"

    if more_candidates_fn is not None:
        missing = _group_shortfalls(pool, composition) or list(GROUP_KEYS)
        extra = more_candidates_fn(missing)
        known_answers = {c.answer for c in pool}
        bigger_pool = pool + [c for c in extra if c.answer not in known_answers]
        result = _attempt(bigger_pool, exact_limits, strategy, seed)
        if result is not None:
            return result, bigger_pool, "targeted_extraction"

    raise CreatorError("could not assemble a valid 8-word grid for this day's candidates")
