"""`eval`: strategy v0 vs the latest trained strategy, on the 3 held-out
days, as a paired comparison. Built as part of the loop but never run
against the held-out dates before explicitly asked -- and never from
`train` itself, which never touches these dates.

With --seeds N, both strategies build each held-out day's puzzle with
creator seeds 1..N (the player's seed stays fixed: the player never
changes), so one lucky or unlucky creator draw can't decide the
comparison. Results are reported per seed and as the mean over seeds.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from engine.creator.creator import create_puzzle
from engine.creator.strategy import Strategy, load_strategy
from engine.loop.final import latest_strategy
from engine.loop.metrics import compute_round_metrics
from engine.news import corpus as corpus_mod
from engine.news.config import HELDOUT_DATES, ist_day_has_ended
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

EVAL_DIR = Path("outputs/eval")


# The player is fixed: every eval puzzle is played with the same seed, so
# only the creator's seed varies across --seeds.
PLAYER_SEED = 1


def eval_puzzle_id(version: str, creator_seed: int, news_date: date) -> str:
    """e.g. eval-v0-s1-2026-12-30 (matches ^[a-z0-9]+(-[a-z0-9]+)*$)."""
    return f"eval-{version}-s{creator_seed}-{news_date.isoformat()}"


def _play_one(strategy: Strategy, news_date: date, puzzle_id: str, seed: int, eval_dir: Path = EVAL_DIR):
    client = GuardianClient()
    with client:
        corpus = corpus_mod.build_day(news_date, client, refresh=False)

    puzzle, trace = create_puzzle(
        corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=seed,
        traces_dir=eval_dir / "creator_traces",
    )
    results = play_all(
        puzzle, corpus, llm=None, seed=PLAYER_SEED, traces_dir=eval_dir / "player_traces" / puzzle_id
    )
    puzzle.plays = [play_obj for play_obj, _ in results]
    closed_book_results = play_all(
        puzzle, corpus, llm=None, closed_book=True, seed=PLAYER_SEED,
        traces_dir=eval_dir / "player_traces_closed_book" / puzzle_id,
    )
    closed_book_plays = {play_obj.persona: play_obj for play_obj, _ in closed_book_results}

    errs = check(json.loads(puzzle.model_dump_json()))
    metrics = compute_round_metrics(
        puzzle, trace.placed_words, closed_book_plays,
        target_composition=trace.target_composition, realized_composition=trace.realized_composition,
    )
    return puzzle, metrics, errs


def _row_for(metrics, errs) -> dict:
    return {
        "E": metrics.band_error_sum,
        "in_band": metrics.personas_in_band,
        "give_ups": sum(1 for m in metrics.personas.values() if m.gave_up),
        "leakage_words": len(metrics.closed_book_leakage),
        "validator_errors": errs,
    }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _sign_count(diffs: list[float]) -> dict[str, int]:
    return {
        "latest_improved": sum(1 for d in diffs if d < 0),
        "latest_worse": sum(1 for d in diffs if d > 0),
        "tied": sum(1 for d in diffs if d == 0),
    }


def _summarize(rows: list[dict]) -> dict:
    diffs = [r["E_diff"] for r in rows]
    return {
        "mean_E_v0": _mean([r["v0"]["E"] for r in rows]),
        "mean_E_latest": _mean([r["latest"]["E"] for r in rows]),
        "mean_E_diff": _mean(diffs),
        "sign_count": _sign_count(diffs),
    }


def run_eval(
    allow_not_ended: bool = False,
    strategy_dir: Path = Path("strategy"),
    seeds: int = 1,
    eval_dir: Path = EVAL_DIR,
    play_one: Callable | None = None,
) -> dict:
    """Paired v0-vs-latest comparison on every held-out day, for creator
    seeds 1..`seeds`. Returns (and writes to eval_dir/eval_summary.json)
    per-seed summaries plus the mean over seeds; `mean_E_diff` and
    `sign_count` at the top level are over every (seed, day) pair."""
    if seeds < 1:
        raise ValueError(f"--seeds must be >= 1, got {seeds}")
    for d in HELDOUT_DATES:
        if not allow_not_ended and not ist_day_has_ended(d):
            raise ValueError(f"held-out date {d.isoformat()}'s IST day has not ended yet")

    play_one = play_one or _play_one
    strategy_v0 = load_strategy()
    latest = latest_strategy(strategy_dir)

    eval_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    per_seed: list[dict] = []
    for creator_seed in range(1, seeds + 1):
        seed_rows = []
        for news_date in HELDOUT_DATES:
            v0_id = eval_puzzle_id(strategy_v0.version, creator_seed, news_date)
            latest_id = eval_puzzle_id(latest.version, creator_seed, news_date)
            _puzzle_v0, metrics_v0, errs_v0 = play_one(strategy_v0, news_date, v0_id, creator_seed, eval_dir)
            _puzzle_latest, metrics_latest, errs_latest = play_one(latest, news_date, latest_id, creator_seed, eval_dir)
            seed_rows.append({
                "seed": creator_seed,
                "news_date": news_date.isoformat(),
                "v0_puzzle_id": v0_id,
                "latest_puzzle_id": latest_id,
                "v0": _row_for(metrics_v0, errs_v0),
                "latest": _row_for(metrics_latest, errs_latest),
                "E_diff": metrics_latest.band_error_sum - metrics_v0.band_error_sum,
            })
        per_seed.append({"seed": creator_seed, **_summarize(seed_rows), "rows": seed_rows})
        rows.extend(seed_rows)

    overall = _summarize(rows)
    summary = {
        "latest_strategy_version": latest.version,
        "seeds": seeds,
        "per_seed": per_seed,
        "mean_over_seeds": {
            "mean_E_v0": _mean([s["mean_E_v0"] for s in per_seed]),
            "mean_E_latest": _mean([s["mean_E_latest"] for s in per_seed]),
            "mean_E_diff": _mean([s["mean_E_diff"] for s in per_seed]),
        },
        "rows": rows,
        "mean_E_diff": overall["mean_E_diff"],
        "sign_count": overall["sign_count"],
    }
    (eval_dir / "eval_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
