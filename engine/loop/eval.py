"""`eval`: strategy v0 vs the latest trained strategy, on the 3 held-out
days, as a paired comparison. Built as part of the loop but never run
against the held-out dates before explicitly asked -- and never from
`train` itself, which never touches these dates.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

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


def _play_one(strategy: Strategy, news_date: date, puzzle_id: str, seed: int):
    client = GuardianClient()
    with client:
        corpus = corpus_mod.build_day(news_date, client, refresh=False)

    puzzle, trace = create_puzzle(
        corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=seed,
        traces_dir=EVAL_DIR / "creator_traces",
    )
    results = play_all(puzzle, corpus, llm=None, seed=seed, traces_dir=EVAL_DIR / "player_traces" / puzzle_id)
    puzzle.plays = [play_obj for play_obj, _ in results]
    closed_book_results = play_all(
        puzzle, corpus, llm=None, closed_book=True, seed=seed,
        traces_dir=EVAL_DIR / "player_traces_closed_book" / puzzle_id,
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


def run_eval(allow_not_ended: bool = False, strategy_dir: Path = Path("strategy"), seed: int = 1) -> dict:
    for d in HELDOUT_DATES:
        if not allow_not_ended and not ist_day_has_ended(d):
            raise ValueError(f"held-out date {d.isoformat()}'s IST day has not ended yet")

    strategy_v0 = load_strategy()
    latest = latest_strategy(strategy_dir)

    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for n, news_date in enumerate(HELDOUT_DATES, start=1):
        _puzzle_v0, metrics_v0, errs_v0 = _play_one(strategy_v0, news_date, f"eval-v0-{n}", seed)
        _puzzle_latest, metrics_latest, errs_latest = _play_one(latest, news_date, f"eval-{latest.version}-{n}", seed)
        e_diff = metrics_latest.band_error_sum - metrics_v0.band_error_sum
        rows.append({
            "news_date": news_date.isoformat(),
            "v0": _row_for(metrics_v0, errs_v0),
            "latest": _row_for(metrics_latest, errs_latest),
            "E_diff": e_diff,
        })

    diffs = [r["E_diff"] for r in rows]
    summary = {
        "latest_strategy_version": latest.version,
        "rows": rows,
        "mean_E_diff": sum(diffs) / len(diffs) if diffs else 0.0,
        "sign_count": {
            "latest_improved": sum(1 for d in diffs if d < 0),
            "latest_worse": sum(1 for d in diffs if d > 0),
            "tied": sum(1 for d in diffs if d == 0),
        },
    }
    (EVAL_DIR / "eval_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary
