from __future__ import annotations

from engine.creator.strategy import load_strategy
from engine.loop.allocate import empty_group_stats
from engine.loop.controller import decide_next_strategy
from engine.loop.metrics import PersonaMetrics, RoundMetrics
from engine.loop.reflect import HistoryEntry, ReflectionResult


def _metrics(band_error_sum: int = 0) -> RoundMetrics:
    pm = PersonaMetrics(
        persona="sports_fan", words_solved=6, band_error=0, gave_up=False, attempts=8,
        in_band=True, solve_rate_by_group={}, solve_rate_by_topic={},
    )
    return RoundMetrics(
        puzzle_id="p", personas={"sports_fan": pm}, band_error_sum=band_error_sum,
        personas_in_band=1, signed_bias=0.0,
    )


def test_composition_always_comes_from_the_allocator_not_reflection():
    strategy = load_strategy()
    stats = empty_group_stats()
    stats["sports_fan"]["headline"] = (0, 20)  # terrible at headline -> allocator should move away from it

    def reflect_fn(allocation):
        # Reflection tries to also move composition -- must be ignored.
        return ReflectionResult(
            diagnosis="d",
            changes=[{"knob": "composition.move", "to": {"from": "headline", "to": "stretch"}, "rationale": "r", "expected_effect": "e"}],
            lessons_add=[], lessons_remove=[],
        ), None

    next_strategy, log = decide_next_strategy(
        strategy, _metrics(), [], {"v0": strategy}, "v1", reflect_fn, stats,
    )
    assert log["path"] == "llm"
    allocator_entries = [c for c in log["changes"] if c["knob"] == "composition.move" and c["path"] == "allocator"]
    assert len(allocator_entries) == 1
    rejected = [c for c in log["changes"] if c["knob"] == "composition.move" and c["path"] == "llm"]
    assert len(rejected) == 1
    assert rejected[0]["applied"] is False
    assert rejected[0]["reason"] == "composition_owned_by_allocator"
    assert next_strategy.composition.as_dict() == log["allocation"]["composition"]
    assert sum(next_strategy.composition.as_dict().values()) == 8


def test_non_composition_reflection_change_is_applied_alongside_allocator():
    strategy = load_strategy()
    stats = empty_group_stats()

    def reflect_fn(allocation):
        return ReflectionResult(
            diagnosis="d",
            changes=[{"knob": "clues.directness", "to": 5, "rationale": "r", "expected_effect": "e"}],
            lessons_add=["lesson"], lessons_remove=[],
        ), None

    next_strategy, log = decide_next_strategy(
        strategy, _metrics(), [], {"v0": strategy}, "v1", reflect_fn, stats,
    )
    assert next_strategy.clues.directness == strategy.clues.directness + 1
    assert "lesson" in next_strategy.lessons
    applied_clue_changes = [c for c in log["changes"] if c["knob"] == "clues.directness"]
    assert applied_clue_changes[0]["applied"] is True
    assert applied_clue_changes[0]["path"] == "llm"


def test_reflection_failure_still_applies_allocator_composition():
    strategy = load_strategy()
    stats = empty_group_stats()

    def reflect_fn(allocation):
        raise RuntimeError("quota exhausted or similar")

    next_strategy, log = decide_next_strategy(
        strategy, _metrics(), [], {"v0": strategy}, "v1", reflect_fn, stats,
    )
    assert log["path"] == "fallback"
    assert "RuntimeError" in log["fallback_reason"]
    # No clue-style change applied, but the allocator's composition still is.
    non_allocator_changes = [c for c in log["changes"] if c["path"] != "allocator"]
    assert non_allocator_changes == []
    assert sum(next_strategy.composition.as_dict().values()) == 8


def test_revert_rule_still_applies_to_non_composition_knobs():
    strategy_v0 = load_strategy()
    strategy_v1 = strategy_v0.model_copy(update={
        "version": "v1",
        "clues": strategy_v0.clues.model_copy(update={"directness": 1}),
    })
    history = [HistoryEntry(round=1, news_date="2026-12-24", strategy_version="v0",
                             band_error_sum=0, personas_in_band=3, signed_bias=0.0)]
    stats = empty_group_stats()

    def reflect_fn(allocation):
        return ReflectionResult(diagnosis="", changes=[], lessons_add=[], lessons_remove=[]), None

    # Round 2's E is terrible (>= best(0) + 2), so the base should revert to v0.
    next_strategy, log = decide_next_strategy(
        strategy_v1, _metrics(band_error_sum=5), history, {"v0": strategy_v0, "v1": strategy_v1},
        "v2", reflect_fn, stats,
    )
    assert log["revert"] is not None
    assert log["revert"]["to_version"] == "v0"
    assert next_strategy.clues.directness == strategy_v0.clues.directness
