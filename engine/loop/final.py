"""`final`: builds the held-out puzzles final-1..3 (one per held-out date,
final-N always being HELDOUT_DATES[N-1]) from the latest trained strategy,
runs the official checker on each, and copies them into web/puzzles.

It accepts any subset of the held-out dates, so days can be built as each
one's IST day ends (e.g. 31 Dec + 1 Jan on one run, 2 Jan on the next).
outputs/final/final_manifest.json records every built puzzle's date,
strategy version and creator seed; web/puzzles/index.json is rebuilt from
it after every puzzle, so it always lists every final puzzle built so far.
All final puzzles must come from ONE strategy: a run refuses to add a day
with a different latest strategy than the puzzles already built.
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
from engine.news.config import HELDOUT_DATES, ist_day_has_ended, is_heldout
from engine.news.fetch_guardian import GuardianClient
from engine.player.player import play_all
from tools.check_puzzle import check

FINAL_DIR = Path("outputs/final")
WEB_PUZZLES_DIR = Path("web/puzzles")
TOTAL_FINAL_PUZZLES = len(HELDOUT_DATES)
MANIFEST_NAME = "final_manifest.json"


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


def final_puzzle_id(news_date: date) -> str:
    """final-N for the N-th held-out date (1-based), whatever order the days
    are built in."""
    return f"final-{HELDOUT_DATES.index(news_date) + 1}"


def _manifest_path() -> Path:
    return FINAL_DIR / MANIFEST_NAME


def load_manifest() -> dict[str, dict]:
    path = _manifest_path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_manifest(manifest: dict[str, dict]) -> None:
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    _manifest_path().write_text(
        json.dumps(dict(sorted(manifest.items())), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def _write_web_index(manifest: dict[str, dict]) -> None:
    """web/puzzles/index.json = every final puzzle built so far, in final-N
    order (the web page's final-puzzle list)."""
    index = [
        {"file": f"{puzzle_id}.json", "puzzle_id": puzzle_id, "news_date": entry["news_date"]}
        for puzzle_id, entry in sorted(manifest.items())
        if (WEB_PUZZLES_DIR / f"{puzzle_id}.json").exists()
    ]
    WEB_PUZZLES_DIR.mkdir(parents=True, exist_ok=True)
    (WEB_PUZZLES_DIR / "index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def final_status() -> dict[str, list[str]]:
    """Which of final-1..N are built (per the manifest) and which are still
    missing, as "final-N (date)" strings."""
    manifest = load_manifest()
    built, missing = [], []
    for d in HELDOUT_DATES:
        puzzle_id = final_puzzle_id(d)
        label = f"{puzzle_id} ({d.isoformat()})"
        if puzzle_id in manifest:
            built.append(f"{label}, strategy {manifest[puzzle_id]['strategy_version']}")
        else:
            missing.append(label)
    return {"built": built, "missing": missing}


def _validate_dates(dates: list[date], allow_heldout: bool) -> None:
    if not dates:
        raise ValueError("final needs at least one held-out date")
    if len(set(dates)) != len(dates):
        raise ValueError(f"final got a date more than once: {[d.isoformat() for d in dates]}")
    heldout = ", ".join(d.isoformat() for d in HELDOUT_DATES)
    for d in dates:
        if not is_heldout(d):
            raise ValueError(f"{d.isoformat()} is not a held-out date -- final builds only {heldout}")
        if not allow_heldout:
            raise ValueError(f"{d.isoformat()} is a held-out date -- pass --allow-heldout to use it")
        if not ist_day_has_ended(d):
            raise ValueError(f"{d.isoformat()}'s IST day has not ended yet")


def run_final(dates: list[date], allow_heldout: bool = False, seed: int = 1) -> list[Path]:
    """Build final-N for each requested held-out date (any non-empty subset
    of HELDOUT_DATES). Re-building a day overwrites it."""
    _validate_dates(dates, allow_heldout)

    strategy = latest_strategy()
    manifest = load_manifest()
    requested_ids = {final_puzzle_id(d) for d in dates}
    mismatched = {
        pid: entry["strategy_version"]
        for pid, entry in manifest.items()
        if pid not in requested_ids and entry.get("strategy_version") != strategy.version
    }
    if mismatched:
        raise ValueError(
            f"already-built final puzzles used a different strategy {mismatched} than the latest "
            f"({strategy.version}); every final puzzle must come from one strategy -- rebuild those "
            f"days too, or remove {_manifest_path()} to start over"
        )

    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    WEB_PUZZLES_DIR.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for news_date in sorted(dates):
        puzzle_id = final_puzzle_id(news_date)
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
        manifest[puzzle_id] = {
            "news_date": news_date.isoformat(),
            "strategy_version": strategy.version,
            "creator_seed": outcome.creator_seed,
            "failed_creator_attempts": outcome.failed_attempts,
        }
        _save_manifest(manifest)
        _write_web_index(manifest)
        written.append(path)

    return written
