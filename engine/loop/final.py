"""`final`: builds the 3 held-out puzzles (final-1..3) from the latest
trained strategy, runs the official checker on each, and copies them into
web/puzzles. Built as part of the loop but not run until the person asks
for it and the held-out dates' IST days have actually ended.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from engine.creator.creator import create_puzzle
from engine.creator.errors import CreatorError
from engine.creator.strategy import Strategy
from engine.loop.creator_retry import CREATOR_SEEDS, CreatorRetriesExhausted, create_with_seed_retries
from engine.loop.train import STRATEGY_DIR, load_all_strategies
from engine.news import corpus as corpus_mod
from engine.news.config import ist_day_has_ended, is_heldout
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

FINAL_DIR = Path("outputs/final")
WEB_PUZZLES_DIR = Path("web/puzzles")
TOTAL_FINAL_PUZZLES = 3


class FinalDayFailed(RuntimeError):
    """The creator failed with every seed on one final day. `final` stops
    here: it never substitutes another day for a requested one."""

    def __init__(self, puzzle_id: str, news_date: date, attempts: list[dict]):
        self.puzzle_id = puzzle_id
        self.news_date = news_date
        self.attempts = attempts
        detail = "; ".join(f"seed {a['seed']}: {a['error']}" for a in attempts)
        super().__init__(
            f"{puzzle_id} ({news_date.isoformat()}): creator failed with every creator seed "
            f"{[a['seed'] for a in attempts]} -- stopping without substituting another day. {detail}"
        )


def _version_num(strategy: Strategy) -> int:
    return int(strategy.version.lstrip("v") or 0)


def latest_strategy(strategy_dir: Path = STRATEGY_DIR) -> Strategy:
    versions = load_all_strategies(strategy_dir)
    if not versions:
        raise RuntimeError("no trained strategy found on disk -- run `python run.py train` first")
    return max(versions.values(), key=_version_num)


def run_final(dates: list[date], allow_heldout: bool = False, seed: int = 1) -> list[Path]:
    if len(dates) != TOTAL_FINAL_PUZZLES:
        raise ValueError(f"final needs exactly {TOTAL_FINAL_PUZZLES} dates, got {len(dates)}")
    for d in dates:
        if is_heldout(d) and not allow_heldout:
            raise ValueError(f"{d.isoformat()} is a held-out date -- pass --allow-heldout to use it")
        if not ist_day_has_ended(d):
            raise ValueError(f"{d.isoformat()}'s IST day has not ended yet")

    strategy = latest_strategy()
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    WEB_PUZZLES_DIR.mkdir(parents=True, exist_ok=True)

    index: list[dict] = []
    written: list[Path] = []
    for n, news_date in enumerate(dates, start=1):
        puzzle_id = f"final-{n}"
        client = GuardianClient()
        with client:
            corpus = corpus_mod.build_day(news_date, client, refresh=False)

        # Retry a CreatorError with creator seeds 2, then 3 (same strategy,
        # same day); the player keeps `seed`. If every seed fails, stop.
        def _create(creator_seed: int, corpus=corpus, puzzle_id=puzzle_id):
            return create_puzzle(
                corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=creator_seed,
                traces_dir=FINAL_DIR / "creator_traces",
            )

        def _on_retry(creator_seed: int, exc: CreatorError, puzzle_id=puzzle_id) -> None:
            print(f"{puzzle_id}: creator seed {creator_seed} failed ({exc}) -- retrying with the next seed")

        try:
            outcome = create_with_seed_retries(_create, CREATOR_SEEDS, on_retry=_on_retry)
        except CreatorRetriesExhausted as exc:
            raise FinalDayFailed(puzzle_id, news_date, exc.attempts) from exc
        puzzle = outcome.puzzle
        results = play_all(
            puzzle, corpus, llm=None, seed=seed, traces_dir=FINAL_DIR / "player_traces" / puzzle_id
        )
        puzzle.plays = [play_obj for play_obj, _ in results]

        path = FINAL_DIR / f"{puzzle_id}.json"
        path.write_text(puzzle.model_dump_json(indent=2), encoding="utf-8")

        errs = check(json.loads(puzzle.model_dump_json()))
        if errs:
            raise RuntimeError(f"{puzzle_id} failed the official checker: {errs}")

        web_path = WEB_PUZZLES_DIR / f"{puzzle_id}.json"
        web_path.write_text(puzzle.model_dump_json(indent=2), encoding="utf-8")
        index.append({"file": f"{puzzle_id}.json", "puzzle_id": puzzle_id, "news_date": news_date.isoformat()})
        written.append(path)

    (WEB_PUZZLES_DIR / "index.json").write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return written
