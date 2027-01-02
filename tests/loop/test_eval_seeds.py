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
    assert summary["seeds"] == [1, 2]
    assert summary["complete"] is True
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
    assert summary["seeds"] == [1]
    assert {c[2] for c in fake.calls} == {1}
    assert len(fake.calls) == len(HELDOUT_DATES) * 2


def test_eval_rejects_zero_seeds(tmp_path):
    with pytest.raises(ValueError):
        eval_mod.run_eval(allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), seeds=0,
                          eval_dir=tmp_path / "eval", play_one=FakePlayOne())


# --- subsets of held-out days, merged into one combined table ---------------


def test_eval_subset_runs_only_those_days_and_merges_into_one_table(tmp_path):
    strategy_dir = _strategy_dir(tmp_path)
    eval_dir = tmp_path / "eval"
    d1, d2, d3 = HELDOUT_DATES

    saturday = FakePlayOne()
    first = eval_mod.run_eval(
        allow_not_ended=True, strategy_dir=strategy_dir, seeds=2, eval_dir=eval_dir,
        play_one=saturday, dates=[d1, d2],
    )
    assert {c[1] for c in saturday.calls} == {d1.isoformat(), d2.isoformat()}
    assert first["complete"] is False
    assert f"{d3.isoformat()}/s1" in first["missing"]
    assert "INCOMPLETE" in (eval_dir / "eval_table.md").read_text(encoding="utf-8")

    sunday = FakePlayOne()
    combined = eval_mod.run_eval(
        allow_not_ended=True, strategy_dir=strategy_dir, seeds=2, eval_dir=eval_dir,
        play_one=sunday, dates=[d3],
    )
    assert {c[1] for c in sunday.calls} == {d3.isoformat()}  # earlier days are not re-run
    assert combined["complete"] is True
    assert combined["dates_covered"] == [d.isoformat() for d in HELDOUT_DATES]
    assert len(combined["rows"]) == 2 * 3
    assert [(r["news_date"], r["seed"]) for r in combined["rows"]] == [
        (d.isoformat(), s) for d in HELDOUT_DATES for s in (1, 2)
    ]
    # Same numbers as one all-days run (see the test above).
    assert combined["per_seed"][0]["mean_E_diff"] == -2
    assert combined["per_seed"][1]["mean_E_diff"] == 2
    assert combined["sign_count"] == {"latest_improved": 3, "latest_worse": 3, "tied": 0}

    table = (eval_dir / "eval_table.md").read_text(encoding="utf-8")
    assert "Coverage: complete" in table
    for d in HELDOUT_DATES:
        assert f"| {d.isoformat()} | 1 |" in table


def test_eval_rerun_of_a_day_replaces_its_rows(tmp_path):
    strategy_dir = _strategy_dir(tmp_path)
    eval_dir = tmp_path / "eval"
    eval_mod.run_eval(allow_not_ended=True, strategy_dir=strategy_dir, eval_dir=eval_dir,
                      play_one=FakePlayOne(), dates=[HELDOUT_DATES[0]])
    again = eval_mod.run_eval(allow_not_ended=True, strategy_dir=strategy_dir, eval_dir=eval_dir,
                              play_one=FakePlayOne(), dates=[HELDOUT_DATES[0]])
    assert len(again["rows"]) == 1


def test_eval_refuses_to_merge_rows_from_a_different_latest_strategy(tmp_path):
    strategy_dir = _strategy_dir(tmp_path)
    eval_dir = tmp_path / "eval"
    eval_mod.run_eval(allow_not_ended=True, strategy_dir=strategy_dir, eval_dir=eval_dir,
                      play_one=FakePlayOne(), dates=[HELDOUT_DATES[0]])
    newer = json.loads((strategy_dir / "strategy_v3.json").read_text(encoding="utf-8"))
    newer["version"] = "v4"
    (strategy_dir / "strategy_v4.json").write_text(json.dumps(newer), encoding="utf-8")
    with pytest.raises(ValueError, match="one strategy"):
        eval_mod.run_eval(allow_not_ended=True, strategy_dir=strategy_dir, eval_dir=eval_dir,
                          play_one=FakePlayOne(), dates=[HELDOUT_DATES[1]])


def test_eval_rejects_non_heldout_and_duplicate_dates(tmp_path):
    from datetime import date

    strategy_dir = _strategy_dir(tmp_path)
    for bad in ([date(2026, 12, 30)], [date(2026, 12, 28)], [HELDOUT_DATES[0], HELDOUT_DATES[0]], []):
        with pytest.raises(ValueError):
            eval_mod.run_eval(allow_not_ended=True, strategy_dir=strategy_dir, eval_dir=tmp_path / "eval",
                              play_one=FakePlayOne(), dates=bad)


def test_eval_still_refuses_a_day_whose_ist_day_has_not_ended(tmp_path, monkeypatch):
    monkeypatch.setattr(eval_mod, "ist_day_has_ended", lambda d: d != HELDOUT_DATES[2])
    strategy_dir = _strategy_dir(tmp_path)
    with pytest.raises(ValueError, match="has not ended"):
        eval_mod.run_eval(strategy_dir=strategy_dir, eval_dir=tmp_path / "eval",
                          play_one=FakePlayOne(), dates=[HELDOUT_DATES[2]])
    # ...but the days that have ended run fine on their own.
    summary = eval_mod.run_eval(strategy_dir=strategy_dir, eval_dir=tmp_path / "eval",
                                play_one=FakePlayOne(), dates=list(HELDOUT_DATES[:2]))
    assert summary["dates_covered"] == [d.isoformat() for d in HELDOUT_DATES[:2]]


# --- creator retries, failed pairs, incremental save --------------------------


def test_eval_retry_seeds_never_coincide_across_eval_seeds():
    seqs = [eval_mod.eval_creator_seeds(s) for s in range(1, 6)]
    assert seqs[0] == (1, 101, 201)
    flat = [x for seq in seqs for x in seq]
    assert len(flat) == len(set(flat))


def test_play_one_retries_creator_seeds_like_final(tmp_path, monkeypatch):
    from engine.creator.errors import CreatorError

    tried = []

    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def create_puzzle(corpus, strategy, llm, puzzle_id, seed, traces_dir):
        tried.append(seed)
        if seed == 1:
            raise CreatorError("no grid within the bounds")
        trace = SimpleNamespace(placed_words=[], target_composition={}, realized_composition={})
        return SimpleNamespace(plays=[], model_dump_json=lambda: "{}"), trace

    monkeypatch.setattr(eval_mod, "GuardianClient", _Client)
    monkeypatch.setattr(eval_mod.corpus_mod, "build_day", lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr(eval_mod, "create_puzzle", create_puzzle)
    monkeypatch.setattr(eval_mod, "play_all", lambda *a, **k: [])
    monkeypatch.setattr(eval_mod, "check", lambda puzzle: [])
    monkeypatch.setattr(eval_mod, "compute_round_metrics", lambda *a, **k: _metrics(2))

    strategy = json.loads(V0_PATH.read_text(encoding="utf-8"))
    from engine.creator.strategy import Strategy

    _p, metrics, errs, creator_seed = eval_mod._play_one(
        Strategy.model_validate(strategy), HELDOUT_DATES[0], "eval-v0-s1-x", 1, tmp_path
    )
    assert tried == [1, 101]
    assert creator_seed == 101
    assert metrics.band_error_sum == 2


class FailingPlayOne(FakePlayOne):
    """v3 cannot build a puzzle on the first held-out day (any seed)."""

    def __call__(self, strategy, news_date, puzzle_id, seed, eval_dir):
        if strategy.version == "v3" and news_date == HELDOUT_DATES[0]:
            self.calls.append((strategy.version, news_date.isoformat(), seed, puzzle_id))
            raise eval_mod.EvalCreatorFailed("v3", [{"seed": s, "error": "no grid"} for s in (1, 101, 201)])
        return super().__call__(strategy, news_date, puzzle_id, seed, eval_dir)


def test_creator_failed_pair_is_recorded_excluded_from_means_and_the_run_continues(tmp_path):
    summary = eval_mod.run_eval(
        allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), eval_dir=tmp_path / "eval",
        play_one=FailingPlayOne(), dates=list(HELDOUT_DATES[:2]),
    )
    failed_row, ok_row = summary["rows"]
    assert failed_row["E_diff"] is None and failed_row["creator_failed"] == ["v3"]
    assert failed_row["v0"]["E"] == 4  # the side that did build is kept
    assert ok_row["E_diff"] == -2
    assert summary["creator_failed_pairs"] == [f"{HELDOUT_DATES[0].isoformat()}/s1"]
    assert summary["mean_E_diff"] == -2  # only the complete pair counts
    assert "creator_failed (v3)" in (tmp_path / "eval" / "eval_table.md").read_text(encoding="utf-8")


class QuotaStopPlayOne(FakePlayOne):
    def __call__(self, strategy, news_date, puzzle_id, seed, eval_dir):
        if news_date == HELDOUT_DATES[1]:
            raise RuntimeError("quota exhausted")
        return super().__call__(strategy, news_date, puzzle_id, seed, eval_dir)


def test_rows_are_saved_after_every_pair(tmp_path):
    with pytest.raises(RuntimeError):
        eval_mod.run_eval(
            allow_not_ended=True, strategy_dir=_strategy_dir(tmp_path), eval_dir=tmp_path / "eval",
            play_one=QuotaStopPlayOne(), dates=list(HELDOUT_DATES[:2]),
        )
    saved = json.loads((tmp_path / "eval" / "eval_summary.json").read_text(encoding="utf-8"))
    assert [r["news_date"] for r in saved["rows"]] == [HELDOUT_DATES[0].isoformat()]
