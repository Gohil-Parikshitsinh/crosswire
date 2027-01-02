"""Backup final-puzzle package: the same pipeline as `final` (latest
strategy, creator seed retries 1..3, player seed 1, official checker), but
for an arbitrary list of dates -- e.g. a spare day plus the first held-out
days -- written ONLY to outputs/backup/ (never outputs/final/ or
web/puzzles/). Puzzle ids are final-1..N in the order the dates are given.

Used as insurance for the last held-out day: if it cannot be built in time,
the backup set is a complete, checker-passing final-1..3 package. Dates
already built by `final` with the same strategy and creator seed are served
from the LLM cache (no prompt contains the puzzle id), so they cost nothing.

    python -m engine.loop.backup 2026-12-30,2026-12-31,2027-01-01
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from engine.creator.creator import create_puzzle
from engine.creator.errors import CreatorError
from engine.loop.creator_retry import CREATOR_SEEDS, CreatorRetriesExhausted, create_with_seed_retries
from engine.loop.final import latest_strategy
from engine.news import corpus as corpus_mod
from engine.news.config import ist_day_has_ended
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

BACKUP_DIR = Path("outputs/backup")
PLAYER_SEED = 1


def build_backup(dates: list[date]) -> list[Path]:
    if not dates or len(set(dates)) != len(dates):
        raise ValueError("backup needs one or more distinct dates")
    for d in dates:
        if not ist_day_has_ended(d):
            raise ValueError(f"{d.isoformat()}'s IST day has not ended yet")

    strategy = latest_strategy()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    written: list[Path] = []
    for n, news_date in enumerate(dates, start=1):
        puzzle_id = f"final-{n}"
        client = GuardianClient()
        with client:
            corpus = corpus_mod.build_day(news_date, client, refresh=False)

        def _create(creator_seed: int, corpus=corpus, puzzle_id=puzzle_id):
            return create_puzzle(
                corpus, strategy, llm=None, puzzle_id=puzzle_id, seed=creator_seed,
                traces_dir=BACKUP_DIR / "creator_traces",
            )

        def _on_retry(creator_seed: int, exc: CreatorError, puzzle_id=puzzle_id) -> None:
            print(f"backup {puzzle_id}: creator seed {creator_seed} failed ({exc}) -- retrying with the next seed")

        try:
            outcome = create_with_seed_retries(_create, CREATOR_SEEDS, on_retry=_on_retry)
        except CreatorRetriesExhausted as exc:
            raise RuntimeError(f"backup {puzzle_id} ({news_date.isoformat()}): {exc}") from exc
        puzzle = outcome.puzzle
        results = play_all(
            puzzle, corpus, llm=None, seed=PLAYER_SEED, traces_dir=BACKUP_DIR / "player_traces" / puzzle_id
        )
        puzzle.plays = [play_obj for play_obj, _ in results]

        errs = check(json.loads(puzzle.model_dump_json()))
        if errs:
            raise RuntimeError(f"backup {puzzle_id} failed the official checker: {errs}")
        path = BACKUP_DIR / f"{puzzle_id}.json"
        path.write_text(puzzle.model_dump_json(indent=2), encoding="utf-8")
        manifest[puzzle_id] = {
            "news_date": news_date.isoformat(),
            "strategy_version": strategy.version,
            "creator_seed": outcome.creator_seed,
            "failed_creator_attempts": outcome.failed_attempts,
        }
        (BACKUP_DIR / "backup_manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        written.append(path)
        print(f"backup {puzzle_id} ({news_date.isoformat()}): PASS, wrote {path}")
    return written


if __name__ == "__main__":
    from engine.news.cli import parse_dates

    build_backup(parse_dates(sys.argv[1]))
