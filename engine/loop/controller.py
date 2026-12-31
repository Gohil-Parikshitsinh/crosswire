"""Controller: decides each round's next Strategy from the reflection
step's proposal (or a deterministic fallback), validating and clamping
every change in code, applying the revert rule, and saving the new
strategy version. No LLM call lives here -- reflect.py made the one call,
this module only turns its output (or its absence) into a Strategy.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from pydantic import ValidationError

from engine.creator.strategy import GROUP_KEYS, Strategy
from engine.loop.metrics import BAND_HIGH, BAND_LOW, RoundMetrics
from engine.loop.reflect import HistoryEntry, ReflectionResult
from engine.player.personas import PERSONA_ORDER, topics_for

MAX_CHANGES = 2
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
    rejected outright (unknown knob, malformed value, no-op, or a
    composition move with nothing left to take from)."""
    if knob == "composition.move":
        if not isinstance(to, dict):
            return None, "malformed_to"
        frm, dst = to.get("from"), to.get("to")
        if frm not in GROUP_KEYS or dst not in GROUP_KEYS or frm == dst:
            return None, "invalid_groups"
        comp = dict(working["composition"])
        if comp.get(frm, 0) <= 0:
            return None, "source_group_empty"
        comp[frm] -= 1
        comp[dst] = comp.get(dst, 0) + 1
        trial = dict(working)
        trial["composition"] = comp
        return trial, "ok"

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
) -> tuple[Strategy, list[dict]]:
    """Validate and clamp each proposed change against a trial Strategy,
    applying only those that survive; merge lesson adds/removes, capped at
    MAX_LESSONS. Returns (next strategy, per-change application log)."""
    working = strategy.model_dump()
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
        section, field = (knob.split(".") if knob != "composition.move" else (None, None))
        applied_to = working["composition"] if knob == "composition.move" else working[section][field]
        applied_log.append({**entry, "applied": True, "applied_to": applied_to})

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


def fallback_changes(metrics: RoundMetrics) -> list[dict]:
    """Deterministic rule used when the reflection call fails or its quota
    is exhausted: all personas over band -> headline-1/stretch+1 (harder);
    all under band -> the reverse (easier); exactly one persona out of band
    -> adjust that persona's own body group by one; a mixed case picks the
    single worst-off (highest band_error) persona and does the same."""
    personas = metrics.personas
    if not personas:
        return []
    solved = {p: m.words_solved for p, m in personas.items()}

    if all(s > BAND_HIGH for s in solved.values()):
        return [{
            "knob": "composition.move", "to": {"from": "headline", "to": "stretch"},
            "rationale": "fallback rule: every persona solved more than 6",
            "expected_effect": "fewer easy headline words, one more hard stretch word",
        }]
    if all(s < BAND_LOW for s in solved.values()):
        return [{
            "knob": "composition.move", "to": {"from": "stretch", "to": "headline"},
            "rationale": "fallback rule: every persona solved fewer than 5",
            "expected_effect": "one more easy headline word, fewer hard stretch words",
        }]

    out_of_band = {p: m for p, m in personas.items() if not m.in_band}
    if not out_of_band:
        return []
    if len(out_of_band) == 1:
        persona, m = next(iter(out_of_band.items()))
    else:
        persona, m = max(out_of_band.items(), key=lambda kv: (kv[1].band_error, kv[0]))

    topic = topics_for(persona)[0]
    group = f"body_{topic}"
    if m.words_solved > BAND_HIGH:
        return [{
            "knob": "composition.move", "to": {"from": group, "to": "stretch"},
            "rationale": f"fallback rule: {persona} solved more than 6, alone out of band",
            "expected_effect": f"fewer easy {group} words for {persona}",
        }]
    return [{
        "knob": "composition.move", "to": {"from": "stretch", "to": group},
        "rationale": f"fallback rule: {persona} solved fewer than 5, alone out of band",
        "expected_effect": f"one more {group} word {persona} can solve",
    }]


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
    reflect_fn: Callable[[], tuple[ReflectionResult, object]],
) -> tuple[Strategy, dict]:
    """Runs reflect_fn() (a zero-arg closure around reflect.reflect(...)'s
    real call); on any exception, falls back to the deterministic rule.
    Applies the revert rule, then validates/clamps whichever changes came
    out of whichever path, and returns (next strategy, full log dict)."""
    try:
        reflection, _raw = reflect_fn()
        path = "llm"
        fallback_reason = ""
    except Exception as exc:  # noqa: BLE001 -- any failure means "use the fallback"
        reflection = None
        path = "fallback"
        fallback_reason = f"{type(exc).__name__}: {exc}"

    base_strategy, revert_info = maybe_revert_base(
        current_strategy, current_metrics, prior_history, strategy_by_version
    )

    if reflection is not None:
        raw_changes = reflection.changes
        lessons_add, lessons_remove = reflection.lessons_add, reflection.lessons_remove
        reflection_diagnosis = reflection.diagnosis
    else:
        raw_changes = fallback_changes(current_metrics)
        lessons_add, lessons_remove, reflection_diagnosis = [], [], ""

    next_strategy, changes_log = apply_changes(
        base_strategy, raw_changes, lessons_add, lessons_remove, next_version
    )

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
    }
    return next_strategy, log


def strategy_path(version: str, strategy_dir: Path = Path("strategy")) -> Path:
    return strategy_dir / f"strategy_{version}.json"


def save_strategy(strategy: Strategy, strategy_dir: Path = Path("strategy")) -> Path:
    strategy_dir.mkdir(parents=True, exist_ok=True)
    path = strategy_path(strategy.version, strategy_dir)
    path.write_text(json.dumps(strategy.model_dump(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
