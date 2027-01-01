"""The training loop orchestrator behind `python run.py train`: 5 rounds,
each on a different day's news, the creator reflecting on its own play
logs and updating its strategy after every round with no manual edits in
between. Resumable (skips rounds whose outputs already exist on disk) and
commits + pushes outputs/strategy/cache after every round.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import httpx

from engine.creator.creator import create_puzzle
from engine.creator.errors import CreatorError
from engine.creator.strategy import Strategy, load_strategy
from engine.llm.client import QuotaExhausted
from engine.llm.errors import RateLimited, ServiceUnavailable
from engine.loop import allocate
from engine.loop.creator_retry import CREATOR_SEEDS, CreatorRetriesExhausted, create_with_seed_retries
from engine.loop import log as log_mod
from engine.loop.controller import decide_next_strategy, save_strategy
from engine.loop.diagnose import diagnose_round
from engine.loop.metrics import compute_round_metrics
from engine.loop.reflect import HistoryEntry
from engine.loop import reflect as reflect_mod
from engine.news import corpus as corpus_mod
from engine.news.config import is_heldout
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

TOTAL_ROUNDS = 5
ROUNDS_DIR = Path("outputs/rounds")
STRATEGY_DIR = Path("strategy")
COMMIT_PATHS = ["outputs", "strategy", "cache/llm"]

COMMIT_FOOTER = (
    "\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n"
    "Claude-Session: https://claude.ai/code/session_014Y4WV76ZLBjK85UYo8FGYq\n"
)


class TrainingError(Exception):
    pass


class RoundCreatorFailed(Exception):
    """Every creator seed failed for this round's day: the round is recorded
    as creator_failed and training moves on to the next day."""

    def __init__(self, round_num: int, news_date: date, corpus_sha256: str, attempts: list[dict]):
        self.round_num = round_num
        self.news_date = news_date
        self.corpus_sha256 = corpus_sha256
        self.attempts = attempts
        super().__init__(f"round {round_num} ({news_date.isoformat()}): creator failed with every seed")


CREATOR_FAILED_FILE = "creator_failed.json"


def load_all_strategies(strategy_dir: Path | None = None) -> dict[str, Strategy]:
    # STRATEGY_DIR is looked up at call time (not bound at import), so
    # replay's and tests' redirection of train.STRATEGY_DIR takes effect.
    strategy_dir = strategy_dir or STRATEGY_DIR
    out: dict[str, Strategy] = {}
    for path in sorted(strategy_dir.glob("strategy_v*.json")):
        strat = Strategy.model_validate(json.loads(path.read_text(encoding="utf-8")))
        out[strat.version] = strat
    return out


def _load_prior_rounds_words(round_num: int) -> list[list[dict]]:
    """One word-outcome list per round strictly before round_num, oldest
    first, read from each round's already-committed diagnosis.json --
    the allocator's pooled model needs every completed round's data, not
    just the in-memory history this process happens to have resumed
    from."""
    rounds_words: list[list[dict]] = []
    for n in range(1, round_num):
        diagnosis_path = ROUNDS_DIR / f"round-{n}" / "diagnosis.json"
        if not diagnosis_path.exists():
            continue
        diag = json.loads(diagnosis_path.read_text(encoding="utf-8"))
        rounds_words.append(diag.get("words", []))
    return rounds_words


def is_creator_failed(entry: dict) -> bool:
    return entry.get("status") == "creator_failed"


def build_creator_failed_entry(
    round_num: int, news_date: str, corpus_sha256: str, strategy: Strategy, attempts: list[dict]
) -> dict:
    """The improvement-log entry for a round whose creator failed with every
    seed: no puzzle, no metrics (E = None), no reflection, strategy
    unchanged (strategy_after == strategy_before)."""
    return {
        "round": round_num,
        "news_date": news_date,
        "status": "creator_failed",
        "corpus_sha256": corpus_sha256,
        "E": None,
        "reason": "; ".join(f"seed {a['seed']}: {a['error']}" for a in attempts),
        "creator_attempts": attempts,
        "strategy_before": strategy.version,
        "strategy_after": strategy.version,
        "metrics": None,
        "path": "skipped_creator_failed",
        "changes": [],
        "next_round_outcome": None,
    }


def _history_entry_from_log(entry: dict) -> HistoryEntry:
    changes = entry.get("changes") or []
    applied = [c for c in changes if c.get("applied")]
    summary = "; ".join(f"{c['knob']}->{c.get('applied_to')}" for c in applied) or "no change applied"
    metrics = entry["metrics"]
    return HistoryEntry(
        round=entry["round"],
        news_date=entry["news_date"],
        strategy_version=entry["strategy_before"],
        band_error_sum=metrics["band_error_sum"],
        personas_in_band=metrics["personas_in_band"],
        signed_bias=metrics["signed_bias"],
        changes_summary=summary,
    )


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def _current_branch() -> str:
    return _git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()


def commit_and_push(message: str, paths: list[str]) -> None:
    """git add the given paths, commit (skipping cleanly if there is
    nothing staged) and push, retrying a failed push up to 4 times with
    backoff -- mirrors the session's own git push retry policy so a
    training run survives transient network errors."""
    _git("add", *paths)
    status = _git("status", "--porcelain", *paths)
    if not status.stdout.strip():
        return
    commit = _git("commit", "-m", message + COMMIT_FOOTER)
    if commit.returncode != 0:
        print(f"git commit failed, continuing without committing: {commit.stderr}", file=sys.stderr)
        return

    branch = _current_branch()
    last_err = ""
    for attempt in range(4):
        push = _git("push", "-u", "origin", branch)
        if push.returncode == 0:
            return
        last_err = push.stderr
        if attempt < 3:
            time.sleep(5 * (2 ** attempt))
    print(f"git push failed after 4 attempts: {last_err}", file=sys.stderr)


def run_round(
    round_num: int,
    news_date: date,
    current_strategy: Strategy,
    prior_history: list[HistoryEntry],
    strategy_by_version: dict[str, Strategy],
    seed: int = 1,
    closed_book: bool = False,
) -> tuple[HistoryEntry, Strategy]:
    if is_heldout(news_date):
        raise TrainingError(f"refusing to train on held-out date {news_date.isoformat()}")

    round_dir = ROUNDS_DIR / f"round-{round_num}"
    round_dir.mkdir(parents=True, exist_ok=True)
    puzzle_id = f"round-{round_num}"

    client = GuardianClient()
    with client:
        corpus = corpus_mod.build_day(news_date, client, refresh=False)

    # A thin news day can defeat one creator seed and not another: retry
    # with the next creator seed (same strategy, same day) before giving
    # up. The player keeps `seed` throughout -- the player never changes.
    def _create(creator_seed: int):
        return create_puzzle(
            corpus, current_strategy, llm=None, puzzle_id=puzzle_id, seed=creator_seed, traces_dir=round_dir,
        )

    def _on_retry(creator_seed: int, exc: CreatorError) -> None:
        print(f"round {round_num}: creator seed {creator_seed} failed ({exc}) -- retrying with the next seed")

    try:
        outcome = create_with_seed_retries(_create, CREATOR_SEEDS, on_retry=_on_retry)
    except CreatorRetriesExhausted as exc:
        (round_dir / CREATOR_FAILED_FILE).write_text(
            json.dumps({"news_date": news_date.isoformat(), "attempts": exc.attempts}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        raise RoundCreatorFailed(round_num, news_date, corpus.corpus_sha256, exc.attempts) from exc
    puzzle, trace = outcome.puzzle, outcome.trace
    (round_dir / CREATOR_FAILED_FILE).unlink(missing_ok=True)  # stale marker from an interrupted earlier run
    (round_dir / f"{puzzle_id}.json").rename(round_dir / "creator_trace.json")

    results = play_all(
        puzzle, corpus, llm=None, closed_book=False, seed=seed,
        traces_dir=round_dir / "player_traces",
    )
    puzzle.plays = [play_obj for play_obj, _ in results]

    # Closed-book leakage play is an optional diagnostic: it doubles the
    # player calls per round, so training leaves it off unless asked.
    closed_book_results = []
    closed_book_plays = None
    if closed_book:
        closed_book_results = play_all(
            puzzle, corpus, llm=None, closed_book=True, seed=seed,
            traces_dir=round_dir / "player_traces_closed_book",
        )
        closed_book_plays = {play_obj.persona: play_obj for play_obj, _ in closed_book_results}

    (round_dir / "puzzle.json").write_text(puzzle.model_dump_json(indent=2), encoding="utf-8")

    puzzle_dict = json.loads(puzzle.model_dump_json())
    validator_errors = check(puzzle_dict)
    if validator_errors:
        raise TrainingError(f"round {round_num} puzzle failed the official checker: {validator_errors}")

    metrics = compute_round_metrics(
        puzzle, trace.placed_words, closed_book_plays,
        target_composition=trace.target_composition, realized_composition=trace.realized_composition,
    )
    (round_dir / "metrics.json").write_text(
        json.dumps(metrics.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
    )

    diagnosis = diagnose_round(puzzle, trace.placed_words, closed_book_plays)
    (round_dir / "diagnosis.json").write_text(
        json.dumps(diagnosis.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8"
    )

    prior_rounds_words = _load_prior_rounds_words(round_num)
    allocator_stats = allocate.pooled_stats_from_rounds(
        prior_rounds_words + [[w.to_dict() for w in diagnosis.words]]
    )

    def _reflect_fn(allocation):
        return reflect_mod.reflect(
            current_strategy, prior_history, metrics, diagnosis, allocation,
            news_date.isoformat(), round_num, llm=None, seed=seed,
        )

    next_version = f"v{round_num}"
    next_strategy, controller_log = decide_next_strategy(
        current_strategy, metrics, prior_history, strategy_by_version, next_version, _reflect_fn,
        allocator_stats,
    )
    save_strategy(next_strategy, STRATEGY_DIR)

    player_calls = sum(1 + len(po.attempts) for po, _ in results) + sum(
        1 + len(po.attempts) for po, _ in closed_book_results
    )
    llm_calls = dict(trace.llm_calls)
    llm_calls["player"] = player_calls
    llm_calls["reflection"] = 1 if controller_log["path"] == "llm" else 0

    judge_summary = {
        "passed": sum(1 for v in trace.judge_results.values() if v.get("passed")),
        "total": len(trace.judge_results),
        "excluded_after_judge": trace.excluded_after_judge,
    }

    log_entry = log_mod.build_round_entry(
        round_num, news_date.isoformat(), corpus.corpus_sha256, current_strategy, next_strategy,
        puzzle, metrics, diagnosis, controller_log, judge_summary, validator_errors, llm_calls,
        closed_book_metrics={"leakage": metrics.closed_book_leakage},
    )
    log_entry["status"] = "ok"
    log_entry["floor_relaxed"] = list(trace.floor_relaxed)
    for group in trace.floor_relaxed:
        print(f"round {round_num}: floor_relaxed: {group} (no candidate in that group even after the targeted call)")
    log_entry["creator_seed"] = outcome.creator_seed
    log_entry["creator_failed_attempts"] = outcome.failed_attempts
    log_mod.append_entry(log_entry)
    log_mod.write_markdown()

    history_entry = HistoryEntry(
        round=round_num,
        news_date=news_date.isoformat(),
        strategy_version=current_strategy.version,
        band_error_sum=metrics.band_error_sum,
        personas_in_band=metrics.personas_in_band,
        signed_bias=metrics.signed_bias,
        changes_summary=_history_entry_from_log(log_entry).changes_summary,
    )
    return history_entry, next_strategy


def train(dates: list[date], commit: bool = True, closed_book: bool = False) -> int:
    if len(dates) != TOTAL_ROUNDS:
        raise TrainingError(f"train needs exactly {TOTAL_ROUNDS} dates, got {len(dates)}: {dates}")
    for d in dates:
        if is_heldout(d):
            raise TrainingError(f"refusing to train on held-out date {d.isoformat()}")

    STRATEGY_DIR.mkdir(parents=True, exist_ok=True)
    strategy_by_version = load_all_strategies()
    if "v0" not in strategy_by_version:
        strategy_by_version["v0"] = load_strategy()

    existing_entries = sorted(log_mod.read_entries(), key=lambda e: e["round"])
    # A creator_failed round has no metrics and changed nothing: it is
    # complete (never retried on resume) but not part of the history the
    # reflection, controller and revert rule look at.
    prior_history: list[HistoryEntry] = [
        _history_entry_from_log(e) for e in existing_entries if not is_creator_failed(e)
    ]
    completed_rounds = {e["round"] for e in existing_entries}

    current_strategy = strategy_by_version["v0"]
    for e in existing_entries:
        current_strategy = strategy_by_version[e["strategy_after"]]

    failed_rounds: list[int] = [e["round"] for e in existing_entries if is_creator_failed(e)]
    for i, news_date in enumerate(dates, start=1):
        if i in completed_rounds:
            print(f"round {i} already complete -- skipping (resumable)")
            continue

        print(f"=== round {i}/{TOTAL_ROUNDS}: {news_date.isoformat()} (strategy {current_strategy.version}) ===")
        try:
            history_entry, next_strategy = run_round(
                i, news_date, current_strategy, prior_history, strategy_by_version,
                closed_book=closed_book,
            )
        except RoundCreatorFailed as exc:
            entry = build_creator_failed_entry(
                i, news_date.isoformat(), exc.corpus_sha256, current_strategy, exc.attempts
            )
            log_mod.append_entry(entry)
            log_mod.write_markdown()
            failed_rounds.append(i)
            print(
                f"round {i} creator_failed: no valid puzzle with creator seeds "
                f"{[a['seed'] for a in exc.attempts]} -- reflection skipped, strategy stays "
                f"{current_strategy.version}; continuing with the next day.\n  reason: {entry['reason']}"
            )
            if commit:
                commit_and_push(
                    f"Training round {i}/{TOTAL_ROUNDS}: {news_date.isoformat()} (creator_failed, strategy unchanged)",
                    COMMIT_PATHS,
                )
            continue
        except QuotaExhausted as exc:
            if commit:
                commit_and_push(
                    f"Training: partial progress, stopped before round {i} (quota exhausted for {exc.model})",
                    COMMIT_PATHS,
                )
            print(
                f"\nQuota exhausted for {exc.model}; resets at {exc.resets_at.isoformat()}.\n"
                f"Resume later with the same command -- round {i} onward will run "
                f"(rounds 1..{i - 1} are already complete and will be skipped)."
            )
            return 1
        except (ServiceUnavailable, httpx.TimeoutException, RateLimited) as exc:
            # A 503 storm, a persistent network/read timeout, or a 429
            # that outlasted every role's primary+fallback retries -- the
            # provider itself is down, unreachable, or out of per-minute
            # headroom, not our daily quota. Stop as cleanly as a quota
            # exhaustion: commit what's done and let the next run resume
            # from here (likely within a minute or two for a 429).
            if commit:
                commit_and_push(
                    f"Training: partial progress, stopped before round {i} (provider unavailable)",
                    COMMIT_PATHS,
                )
            print(
                f"\nProvider unavailable: {exc}\n"
                f"Resume later with the same command -- round {i} onward will run "
                f"(rounds 1..{i - 1} are already complete and will be skipped)."
            )
            return 1

        strategy_by_version[next_strategy.version] = next_strategy
        prior_history.append(history_entry)
        current_strategy = next_strategy

        if len(prior_history) >= 2:
            prev = prior_history[-2]
            log_mod.set_next_round_outcome(
                prev.round,
                {
                    "round": history_entry.round,
                    "band_error_sum": history_entry.band_error_sum,
                    "personas_in_band": history_entry.personas_in_band,
                    "signed_bias": history_entry.signed_bias,
                    "improved": history_entry.band_error_sum <= prev.band_error_sum,
                },
            )
            log_mod.write_markdown()

        print(
            f"round {i} done: E={history_entry.band_error_sum}, "
            f"personas_in_band={history_entry.personas_in_band}/3 -> strategy {next_strategy.version}"
        )
        if commit:
            commit_and_push(
                f"Training round {i}/{TOTAL_ROUNDS}: {news_date.isoformat()} "
                f"(E={history_entry.band_error_sum}, in_band={history_entry.personas_in_band}/3)",
                COMMIT_PATHS,
            )

    if failed_rounds:
        print(
            f"\nTraining complete: {TOTAL_ROUNDS - len(failed_rounds)} of {TOTAL_ROUNDS} rounds trained; "
            f"creator_failed rounds (skipped, strategy unchanged): {sorted(failed_rounds)}. "
            f"See outputs/improvement_log.md"
        )
    else:
        print(f"\nTraining complete: {TOTAL_ROUNDS} rounds. See outputs/improvement_log.md")
    return 0
