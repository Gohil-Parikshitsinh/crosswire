"""Reflection: ONE "reflection" LLM call per round, narrowed to what an
LLM actually does well: word-level diagnosis of this round's misses (bad
clue? obscure answer? the player never reached it before giving up?), at
most ONE clue-style knob change, and lesson updates. It no longer touches
composition -- clue-style knobs (directness, wordplay, fill-in-blank) move
every persona's solve rate together and can't correct a single persona's
deficit, which is exactly what composition.move changes kept failing to
do across run 1 (entertainment_fan stayed below band in 4 of 5 rounds
while every applied change was a clue-style knob). engine/loop/allocate.py
now owns composition with a pooled per-group solve-rate model; reflection
is shown that decision and the expected solves it implies, as context,
and must not propose a composition change itself -- the controller
discards and logs any it does.

Sees only play logs and the creator's own puzzle/trace, never player
prompts, player code or ordering rules -- diagnose.py already enforces
that boundary; this module only renders what diagnose.py/metrics.py/
allocate.py produced into text.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable

from engine.creator.strategy import GROUP_KEYS, Strategy
from engine.loop.allocate import AllocationDecision
from engine.loop.diagnose import RoundDiagnosis
from engine.loop.metrics import RoundMetrics
from engine.loop.prompts import get_prompt_version, get_sections
from engine.player.llm_utils import resolve_llm

REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "diagnosis": {"type": "string"},
        "changes": {
            "type": "array",
            "maxItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "knob": {"type": "string"},
                    "to": {},
                    "rationale": {"type": "string"},
                    "expected_effect": {"type": "string"},
                },
                "required": ["knob", "to", "rationale", "expected_effect"],
            },
        },
        "lessons_add": {"type": "array", "maxItems": 2, "items": {"type": "string"}},
        "lessons_remove": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["diagnosis", "changes", "lessons_add", "lessons_remove"],
}


@dataclass(frozen=True)
class ReflectionResult:
    diagnosis: str
    changes: list[dict]
    lessons_add: list[str]
    lessons_remove: list[str]

    def to_dict(self) -> dict:
        return {
            "diagnosis": self.diagnosis,
            "changes": self.changes,
            "lessons_add": self.lessons_add,
            "lessons_remove": self.lessons_remove,
        }


@dataclass(frozen=True)
class HistoryEntry:
    """One past round's strategy -> metrics summary, for the OPRO-style
    trajectory shown to the reflection call."""

    round: int
    news_date: str
    strategy_version: str
    band_error_sum: int
    personas_in_band: int
    signed_bias: float
    changes_summary: str = ""

    def to_dict(self) -> dict:
        return {
            "round": self.round,
            "news_date": self.news_date,
            "strategy_version": self.strategy_version,
            "band_error_sum": self.band_error_sum,
            "personas_in_band": self.personas_in_band,
            "signed_bias": self.signed_bias,
            "changes_summary": self.changes_summary,
        }


def _render_strategy_block(strategy: Strategy) -> str:
    comp = strategy.composition.as_dict()
    lines = [
        f"version: {strategy.version}",
        f"composition (groups must sum to 8): {comp} -- NOT yours to change; "
        "a separate code-based allocator owns composition, see below.",
        f"clues.directness (1-5): {strategy.clues.directness}",
        f"clues.fill_in_blank_max (0-8): {strategy.clues.fill_in_blank_max}",
        f"clues.wordplay_max (0-8): {strategy.clues.wordplay_max}",
        f"clues.context_hint (bool): {strategy.clues.context_hint}",
        f"answers.min_len (3-9): {strategy.answers.min_len}",
        f"answers.max_len (3-9): {strategy.answers.max_len}",
        f"answers.max_len8plus (0-8): {strategy.answers.max_len8plus}",
        f"answers.prefer_short_name_form (bool): {strategy.answers.prefer_short_name_form}",
        f"candidates.count (8-60): {strategy.candidates.count}",
        f"candidates.min_per_topic (0-30): {strategy.candidates.min_per_topic}",
        f"grid.restarts (1-20000): {strategy.grid.restarts}",
        f"grid.time_budget_s (>0, <=120): {strategy.grid.time_budget_s}",
        f"grid.beam (1-20): {strategy.grid.beam}",
    ]
    return "\n".join(lines)


def _render_lessons_block(strategy: Strategy) -> str:
    if not strategy.lessons:
        return "(none yet)"
    return "\n".join(f"- {lesson}" for lesson in strategy.lessons)


def _render_trajectory_block(history: list[HistoryEntry]) -> str:
    if not history:
        return "(this is round 1 -- no past rounds yet)"
    ordered = sorted(history, key=lambda h: h.band_error_sum)
    lines = []
    for h in ordered:
        lines.append(
            f"- round {h.round} ({h.news_date}, strategy {h.strategy_version}): "
            f"E={h.band_error_sum}, personas_in_band={h.personas_in_band}/3, "
            f"signed_bias={h.signed_bias:+.2f}"
            + (f" -- {h.changes_summary}" if h.changes_summary else "")
        )
    return "\n".join(lines)


def _render_diagnosis_block(metrics: RoundMetrics, diagnosis: RoundDiagnosis) -> str:
    lines = [f"band_error_sum E={metrics.band_error_sum}, personas_in_band={metrics.personas_in_band}/3"]
    if metrics.target_composition:
        lines.append(f"composition requested by the strategy (target): {metrics.target_composition}")
        lines.append(f"composition the news actually supported (realized): {metrics.realized_composition}")
        if metrics.realized_composition != metrics.target_composition:
            lines.append(
                "(the two differ -- today's news could not fill every group the strategy "
                "asked for, so the creator's fallback relaxed the composition; a knob "
                "change that keeps asking for an unavailable group each round will keep "
                "being relaxed rather than actually changing anything)"
            )
    for persona, pm in metrics.personas.items():
        pd = diagnosis.personas.get(persona)
        lines.append(
            f"\n{persona}: words_solved={pm.words_solved} (band_error={pm.band_error}, "
            f"gave_up={pm.gave_up}, attempts={pm.attempts})"
        )
        lines.append(f"  solve_rate_by_group: {pm.solve_rate_by_group}")
        if pd is not None and pd.gave_up:
            lines.append(f"  gave up on streak of groups: {pd.give_up_streak_groups} (words: {pd.give_up_streak_words})")
        if pd is not None:
            lines.append(f"  missed_groups: {pd.missed_groups}")

    lines.append("\nper-word outcomes:")
    for w in diagnosis.words:
        lines.append(
            f"  {w.word_id} [{w.group}/{w.topic}] solved_by={w.solved_by} "
            f"missed_by={w.missed_by} never_reached_by={w.never_reached_by}"
            + (f" closed_book_solved_by={w.closed_book_solved_by}" if w.closed_book_solved_by else "")
        )
    if metrics.closed_book_leakage:
        lines.append(f"\nclosed_book_leakage: {metrics.closed_book_leakage}")
    return "\n".join(lines)


def _render_allocation_block(allocation: AllocationDecision) -> str:
    lines = [
        f"next puzzle's composition (already decided, for your information only): {allocation.composition}",
        f"expected solves per persona under that composition: "
        + ", ".join(f"{p}={s:.2f}" for p, s in allocation.expected_solves.items()),
    ]
    if allocation.projected_from:
        lines.append(
            f"the previous composition {allocation.projected_from} was outside the allocator's "
            "bounds (each body group >= 1, headline 3-5, stretch 0-1) and was first moved back inside them"
        )
    if allocation.changed and allocation.move:
        lines.append(
            f"the allocator moved one word from {allocation.move['from']} to {allocation.move['to']} "
            f"this round (expected band-error sum {allocation.expected_band_error_sum:.2f}, "
            f"was {allocation.current_expected_band_error_sum:.2f})"
        )
    else:
        lines.append("the allocator kept the current composition (no single move was expected to help)")
    return "\n".join(lines)


def _parse_reflection(data: object) -> ReflectionResult:
    if not isinstance(data, dict):
        return ReflectionResult(diagnosis="", changes=[], lessons_add=[], lessons_remove=[])
    changes_raw = data.get("changes")
    changes = [c for c in changes_raw if isinstance(c, dict)] if isinstance(changes_raw, list) else []
    lessons_add_raw = data.get("lessons_add")
    lessons_add = [str(x) for x in lessons_add_raw if isinstance(x, str)] if isinstance(lessons_add_raw, list) else []
    lessons_remove_raw = data.get("lessons_remove")
    lessons_remove = (
        [str(x) for x in lessons_remove_raw if isinstance(x, str)] if isinstance(lessons_remove_raw, list) else []
    )
    return ReflectionResult(
        diagnosis=str(data.get("diagnosis", "")),
        changes=changes[:1],
        lessons_add=lessons_add[:2],
        lessons_remove=lessons_remove,
    )


def reflect(
    strategy: Strategy,
    history: list[HistoryEntry],
    metrics: RoundMetrics,
    diagnosis: RoundDiagnosis,
    allocation: AllocationDecision,
    news_date: str,
    round_num: int,
    llm: Callable | None = None,
    seed: int = 0,
) -> tuple[ReflectionResult, object]:
    """ONE reflection call. `allocation` is the allocator's already-decided
    composition for the next puzzle (shown as context only -- reflection
    must not propose a composition change; the controller discards one if
    it does). Raises whatever the llm callable raises (e.g.
    QuotaExhausted) -- the caller (controller/train) is responsible for
    falling back when this call is unavailable."""
    llm = resolve_llm(llm)
    sections = get_sections()
    prompt_version = get_prompt_version()

    system = sections["reflect.system"]
    user = sections["reflect.user"].format(
        strategy_block=_render_strategy_block(strategy),
        lessons_block=_render_lessons_block(strategy),
        trajectory_block=_render_trajectory_block(history),
        news_date=news_date,
        round_num=round_num,
        diagnosis_block=_render_diagnosis_block(metrics, diagnosis),
        allocation_block=_render_allocation_block(allocation),
    )
    result = llm(
        role="reflection", system=system, user=user, schema=REFLECT_SCHEMA,
        seed=seed, prompt_version=prompt_version,
    )
    return _parse_reflection(getattr(result, "data", None)), result
