"""`eval`: strategy v0 vs the latest trained strategy, on the 3 held-out
days, as a paired comparison. Built as part of the loop but never run
against the held-out dates before explicitly asked -- and never from
`train` itself, which never touches these dates.

With --seeds N, both strategies build each held-out day's puzzle with
creator seeds 1..N (the player's seed stays fixed: the player never
changes), so one lucky or unlucky creator draw can't decide the
comparison. Results are reported per seed and as the mean over seeds.

With --dates, only those held-out days are run (each must have ended in
IST), and their rows are MERGED into outputs/eval/eval_summary.json with
the rows of earlier runs (a re-run (seed, day) replaces its old row), so
31 Dec + 1 Jan can run one day and 2 Jan the next, ending in one combined
table (outputs/eval/eval_table.md). Every merged row must compare v0 with
the same latest strategy version.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from engine.creator.creator import create_puzzle
from engine.creator.errors import CreatorError
from engine.creator.strategy import Strategy, load_strategy
from engine.loop.creator_retry import CreatorRetriesExhausted, create_with_seed_retries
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


def eval_creator_seeds(seed: int) -> tuple[int, ...]:
    """The creator seeds tried for eval seed `seed`, in order: the seed
    itself, then two retry seeds that never coincide with another eval
    seed's (so --seeds 2 can never turn seed 1 and seed 2 into the same
    puzzle). Both strategies use the same sequence, keeping pairs fair."""
    return (seed, 100 + seed, 200 + seed)


class EvalCreatorFailed(Exception):
    """create_puzzle failed with every creator seed for one (strategy, day)."""

    def __init__(self, version: str, attempts: list[dict]):
        self.version = version
        self.attempts = attempts
        super().__init__(f"{version}: creator failed with seeds {[a['seed'] for a in attempts]}")


def _play_one(strategy: Strategy, news_date: date, puzzle_id: str, seed: int, eval_dir: Path = EVAL_DIR):
    """Build (with the same creator-seed retries as train/final) and play one
    eval puzzle. Returns (puzzle, metrics, validator_errors, creator_seed)."""
    client = GuardianClient()
    with client:
        corpus = corpus_mod.build_day(news_date, client, refresh=False)

    def _create(creator_seed: int):
        return create_puzzle(
            corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=creator_seed,
            traces_dir=eval_dir / "creator_traces",
        )

    def _on_retry(creator_seed: int, exc: CreatorError) -> None:
        print(f"{puzzle_id}: creator seed {creator_seed} failed ({exc}) -- retrying with the next seed")

    try:
        outcome = create_with_seed_retries(_create, eval_creator_seeds(seed), on_retry=_on_retry)
    except CreatorRetriesExhausted as exc:
        raise EvalCreatorFailed(strategy.version, exc.attempts) from exc
    puzzle, trace = outcome.puzzle, outcome.trace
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
    return puzzle, metrics, errs, outcome.creator_seed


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
    # A creator_failed pair has no E for one side: it is listed in the
    # table but left out of every mean and sign count.
    rows = [r for r in rows if r.get("E_diff") is not None]
    diffs = [r["E_diff"] for r in rows]
    return {
        "mean_E_v0": _mean([r["v0"]["E"] for r in rows]),
        "mean_E_latest": _mean([r["latest"]["E"] for r in rows]),
        "mean_E_diff": _mean(diffs),
        "sign_count": _sign_count(diffs),
    }


def _validate_dates(dates: list[date]) -> list[date]:
    if not dates:
        raise ValueError("eval needs at least one held-out date")
    if len(set(dates)) != len(dates):
        raise ValueError(f"eval got a date more than once: {[d.isoformat() for d in dates]}")
    not_heldout = [d.isoformat() for d in dates if d not in HELDOUT_DATES]
    if not_heldout:
        heldout = ", ".join(d.isoformat() for d in HELDOUT_DATES)
        raise ValueError(f"eval runs only on held-out dates ({heldout}); not held-out: {not_heldout}")
    return sorted(dates)


def _load_existing_rows(summary_path: Path, latest_version: str) -> list[dict]:
    if not summary_path.exists():
        return []
    existing = json.loads(summary_path.read_text(encoding="utf-8"))
    if existing.get("latest_strategy_version") != latest_version:
        raise ValueError(
            f"{summary_path} compares v0 with {existing.get('latest_strategy_version')}, but the latest "
            f"strategy is now {latest_version}; one combined eval table must use one strategy -- "
            f"remove {summary_path} to start a fresh eval"
        )
    return list(existing.get("rows", []))


def render_table(summary: dict) -> str:
    """The combined eval table (markdown): one row per (day, seed), then the
    per-seed means and the overall result."""
    version = summary["latest_strategy_version"]
    lines = [
        f"# Held-out eval: v0 vs {version}",
        "",
        "E = band-error sum over the three personas (lower is better, 0 = every persona in band). "
        "Diff = latest - v0 (negative means the trained strategy did better).",
        "",
        f"| day | creator seed | v0 E | {version} E | diff | v0 in band | {version} in band | v0 give-ups | {version} give-ups |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in summary["rows"]:
        if r.get("E_diff") is None:
            lines.append(
                f"| {r['news_date']} | {r['seed']} | creator_failed ({', '.join(r.get('creator_failed', []))}) "
                f"| | | | | | |"
            )
            continue
        lines.append(
            f"| {r['news_date']} | {r['seed']} | {r['v0']['E']} | {r['latest']['E']} | {r['E_diff']:+d} | "
            f"{r['v0']['in_band']}/3 | {r['latest']['in_band']}/3 | {r['v0']['give_ups']} | {r['latest']['give_ups']} |"
        )
    lines += ["", "| creator seed | days | mean v0 E | mean latest E | mean diff | latest better / worse / tied |",
              "| --- | --- | --- | --- | --- | --- |"]
    for s in summary["per_seed"]:
        sc = s["sign_count"]
        lines.append(
            f"| {s['seed']} | {', '.join(s['dates'])} | {s['mean_E_v0']:.2f} | {s['mean_E_latest']:.2f} | "
            f"{s['mean_E_diff']:+.2f} | {sc['latest_improved']} / {sc['latest_worse']} / {sc['tied']} |"
        )
    m = summary["mean_over_seeds"]
    sc = summary["sign_count"]
    lines += [
        "",
        f"Mean over seeds: v0 E {m['mean_E_v0']:.2f}, {version} E {m['mean_E_latest']:.2f}, "
        f"diff {m['mean_E_diff']:+.2f}. Over all {len(summary['rows'])} (day, seed) pairs: mean diff "
        f"{summary['mean_E_diff']:+.2f}; {version} better {sc['latest_improved']}, worse {sc['latest_worse']}, "
        f"tied {sc['tied']}.",
        "",
        f"Coverage: {'complete' if summary['complete'] else 'INCOMPLETE'} -- held-out days covered: "
        f"{', '.join(summary['dates_covered']) or 'none'}; missing (day, seed) pairs: "
        f"{', '.join(summary['missing']) or 'none'}.",
    ]
    return "\n".join(lines) + "\n"


def _write_summary(rows: list[dict], latest_version: str, summary_path: Path, eval_dir: Path) -> dict:
    rows = sorted(rows, key=lambda r: (r["news_date"], r["seed"]))
    seed_list = sorted({r["seed"] for r in rows})
    per_seed = []
    for creator_seed in seed_list:
        seed_rows = [r for r in rows if r["seed"] == creator_seed]
        per_seed.append({
            "seed": creator_seed,
            "dates": [r["news_date"] for r in seed_rows],
            **_summarize(seed_rows),
            "rows": seed_rows,
        })

    covered = {(r["seed"], r["news_date"]) for r in rows}
    missing = [
        f"{d.isoformat()}/s{s}" for s in seed_list for d in HELDOUT_DATES if (s, d.isoformat()) not in covered
    ]
    overall = _summarize(rows)
    summary = {
        "latest_strategy_version": latest_version,
        "seeds": seed_list,
        "dates_covered": sorted({r["news_date"] for r in rows}),
        "complete": not missing,
        "missing": missing,
        "creator_failed_pairs": [f"{r['news_date']}/s{r['seed']}" for r in rows if r.get("E_diff") is None],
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
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (eval_dir / "eval_table.md").write_text(render_table(summary), encoding="utf-8")
    return summary


def run_eval(
    allow_not_ended: bool = False,
    strategy_dir: Path = Path("strategy"),
    seeds: int = 1,
    eval_dir: Path = EVAL_DIR,
    play_one: Callable | None = None,
    dates: list[date] | None = None,
) -> dict:
    """Paired v0-vs-latest comparison on the requested held-out days (all of
    them by default), for creator seeds 1..`seeds`, merged with the rows of
    earlier eval runs into one combined summary. Returns (and writes to
    eval_dir/eval_summary.json and eval_table.md) per-seed summaries plus
    the mean over seeds; `mean_E_diff` and `sign_count` at the top level
    are over every (seed, day) pair in the combined table."""
    if seeds < 1:
        raise ValueError(f"--seeds must be >= 1, got {seeds}")
    run_dates = _validate_dates(list(dates) if dates is not None else list(HELDOUT_DATES))
    for d in run_dates:
        if not allow_not_ended and not ist_day_has_ended(d):
            raise ValueError(f"held-out date {d.isoformat()}'s IST day has not ended yet")

    play_one = play_one or _play_one
    strategy_v0 = load_strategy()
    latest = latest_strategy(strategy_dir)

    eval_dir.mkdir(parents=True, exist_ok=True)
    summary_path = eval_dir / "eval_summary.json"
    existing_rows = _load_existing_rows(summary_path, latest.version)

    rows = list(existing_rows)
    summary: dict = {}
    for creator_seed in range(1, seeds + 1):
        for news_date in run_dates:
            v0_id = eval_puzzle_id(strategy_v0.version, creator_seed, news_date)
            latest_id = eval_puzzle_id(latest.version, creator_seed, news_date)
            row: dict = {
                "seed": creator_seed,
                "news_date": news_date.isoformat(),
                "v0_puzzle_id": v0_id,
                "latest_puzzle_id": latest_id,
            }
            sides: dict[str, tuple] = {}
            failed: list[str] = []
            for side, strategy, puzzle_id in (("v0", strategy_v0, v0_id), ("latest", latest, latest_id)):
                try:
                    result = play_one(strategy, news_date, puzzle_id, creator_seed, eval_dir)
                except EvalCreatorFailed as exc:
                    failed.append(strategy.version)
                    row[f"{side}_creator_attempts"] = exc.attempts
                    continue
                _puzzle, metrics, errs = result[:3]
                sides[side] = (metrics, errs)
                if len(result) > 3:
                    row[f"{side}_creator_seed"] = result[3]
            if failed:
                row.update({"v0": None, "latest": None, "E_diff": None, "creator_failed": failed})
                for side, (metrics, errs) in sides.items():
                    row[side] = _row_for(metrics, errs)
            else:
                row["v0"] = _row_for(*sides["v0"])
                row["latest"] = _row_for(*sides["latest"])
                row["E_diff"] = sides["latest"][0].band_error_sum - sides["v0"][0].band_error_sum
            rows = [r for r in rows if (r["seed"], r["news_date"]) != (creator_seed, news_date.isoformat())]
            rows.append(row)
            # Saved after every pair, so a quota stop mid-eval keeps what's done.
            summary = _write_summary(rows, latest.version, summary_path, eval_dir)
    return summary
