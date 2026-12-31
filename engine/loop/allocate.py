"""Model-based composition allocator: a pure-code replacement for letting
the reflection LLM move words between visibility groups. Clue-style knobs
(directness, wordplay, fill-in-blank) shift every persona's solve rate
together and can't correct one persona's deficit on their own -- only the
composition (how many words come from each persona's own topic) can. This
module estimates each persona's per-group solve probability from every
completed round so far and picks the single best one-word move.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.creator.strategy import GROUP_KEYS, TARGET_WORDS
from engine.loop.metrics import band_error
from engine.player.personas import PERSONA_ORDER

# Beta(1, 1) (uniform) prior: p = (solved + 1) / (attempts + 2).
BETA_PRIOR = 1.0

# Hard per-group bounds on any composition the allocator may choose. Every
# persona keeps at least one word from its own topic's body (without it, a
# purely expected-band-error search drifts toward all-headline puzzles and
# starves each fan of the content it is best at -- run 2 showed exactly
# that), headline stays in 3..5 and stretch (solved by almost nobody) in
# 0..1. Sum is always TARGET_WORDS.
COMPOSITION_BOUNDS: dict[str, tuple[int, int]] = {
    "headline": (3, 5),
    "body_sports": (1, TARGET_WORDS),
    "body_entertainment": (1, TARGET_WORDS),
    "body_current_affairs": (1, TARGET_WORDS),
    "stretch": (0, 1),
}

GroupStats = dict[str, dict[str, tuple[int, int]]]  # persona -> group -> (solved, attempts)


@dataclass(frozen=True)
class AllocationDecision:
    composition: dict[str, int]
    expected_solves: dict[str, float]
    expected_band_error_sum: float
    current_expected_band_error_sum: float
    changed: bool
    move: dict[str, str] | None  # {"from": group, "to": group}, or None if the current composition was kept
    # Set when the current composition was itself outside the bounds and
    # had to be projected onto the nearest in-bounds one first.
    projected_from: dict[str, int] | None = None

    def to_dict(self) -> dict:
        return {
            "composition": self.composition,
            "expected_solves": self.expected_solves,
            "expected_band_error_sum": self.expected_band_error_sum,
            "current_expected_band_error_sum": self.current_expected_band_error_sum,
            "changed": self.changed,
            "move": self.move,
            "projected_from": self.projected_from,
        }


def empty_group_stats() -> GroupStats:
    return {persona: {group: (0, 0) for group in GROUP_KEYS} for persona in PERSONA_ORDER}


def accumulate_round_stats(stats: GroupStats, words: list[dict]) -> GroupStats:
    """Folds one round's word outcomes into pooled stats. `words`: dicts
    with at least "group", "solved_by", "missed_by" (the shape
    diagnose.py's RoundDiagnosis.words / WordDiagnosis.to_dict() produce).
    Attempts = solved + missed; a word a persona never reached (gave up
    before it) contributes to neither, since it says nothing about that
    persona's skill at that group."""
    merged: GroupStats = {p: dict(stats.get(p, {})) for p in PERSONA_ORDER}
    for w in words:
        group = w.get("group")
        if group not in GROUP_KEYS:
            continue
        for persona in w.get("solved_by", []):
            solved, attempts = merged[persona].get(group, (0, 0))
            merged[persona][group] = (solved + 1, attempts + 1)
        for persona in w.get("missed_by", []):
            solved, attempts = merged[persona].get(group, (0, 0))
            merged[persona][group] = (solved, attempts + 1)
    return merged


def pooled_stats_from_rounds(rounds_words: list[list[dict]]) -> GroupStats:
    """rounds_words: one list of word-outcome dicts per completed round,
    oldest first. Pools every round so far (Beta smoothing is applied
    later, in estimate_probabilities, not here)."""
    stats = empty_group_stats()
    for words in rounds_words:
        stats = accumulate_round_stats(stats, words)
    return stats


def estimate_probabilities(stats: GroupStats) -> dict[str, dict[str, float]]:
    """Beta(1,1)-smoothed per-persona, per-group solve probability."""
    probs: dict[str, dict[str, float]] = {}
    for persona in PERSONA_ORDER:
        probs[persona] = {}
        for group in GROUP_KEYS:
            solved, attempts = stats.get(persona, {}).get(group, (0, 0))
            probs[persona][group] = (solved + BETA_PRIOR) / (attempts + 2 * BETA_PRIOR)
    return probs


def expected_solves(composition: dict[str, int], probs: dict[str, dict[str, float]]) -> dict[str, float]:
    return {
        persona: sum(composition.get(group, 0) * probs[persona][group] for group in GROUP_KEYS)
        for persona in PERSONA_ORDER
    }


def expected_band_error_sum(composition: dict[str, int], probs: dict[str, dict[str, float]]) -> float:
    return sum(band_error(s) for s in expected_solves(composition, probs).values())


def within_bounds(composition: dict[str, int], bounds: dict[str, tuple[int, int]] | None) -> bool:
    if sum(composition.get(g, 0) for g in GROUP_KEYS) != TARGET_WORDS:
        return False
    if any(composition.get(g, 0) < 0 for g in GROUP_KEYS):
        return False
    if bounds is None:
        return True
    return all(lo <= composition.get(g, 0) <= hi for g, (lo, hi) in bounds.items())


def all_valid_compositions(bounds: dict[str, tuple[int, int]] | None) -> list[dict[str, int]]:
    """Every composition summing to TARGET_WORDS within bounds, in a fixed
    deterministic order."""
    out: list[dict[str, int]] = []

    def rec(i: int, remaining: int, acc: list[int]) -> None:
        if i == len(GROUP_KEYS) - 1:
            candidate = dict(zip(GROUP_KEYS, acc + [remaining]))
            if within_bounds(candidate, bounds):
                out.append(candidate)
            return
        for v in range(remaining + 1):
            rec(i + 1, remaining - v, acc + [v])

    rec(0, TARGET_WORDS, [])
    return out


def _neighboring_compositions(
    composition: dict[str, int], bounds: dict[str, tuple[int, int]] | None
) -> list[tuple[dict[str, int], dict[str, str]]]:
    """Every in-bounds composition reachable by moving exactly one word
    from one group to a different group (total stays TARGET_WORDS)."""
    neighbors = []
    for frm in GROUP_KEYS:
        if composition.get(frm, 0) <= 0:
            continue
        for to in GROUP_KEYS:
            if to == frm:
                continue
            candidate = dict(composition)
            candidate[frm] = candidate.get(frm, 0) - 1
            candidate[to] = candidate.get(to, 0) + 1
            if within_bounds(candidate, bounds):
                neighbors.append((candidate, {"from": frm, "to": to}))
    return neighbors


def _l1(a: dict[str, int], b: dict[str, int]) -> int:
    return sum(abs(a.get(g, 0) - b.get(g, 0)) for g in GROUP_KEYS)


def decide_allocation(
    current_composition: dict[str, int],
    stats: GroupStats,
    bounds: dict[str, tuple[int, int]] | None = COMPOSITION_BOUNDS,
) -> AllocationDecision:
    """Searches every in-bounds composition one word-move away from
    current_composition and picks whichever minimizes the expected sum of
    band errors (lower is better); ties -- including a neighbor merely
    equal to the current composition's expected error -- keep the current
    composition, so the allocator never churns without genuine expected
    benefit. If current_composition is itself out of bounds (e.g. a
    strategy written before the bounds existed), it is first projected
    onto the nearest in-bounds composition (fewest words moved, ties
    broken by expected band error) and the search starts from there."""
    probs = estimate_probabilities(stats)
    original = dict(current_composition)
    projected_from: dict[str, int] | None = None

    if not within_bounds(original, bounds):
        valid = all_valid_compositions(bounds)
        start = min(valid, key=lambda c: (_l1(c, original), expected_band_error_sum(c, probs)))
        projected_from = original
    else:
        start = original

    current_be = expected_band_error_sum(original, probs)
    best_composition = dict(start)
    best_be = expected_band_error_sum(start, probs)
    best_move: dict[str, str] | None = None

    for candidate, move in _neighboring_compositions(start, bounds):
        be = expected_band_error_sum(candidate, probs)
        if be < best_be - 1e-9:
            best_be = be
            best_composition = candidate
            best_move = move

    return AllocationDecision(
        composition=best_composition,
        expected_solves=expected_solves(best_composition, probs),
        expected_band_error_sum=best_be,
        current_expected_band_error_sum=current_be,
        changed=best_composition != original,
        move=best_move,
        projected_from=projected_from,
    )
