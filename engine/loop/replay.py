"""`replay`: re-runs the training rounds under CROSSWIRE_LLM_MODE=replay
(every LLM call must hit the committed cache -- a live call raises
ReplayCacheMiss) into a separate directory, and asserts the regenerated
puzzle/metrics files are byte-identical to the committed ones. A
determinism check on the already-committed training run, not a new one:
it never touches the real outputs/strategy/log and never commits.
"""
from __future__ import annotations

import os
import shutil
from datetime import date
from pathlib import Path

from engine.loop import log as log_mod
from engine.loop import train as train_mod

REPLAY_DIR = Path("outputs/replay")


def _compare_file(committed: Path, replayed: Path) -> str | None:
    if not committed.exists():
        return f"{committed} does not exist to compare against"
    if not replayed.exists():
        return f"{replayed} was not produced by the replay"
    if committed.read_bytes() != replayed.read_bytes():
        return f"{committed} and {replayed} differ"
    return None


def run_replay(dates: list[date]) -> int:
    os.environ["CROSSWIRE_LLM_MODE"] = "replay"

    original_rounds_dir = train_mod.ROUNDS_DIR
    original_strategy_dir = train_mod.STRATEGY_DIR
    original_jsonl_path = log_mod.JSONL_PATH
    original_md_path = log_mod.MD_PATH

    if REPLAY_DIR.exists():
        shutil.rmtree(REPLAY_DIR)
    REPLAY_DIR.mkdir(parents=True, exist_ok=True)
    replay_strategy_dir = REPLAY_DIR / "strategy"
    replay_strategy_dir.mkdir(parents=True, exist_ok=True)
    v0_path = original_strategy_dir / "strategy_v0.json"
    if v0_path.exists():
        shutil.copy(v0_path, replay_strategy_dir / "strategy_v0.json")

    train_mod.ROUNDS_DIR = REPLAY_DIR / "rounds"
    train_mod.STRATEGY_DIR = replay_strategy_dir
    log_mod.JSONL_PATH = REPLAY_DIR / "improvement_log.jsonl"
    log_mod.MD_PATH = REPLAY_DIR / "improvement_log.md"
    try:
        code = train_mod.train(dates, commit=False)
    finally:
        train_mod.ROUNDS_DIR = original_rounds_dir
        train_mod.STRATEGY_DIR = original_strategy_dir
        log_mod.JSONL_PATH = original_jsonl_path
        log_mod.MD_PATH = original_md_path
        os.environ.pop("CROSSWIRE_LLM_MODE", None)

    if code != 0:
        return code

    mismatches: list[str] = []
    for n in range(1, len(dates) + 1):
        # A creator_failed round produced only its failure marker.
        names = (
            ("creator_failed.json",)
            if (original_rounds_dir / f"round-{n}" / "creator_failed.json").exists()
            else ("puzzle.json", "creator_trace.json", "metrics.json", "diagnosis.json")
        )
        for name in names:
            committed = original_rounds_dir / f"round-{n}" / name
            replayed = REPLAY_DIR / "rounds" / f"round-{n}" / name
            mismatch = _compare_file(committed, replayed)
            if mismatch:
                mismatches.append(mismatch)

    if mismatches:
        print("replay mismatch:")
        for m in mismatches:
            print(f"  - {m}")
        return 1

    print(f"replay OK: {len(dates)} rounds byte-identical to the committed outputs")
    return 0
