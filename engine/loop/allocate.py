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

from engine.creator.strategy import GROUP_KEYS
from engine.loop.metrics import band_error
from engine.player.personas import PERSONA_ORDER

# Beta(1, 1) (uniform) prior: p = (solved + 1) / (attempts + 2).
BETA_PRIOR = 1.0

GroupStats = dict[str, dict[str, tuple[int, int]]]  # persona -> group -> (solved, attempts)


@dataclass(frozen=True)
class AllocationDecision:
    composition: dict[str, int]
    expected_solves: dict[str, float]
    expected_band_error_sum: float
    current_expected_band_error_sum: float
    changed: bool
    move: dict[str, str] | None  # {"from": group, "to": group}, or None if the current composition was kept

    def to_dict(self) -> dict:
        return {
            "composition": self.composition,
            "expected_solves": self.expected_solves,
            "expected_band_error_sum": self.expected_band_error_sum,
            "current_expected_band_error_sum": self.current_expected_band_error_sum,
            "changed": self.changed,
            "move": self.move,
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


def _neighboring_compositions(composition: dict[str, int]) -> list[tuple[dict[str, int], dict[str, str]]]:
    """Every composition reachable by moving exactly one word from a
    nonempty group to a different group, keeping the total at 8 and every
    count within its existing bounds (a single word moved never pushes a
    count negative or past the 8-word total, so no extra bound check is
    needed beyond "the source group has at least one word to give")."""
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
            neighbors.append((candidate, {"from": frm, "to": to}))
    return neighbors


def decide_allocation(current_composition: dict[str, int], stats: GroupStats) -> AllocationDecision:
    """Searches every composition one word-move away from
    current_composition and picks whichever minimizes the expected sum of
    band errors (lower is better); ties -- including a neighbor merely
    equal to the current composition's expected error -- keep the current
    composition, so the allocator never churns without genuine expected
    benefit."""
    probs = estimate_probabilities(stats)
    current_be = expected_band_error_sum(current_composition, probs)

    best_composition = dict(current_composition)
    best_be = current_be
    best_move: dict[str, str] | None = None

    for candidate, move in _neighboring_compositions(current_composition):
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
        changed=best_move is not None,
        move=best_move,
    )
