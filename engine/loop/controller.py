"""Controller: decides each round's next Strategy. Composition comes
entirely from engine.loop.allocate's pooled statistical model (no LLM,
always succeeds); every other knob comes from the reflection step's one
proposed change (or none, if that call is unavailable), validated and
clamped in code; the revert rule and strategy-version saving are
unchanged. No LLM call lives here -- reflect.py made the one call, this
module only turns its output (or its absence) into a Strategy.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from engine.creator.strategy import Strategy
from engine.loop.allocate import AllocationDecision, GroupStats, decide_allocation
from engine.loop.metrics import RoundMetrics
from engine.loop.reflect import HistoryEntry, ReflectionResult

MAX_CHANGES = 1
MAX_LESSONS = 6
REVERT_THRESHOLD = 2  # this round's E >= best-so-far's E + this -> revert the base

# How far a numeric knob may move in one round, and its Strategy bounds
# (kept in lockstep with the Field(ge=.., le=..) constraints in strategy.py).
NUMERIC_STEP: dict[str, float] = {
    "clues.directness": 1,
    "clues.fill_in_blank_max": 1,
    "clues.wordplay_max": 1,
    "answers.min_len": 1,
    "answers.max_len": 1,
    "answers.max_len8plus": 1,
    "candidates.count": 4,
    "candidates.min_per_topic": 1,
    "grid.restarts": 200,
    "grid.time_budget_s": 5.0,
    "grid.beam": 1,
}
NUMERIC_BOUNDS: dict[str, tuple[float, float]] = {
    "clues.directness": (1, 5),
    "clues.fill_in_blank_max": (0, 8),
    "clues.wordplay_max": (0, 8),
    "answers.min_len": (3, 9),
    "answers.max_len": (3, 9),
    "answers.max_len8plus": (0, 8),
    "candidates.count": (8, 60),
    "candidates.min_per_topic": (0, 30),
    "grid.restarts": (1, 20000),
    "grid.time_budget_s": (0.1, 120),
    "grid.beam": (1, 20),
}
BOOL_KNOBS = {"clues.context_hint", "answers.prefer_short_name_form"}


def _to_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def _try_apply(working: dict, knob: str, to: object) -> tuple[dict | None, str]:
    """Returns (trial working-dict, note). trial is None if the change is
    rejected outright (unknown knob or malformed/no-op value). Composition
    is not a knob this function handles at all -- engine.loop.allocate
    owns it entirely; see apply_changes' forced_composition."""
    if knob in BOOL_KNOBS:
        section, field = knob.split(".")
        current = working[section][field]
        new_val = _to_bool(to)
        if new_val == current:
            return None, "no_op"
        sect = dict(working[section])
        sect[field] = new_val
        trial = dict(working)
        trial[section] = sect
        return trial, "ok"

    if knob in NUMERIC_STEP:
        section, field = knob.split(".")
        current = working[section][field]
        step = NUMERIC_STEP[knob]
        try:
            target = float(to)
        except (TypeError, ValueError):
            return None, "malformed_to"
        if not isinstance(current, float):
            target = round(target)
        target = max(current - step, min(current + step, target))
        lo, hi = NUMERIC_BOUNDS[knob]
        target = max(lo, min(hi, target))
        if not isinstance(current, float):
            target = int(target)
        if target == current:
            return None, "no_op"
        sect = dict(working[section])
        sect[field] = target
        trial = dict(working)
        trial[section] = sect
        return trial, "ok"

    return None, "unknown_knob"


def apply_changes(
    strategy: Strategy,
    raw_changes: list[dict],
    lessons_add: list[str],
    lessons_remove: list[str],
    next_version: str,
    forced_composition: dict[str, int] | None = None,
) -> tuple[Strategy, list[dict]]:
    """Validate and clamp each proposed change against a trial Strategy,
    applying only those that survive; merge lesson adds/removes, capped at
    MAX_LESSONS. forced_composition (from engine.loop.allocate, already
    validated: sums to 8, every count non-negative) replaces the
    strategy's composition outright, before any knob change is tried --
    raw_changes must never itself contain a "composition.move" entry; the
    caller is responsible for filtering those out. Returns (next
    strategy, per-change application log)."""
    working = strategy.model_dump()
    if forced_composition is not None:
        working["composition"] = dict(forced_composition)
    applied_log: list[dict] = []

    for change in raw_changes[:MAX_CHANGES]:
        knob = change.get("knob") if isinstance(change, dict) else None
        to = change.get("to") if isinstance(change, dict) else None
        entry = {
            "knob": knob,
            "requested_to": to,
            "rationale": change.get("rationale", "") if isinstance(change, dict) else "",
            "expected_effect": change.get("expected_effect", "") if isinstance(change, dict) else "",
        }
        if not isinstance(knob, str):
            applied_log.append({**entry, "applied": False, "reason": "malformed_change"})
            continue
        trial, note = _try_apply(working, knob, to)
        if trial is None:
            applied_log.append({**entry, "applied": False, "reason": note})
            continue
        try:
            Strategy.model_validate({**trial, "version": next_version})
        except ValidationError as exc:
            applied_log.append({**entry, "applied": False, "reason": f"invalid_resulting_strategy: {exc.error_count()} error(s)"})
            continue
        working = trial
        section, field = knob.split(".")
        applied_log.append({**entry, "applied": True, "applied_to": working[section][field]})

    lessons = list(working.get("lessons", []))
    for lesson in lessons_remove:
        lessons = [x for x in lessons if x != lesson]
    for lesson in lessons_add[:2]:
        if lesson not in lessons:
            lessons.append(lesson)
    if len(lessons) > MAX_LESSONS:
        lessons = lessons[-MAX_LESSONS:]
    working["lessons"] = lessons
    working["version"] = next_version

    next_strategy = Strategy.model_validate(working)
    return next_strategy, applied_log


def maybe_revert_base(
    current_strategy: Strategy,
    current_metrics: RoundMetrics,
    prior_history: list[HistoryEntry],
    strategy_by_version: dict[str, Strategy],
) -> tuple[Strategy, dict | None]:
    """If this round's E is REVERT_THRESHOLD or more worse than the best
    prior round's E, the next strategy is built from that best round's
    strategy instead of from this round's (which just under-performed)."""
    if not prior_history:
        return current_strategy, None
    best = min(prior_history, key=lambda h: h.band_error_sum)
    if current_metrics.band_error_sum < best.band_error_sum + REVERT_THRESHOLD:
        return current_strategy, None
    reverted = strategy_by_version.get(best.strategy_version)
    if reverted is None or reverted.version == current_strategy.version:
        return current_strategy, None
    return reverted, {
        "reverted": True,
        "from_version": current_strategy.version,
        "to_version": best.strategy_version,
        "current_E": current_metrics.band_error_sum,
        "best_prior_E": best.band_error_sum,
    }


def decide_next_strategy(
    current_strategy: Strategy,
    current_metrics: RoundMetrics,
    prior_history: list[HistoryEntry],
    strategy_by_version: dict[str, Strategy],
    next_version: str,
    reflect_fn: Callable[[AllocationDecision], tuple[ReflectionResult, object]],
    allocator_stats: GroupStats,
) -> tuple[Strategy, dict]:
    """Composition: engine.loop.allocate's pooled statistical model always
    decides it (no LLM, can't fail) -- searched around the (possibly
    reverted) base strategy's own composition. Every other knob: runs
    reflect_fn(allocation) (a one-arg closure around reflect.reflect(...)'s
    real call, given the allocator's decision as context); on any
    exception, no clue-style change is applied this round. A
    "composition.move" in the reflection's own changes is always
    discarded and logged -- composition is not reflection's to set.
    Applies the revert rule, then validates/clamps whichever clue-style
    change came back, and returns (next strategy, full log dict)."""
    base_strategy, revert_info = maybe_revert_base(
        current_strategy, current_metrics, prior_history, strategy_by_version
    )

    allocation = decide_allocation(base_strategy.composition.as_dict(), allocator_stats)

    try:
        reflection, _raw = reflect_fn(allocation)
        path = "llm"
        fallback_reason = ""
    except Exception as exc:  # noqa: BLE001 -- any failure means "no clue-style change this round"
        reflection = None
        path = "fallback"
        fallback_reason = f"{type(exc).__name__}: {exc}"

    rejected_composition_changes: list[dict] = []
    if reflection is not None:
        raw_changes = []
        for change in reflection.changes:
            if isinstance(change, dict) and change.get("knob") == "composition.move":
                rejected_composition_changes.append(change)
            else:
                raw_changes.append(change)
        lessons_add, lessons_remove = reflection.lessons_add, reflection.lessons_remove
        reflection_diagnosis = reflection.diagnosis
    else:
        raw_changes = []
        lessons_add, lessons_remove, reflection_diagnosis = [], [], ""

    next_strategy, changes_log = apply_changes(
        base_strategy, raw_changes, lessons_add, lessons_remove, next_version,
        forced_composition=allocation.composition,
    )
    for entry in changes_log:
        entry["path"] = path

    allocator_entry = {
        "knob": "composition.move",
        "path": "allocator",
        "requested_to": allocation.move,
        "applied": True,
        "applied_to": allocation.composition,
        "rationale": "model-based allocation from pooled per-group solve-rate history",
        "expected_effect": f"expected_solves={allocation.expected_solves}",
    }
    for rejected in rejected_composition_changes:
        changes_log.append({
            "knob": "composition.move",
            "path": "llm",
            "requested_to": rejected.get("to"),
            "applied": False,
            "reason": "composition_owned_by_allocator",
            "rationale": rejected.get("rationale", ""),
            "expected_effect": rejected.get("expected_effect", ""),
        })
    changes_log = [allocator_entry] + changes_log

    log = {
        "path": path,
        "fallback_reason": fallback_reason,
        "revert": revert_info,
        "reflection_diagnosis": reflection_diagnosis,
        "changes": changes_log,
        "lessons_add_requested": lessons_add,
        "lessons_remove_requested": lessons_remove,
        "base_strategy_version": base_strategy.version,
        "next_strategy_version": next_strategy.version,
        "allocation": allocation.to_dict(),
    }
    return next_strategy, log


def strategy_path(version: str, strategy_dir: Path = Path("strategy")) -> Path:
    return strategy_dir / f"strategy_{version}.json"


def save_strategy(strategy: Strategy, strategy_dir: Path = Path("strategy")) -> Path:
    strategy_dir.mkdir(parents=True, exist_ok=True)
    path = strategy_path(strategy.version, strategy_dir)
    path.write_text(json.dumps(strategy.model_dump(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
