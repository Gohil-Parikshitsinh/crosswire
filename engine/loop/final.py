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
from engine.creator.strategy import Strategy
from engine.loop.train import STRATEGY_DIR, load_all_strategies
from engine.news import corpus as corpus_mod
from engine.news.config import ist_day_has_ended, is_heldout
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

FINAL_DIR = Path("outputs/final")
WEB_PUZZLES_DIR = Path("web/puzzles")
TOTAL_FINAL_PUZZLES = 3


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

        puzzle, _trace = create_puzzle(
            corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=seed,
            traces_dir=FINAL_DIR / "creator_traces",
        )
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
