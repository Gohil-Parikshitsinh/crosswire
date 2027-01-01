"""The improvement log: outputs/improvement_log.jsonl (one full entry per
round, machine-readable) and outputs/improvement_log.md (a human-readable
summary table + per-round notes), both rebuilt/appended by train.py after
every round.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from engine.loop.diagnose import RoundDiagnosis
from engine.loop.metrics import RoundMetrics
from engine.models import Puzzle

JSONL_PATH = Path("outputs/improvement_log.jsonl")
MD_PATH = Path("outputs/improvement_log.md")


def _strategy_diff(before: dict, after: dict) -> dict:
    diff: dict[str, dict] = {}
    for key in sorted(set(before) | set(after)):
        if key == "version":
            continue
        b, a = before.get(key), after.get(key)
        if b != a:
            diff[key] = {"before": b, "after": a}
    return diff


def build_round_entry(
    round_num: int,
    news_date: str,
    corpus_sha256: str,
    strategy_before: Any,
    strategy_after: Any,
    puzzle: Puzzle,
    metrics: RoundMetrics,
    diagnosis: RoundDiagnosis,
    controller_log: dict,
    judge_summary: dict,
    validator_errors: list[str],
    llm_calls: dict[str, int],
    closed_book_metrics: dict | None = None,
) -> dict:
    personas_entry: dict[str, dict] = {}
    for persona, pm in metrics.personas.items():
        missed_words = [
            {"word_id": w.word_id, "group": w.group, "topic": w.topic}
            for w in diagnosis.words
            if persona in w.missed_by
        ]
        personas_entry[persona] = {
            "words_solved": pm.words_solved,
            "gave_up": pm.gave_up,
            "attempts": pm.attempts,
            "band_error": pm.band_error,
            "in_band": pm.in_band,
            "missed_words": missed_words,
        }

    return {
        "round": round_num,
        "news_date": news_date,
        "corpus_sha256": corpus_sha256,
        "puzzle_id": puzzle.puzzle_id,
        "strategy_before": strategy_before.version,
        "strategy_after": strategy_after.version,
        "strategy_diff": _strategy_diff(strategy_before.model_dump(), strategy_after.model_dump()),
        "personas": personas_entry,
        "metrics": metrics.to_dict(),
        "closed_book": closed_book_metrics or {},
        "diagnosis": diagnosis.to_dict(),
        "path": controller_log.get("path"),
        "fallback_reason": controller_log.get("fallback_reason"),
        "revert": controller_log.get("revert"),
        "allocation": controller_log.get("allocation"),
        "reflection_diagnosis": controller_log.get("reflection_diagnosis"),
        "changes": controller_log.get("changes"),
        "lessons_add_requested": controller_log.get("lessons_add_requested"),
        "lessons_remove_requested": controller_log.get("lessons_remove_requested"),
        "judge_summary": judge_summary,
        "validator_errors": validator_errors,
        "llm_calls": llm_calls,
        "next_round_outcome": None,
    }


# Paths default to the module-level JSONL_PATH / MD_PATH looked up at CALL
# time (not bound at import), so `replay` and tests can redirect the log by
# setting log.JSONL_PATH / log.MD_PATH.


def read_entries(path: Path | None = None) -> list[dict]:
    path = path or JSONL_PATH
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def append_entry(entry: dict, path: Path | None = None) -> None:
    path = path or JSONL_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False) + "\n")


def set_next_round_outcome(round_num: int, outcome: dict, path: Path | None = None) -> None:
    """Rewrites the log, filling round_num's next_round_outcome -- known
    only once the following round has itself been played."""
    path = path or JSONL_PATH
    entries = read_entries(path)
    for e in entries:
        if e.get("round") == round_num:
            e["next_round_outcome"] = outcome
    path.write_text(
        "\n".join(json.dumps(e, sort_keys=True, ensure_ascii=False) for e in entries) + ("\n" if entries else ""),
        encoding="utf-8",
    )


def _applied_changes_summary(entry: dict) -> str:
    changes = entry.get("changes") or []
    applied = [c for c in changes if c.get("applied")]
    if not applied:
        return "(no change applied)"
    return "; ".join(f"{c['knob']}({c.get('path', '?')})->{c.get('applied_to')}" for c in applied)


def render_markdown(entries: list[dict]) -> str:
    lines = [
        "# Improvement log",
        "",
        "One row per training round. E is the band-error sum (lower is better, 0 is the target); "
        "in band counts personas that solved 5 or 6 of 8 words.",
        "",
        "| round | date | sports | ent | ca | E | in band | composition (target -> realized) | path | what changed |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for e in entries:
        if e.get("status") == "creator_failed":
            lines.append(
                f"| {e.get('round')} | {e.get('news_date')} | - | - | - | None | - | - | "
                f"creator_failed | (skipped: no valid puzzle with any creator seed; strategy unchanged) |"
            )
            continue
        personas = e.get("personas", {})
        sports = personas.get("sports_fan", {}).get("words_solved", "-")
        ent = personas.get("entertainment_fan", {}).get("words_solved", "-")
        ca = personas.get("current_affairs_fan", {}).get("words_solved", "-")
        metrics = e.get("metrics", {})
        band_error_sum = metrics.get("band_error_sum", "-")
        in_band = metrics.get("personas_in_band", "-")
        target = metrics.get("target_composition") or {}
        realized = metrics.get("realized_composition") or {}
        composition = f"{target}" if target == realized else f"{target} -> {realized}"
        path = e.get("path", "")
        lines.append(
            f"| {e.get('round')} | {e.get('news_date')} | {sports} | {ent} | {ca} | "
            f"{band_error_sum} | {in_band}/3 | {composition} | {path} | {_applied_changes_summary(e)} |"
        )

    lines.append("")
    lines.append("## Per-round notes")
    for e in entries:
        lines.append("")
        lines.append(f"### Round {e.get('round')} ({e.get('news_date')})")
        lines.append(f"- strategy: {e.get('strategy_before')} -> {e.get('strategy_after')}")
        if e.get("status") == "creator_failed":
            lines.append("- creator_failed: E = None, reflection skipped, strategy unchanged")
            for attempt in e.get("creator_attempts") or []:
                lines.append(f"  - creator seed {attempt['seed']}: {attempt['error']}")
            continue
        for group in e.get("floor_relaxed") or []:
            lines.append(f"- floor_relaxed: {group} (no candidate in that group, so its floor dropped to 0 for this puzzle)")
        if e.get("creator_failed_attempts"):
            lines.append(
                f"- creator succeeded with seed {e.get('creator_seed')} after: "
                + "; ".join(f"seed {a['seed']}: {a['error']}" for a in e["creator_failed_attempts"])
            )
        revert = e.get("revert")
        if revert:
            lines.append(
                f"- reverted base to {revert['to_version']} "
                f"(this round's E={revert['current_E']} >= best prior E={revert['best_prior_E']} + 2)"
            )
        allocation = e.get("allocation")
        if allocation:
            lines.append(
                f"- allocator: composition {allocation['composition']}, "
                f"expected_solves {allocation['expected_solves']}"
                + (
                    f" (projected into bounds from {allocation['projected_from']})"
                    if allocation.get("projected_from")
                    else ""
                )
                + (
                    f" (moved {allocation['move']['from']} -> {allocation['move']['to']}, "
                    f"expected E {allocation['expected_band_error_sum']:.2f}, "
                    f"was {allocation['current_expected_band_error_sum']:.2f})"
                    if allocation.get("move")
                    else " (no further move)"
                )
            )
        if e.get("reflection_diagnosis"):
            lines.append(f"- reflection diagnosis: {e['reflection_diagnosis']}")
        if e.get("fallback_reason"):
            lines.append(f"- fallback reason: {e['fallback_reason']}")
        for c in e.get("changes") or []:
            status = "applied" if c.get("applied") else f"rejected ({c.get('reason')})"
            lines.append(
                f"  - knob `{c.get('knob')}` ({c.get('path', '?')}) -> `{c.get('requested_to')}`: "
                f"{status} -- {c.get('rationale', '')}"
            )
        if e.get("lessons_add_requested"):
            lines.append(f"- lessons added: {e['lessons_add_requested']}")
        if e.get("lessons_remove_requested"):
            lines.append(f"- lessons removed: {e['lessons_remove_requested']}")
        if e.get("validator_errors"):
            lines.append(f"- validator errors: {e['validator_errors']}")
        if e.get("next_round_outcome"):
            lines.append(f"- next round outcome: {e['next_round_outcome']}")
    return "\n".join(lines) + "\n"


def write_markdown(path: Path | None = None, jsonl_path: Path | None = None) -> Path:
    path = path or MD_PATH
    jsonl_path = jsonl_path or JSONL_PATH
    entries = read_entries(jsonl_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_markdown(entries), encoding="utf-8")
    return path
