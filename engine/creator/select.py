"""Grid selection: map grounded candidates to their visibility group and
call solve_grid with the strategy's exact composition as per-group
min==max limits, walking a fallback ladder when the exact composition
can't be placed. Every composition this module ever places -- the target
and any relaxed fallback -- lies inside COMPOSITION_BOUNDS; when no such
composition can be placed it fails with CreatorError instead of silently
breaking them.
"""
from __future__ import annotations

import logging
from typing import Callable

from engine.grid.solver import Candidate, SolveResult, solve_grid

from .errors import CreatorError
from .grounding import GroundedCandidate
from .strategy import (
    BODY_GROUPS,
    COMPOSITION_BOUNDS,
    GROUP_KEYS,
    TARGET_WORDS,
    Strategy,
    bounds_with_relaxed_floors,
    composition_within_bounds,
)

logger = logging.getLogger(__name__)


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


def _limits_for(composition: dict[str, int]) -> dict[str, dict[str, int]]:
    return {key: {"min": value, "max": value} for key, value in composition.items()}


def _group_counts(pool: list[GroundedCandidate]) -> dict[str, int]:
    counts: dict[str, int] = {g: 0 for g in GROUP_KEYS}
    for c in pool:
        counts[c.group] = counts.get(c.group, 0) + 1
    return counts


def _group_shortfalls(pool: list[GroundedCandidate], composition: dict[str, int]) -> list[str]:
    """Groups the pool can't fill: below the target's count, or below the
    group's hard lower bound (which no relaxed composition may undercut)."""
    counts = _group_counts(pool)
    return [
        g for g in GROUP_KEYS
        if counts.get(g, 0) < max(composition.get(g, 0), COMPOSITION_BOUNDS.get(g, (0, 0))[0])
    ]


# A nearby-composition search attempt uses a smaller budget than the exact
# rungs -- it may try many compositions, so each one must fail fast rather
# than burning the full per-puzzle budget on every candidate composition.
NEARBY_RESTARTS = 150
NEARBY_TIME_BUDGET_S = 3.0
MAX_NEARBY_ATTEMPTS = 20


def _feasible_compositions(
    target: dict[str, int],
    available: dict[str, int],
    total: int = TARGET_WORDS,
    bounds: dict[str, tuple[int, int]] = COMPOSITION_BOUNDS,
) -> list[dict[str, int]]:
    """Every composition across GROUP_KEYS that sums to `total`, stays
    inside `bounds` and never asks a group for more than the pool actually
    has in it, ordered by total absolute deviation from the target
    composition (nearest first, ties broken deterministically by group
    order) -- so relaxing moves as little as possible away from the
    strategy's intended balance, and never outside the hard bounds."""
    groups = list(GROUP_KEYS)
    lows = [bounds.get(g, (0, total))[0] for g in groups]
    caps = [min(available.get(g, 0), total, bounds.get(g, (0, total))[1]) for g in groups]
    results: list[tuple[int, list[int]]] = []

    def backtrack(i: int, remaining: int, current: list[int]) -> None:
        if i == len(groups) - 1:
            if lows[i] <= remaining <= caps[i]:
                combo = current + [remaining]
                dev = sum(abs(combo[j] - target.get(groups[j], 0)) for j in range(len(groups)))
                results.append((dev, combo))
            return
        for v in range(lows[i], min(caps[i], remaining) + 1):
            backtrack(i + 1, remaining - v, current + [v])

    backtrack(0, total, [])
    results.sort(key=lambda item: (item[0], item[1]))
    return [dict(zip(groups, combo)) for _dev, combo in results]


def _search_nearby_compositions(
    pool: list[GroundedCandidate],
    strategy: Strategy,
    seed: int,
    target: dict[str, int],
    bounds: dict[str, tuple[int, int]] = COMPOSITION_BOUNDS,
) -> tuple[SolveResult, dict[str, int]] | None:
    """Tries feasible compositions nearest the target first (by total
    deviation), skipping the exact target (already tried by earlier
    rungs), capped at MAX_NEARBY_ATTEMPTS so a large feasible set can't
    make this run unboundedly long."""
    available = _group_counts(pool)
    attempts = 0
    for composition in _feasible_compositions(target, available, bounds=bounds):
        if composition == target:
            continue
        attempts += 1
        if attempts > MAX_NEARBY_ATTEMPTS:
            break
        result = _attempt(
            pool, _limits_for(composition), strategy, seed,
            restarts=NEARBY_RESTARTS, time_budget=NEARBY_TIME_BUDGET_S,
        )
        if result is not None:
            return result, composition
    return None


def select_words(
    pool: list[GroundedCandidate],
    strategy: Strategy,
    seed: int,
    more_candidates_fn: Callable[[list[str]], list[GroundedCandidate]] | None = None,
) -> tuple[SolveResult, list[GroundedCandidate], str, dict[str, int], list[str]]:
    """Run solve_grid against the strategy's exact composition, walking the
    fallback ladder (more restarts -> one targeted creator_bulk call for
    the short groups -> search every composition WITHIN the bounds the
    enriched pool can actually support, nearest the target first ->
    CreatorError) until one of them succeeds.

    Soft body floors: if a body group (body_sports / body_entertainment /
    body_current_affairs) is still EMPTY after the targeted call, that
    group's floor drops to 0 for this puzzle only -- headline, stretch and
    every other bound still hold. CreatorError only if no valid 8-word grid
    exists even then.

    Returns (solve_result, final candidate pool used, the rung name that
    succeeded, the realized composition -- equal to the target unless a
    later rung relaxed it, always inside the (possibly floor-relaxed)
    bounds -- and floor_relaxed, the body groups whose floor was dropped)."""
    target = strategy.composition.as_dict()
    if not composition_within_bounds(target):
        raise CreatorError(f"target composition {target} is outside the hard bounds {COMPOSITION_BOUNDS}")
    exact_limits = _limits_for(target)

    # A pool with too few candidates in some group can never fill the exact
    # target, however long the search runs: skip straight to the targeted
    # extraction rung instead of burning both exact rungs' budgets.
    if not _group_shortfalls(pool, target):
        result = _attempt(pool, exact_limits, strategy, seed)
        if result is not None:
            return result, pool, "exact", target, []

        result = _attempt(
            pool, exact_limits, strategy, seed,
            restarts=strategy.grid.restarts * 2, time_budget=strategy.grid.time_budget_s * 1.5,
        )
        if result is not None:
            return result, pool, "more_restarts", target, []

    working_pool = pool
    if more_candidates_fn is not None:
        missing = _group_shortfalls(pool, target) or list(GROUP_KEYS)
        extra = more_candidates_fn(missing)
        known_answers = {c.answer for c in pool}
        working_pool = pool + [c for c in extra if c.answer not in known_answers]

        result = _attempt(working_pool, exact_limits, strategy, seed)
        if result is not None:
            return result, working_pool, "targeted_extraction", target, []

    counts = _group_counts(working_pool)
    floor_relaxed = [g for g in BODY_GROUPS if counts.get(g, 0) == 0 and COMPOSITION_BOUNDS[g][0] > 0]
    bounds = bounds_with_relaxed_floors(floor_relaxed)
    for group in floor_relaxed:
        logger.warning("floor_relaxed: %s (no candidate in this group even after the targeted call)", group)

    nearby = _search_nearby_compositions(working_pool, strategy, seed, target, bounds=bounds)
    if nearby is not None:
        result, realized = nearby
        logger.warning("composition relaxed within bounds: target %s -> realized %s", target, realized)
        return result, working_pool, "relaxed_composition", realized, floor_relaxed

    raise CreatorError(
        "could not assemble a valid 8-word grid within the composition bounds "
        f"(target {target}, pool by group {counts}, bounds {bounds}"
        + (f", floor_relaxed {floor_relaxed}" if floor_relaxed else "")
        + ")"
    )
