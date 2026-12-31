"""`eval --seeds N`: v0 vs latest on every held-out day, once per creator
seed, with a fake play_one (no LLM, no network)."""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from engine.loop import eval as eval_mod
from engine.news.config import HELDOUT_DATES

PUZZLE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
V0_PATH = Path(__file__).resolve().parents[2] / "strategy" / "strategy_v0.json"


def _strategy_dir(tmp_path: Path) -> Path:
    data = json.loads(V0_PATH.read_text(encoding="utf-8"))
    data["version"] = "v3"
    out = tmp_path / "strategy"
    out.mkdir()
    (out / "strategy_v3.json").write_text(json.dumps(data), encoding="utf-8")
    return out


def _metrics(e: int):
    return SimpleNamespace(
        band_error_sum=e,
        personas_in_band=3 if e == 0 else 1,
        personas={"sports_fan": SimpleNamespace(gave_up=False)},
        closed_book_leakage=[],
    )


class FakePlayOne:
    """E depends on (version, creator seed): v0 always E=4; v3 gets E=2 on
    seed 1 and E=6 on seed 2 -- so the per-seed diffs differ in sign."""

    def __init__(self):
        self.calls: list[tuple[str, str, int, str]] = []

    def __call__(self, strategy, news_date, puzzle_id, seed, eval_dir):
        self.calls.append((strategy.version, news_date.isoformat(), seed, puzzle_id))
        e = 4 if strategy.version == "v0" else {1: 2, 2: 6}[seed]
        return None, _metrics(e), []


def test_eval_puzzle_id_format():
    pid = eval_mod.eval_puzzle_id("v0", 1, HELDOUT_DATES[0])
    assert pid == f"eval-v0-s1-{HELDOUT_DATES[0].isoformat()}"
    assert PUZZLE_ID_RE.match(pid)


def test_eval_runs_every_seed_and_reports_per_seed_and_mean(tmp_path):
    fake = FakePlayOne()
    summary = eval_mod.run_eval(
        allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), seeds=2,
        eval_dir=tmp_path / "eval", play_one=fake,
    )

    # 2 seeds x 3 held-out days x 2 strategies, creator seed passed through.
    assert len(fake.calls) == 2 * len(HELDOUT_DATES) * 2
    assert {c[2] for c in fake.calls} == {1, 2}
    ids = [c[3] for c in fake.calls]
    assert len(set(ids)) == len(ids)
    assert all(PUZZLE_ID_RE.match(i) for i in ids)
    assert f"eval-v0-s2-{HELDOUT_DATES[0].isoformat()}" in ids
    assert f"eval-v3-s1-{HELDOUT_DATES[-1].isoformat()}" in ids

    assert summary["latest_strategy_version"] == "v3"
    assert summary["seeds"] == 2
    seed1, seed2 = summary["per_seed"]
    assert (seed1["seed"], seed1["mean_E_v0"], seed1["mean_E_latest"], seed1["mean_E_diff"]) == (1, 4, 2, -2)
    assert seed1["sign_count"] == {"latest_improved": 3, "latest_worse": 0, "tied": 0}
    assert (seed2["seed"], seed2["mean_E_diff"]) == (2, 2)
    assert seed2["sign_count"] == {"latest_improved": 0, "latest_worse": 3, "tied": 0}

    assert summary["mean_over_seeds"] == {"mean_E_v0": 4, "mean_E_latest": 4, "mean_E_diff": 0}
    assert summary["mean_E_diff"] == 0
    assert summary["sign_count"] == {"latest_improved": 3, "latest_worse": 3, "tied": 0}
    assert len(summary["rows"]) == 2 * len(HELDOUT_DATES)

    saved = json.loads((tmp_path / "eval" / "eval_summary.json").read_text(encoding="utf-8"))
    assert saved["per_seed"][1]["rows"][0]["latest_puzzle_id"].startswith("eval-v3-s2-")


def test_eval_default_is_one_seed(tmp_path):
    fake = FakePlayOne()
    summary = eval_mod.run_eval(
        allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), eval_dir=tmp_path / "eval", play_one=fake,
    )
    assert summary["seeds"] == 1
    assert {c[2] for c in fake.calls} == {1}
    assert len(fake.calls) == len(HELDOUT_DATES) * 2


def test_eval_rejects_zero_seeds(tmp_path):
    with pytest.raises(ValueError):
        eval_mod.run_eval(allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), seeds=0,
                          eval_dir=tmp_path / "eval", play_one=FakePlayOne())
