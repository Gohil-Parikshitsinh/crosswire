"""Creator seed retries: the shared helper, the train loop's creator_failed
path (record, skip reflection, keep strategy, continue, never crash) and
final's stop-and-report path. Every LLM/network piece is faked."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from engine.creator.errors import CreatorError
from engine.creator.strategy import load_strategy
from engine.loop import final as final_mod
from engine.loop import log as log_mod
from engine.loop import train as train_mod
from engine.loop.creator_retry import CREATOR_SEEDS, CreatorRetriesExhausted, create_with_seed_retries
from engine.loop.reflect import HistoryEntry
from engine.news.config import HELDOUT_DATES

TRAIN_DATES = [date(2026, 12, d) for d in (24, 25, 26, 27, 28)]


# --- helper ------------------------------------------------------------------


def test_creator_seeds_are_1_then_2_then_3():
    assert CREATOR_SEEDS == (1, 2, 3)


def test_retry_succeeds_on_a_later_seed():
    seen = []

    def create(seed):
        seen.append(seed)
        if seed < 3:
            raise CreatorError(f"thin day, seed {seed}")
        return "puzzle", "trace"

    outcome = create_with_seed_retries(create)
    assert seen == [1, 2, 3]
    assert (outcome.puzzle, outcome.trace, outcome.creator_seed) == ("puzzle", "trace", 3)
    assert [a["seed"] for a in outcome.failed_attempts] == [1, 2]
    assert "thin day, seed 2" in outcome.failed_attempts[1]["error"]


def test_first_seed_success_makes_no_retry():
    seen = []
    outcome = create_with_seed_retries(lambda seed: (seen.append(seed), ("p", "t"))[1])
    assert seen == [1]
    assert outcome.creator_seed == 1 and outcome.failed_attempts == []


def test_all_seeds_failing_raises_with_every_reason():
    def create(seed):
        raise CreatorError(f"no grid for seed {seed}")

    with pytest.raises(CreatorRetriesExhausted) as info:
        create_with_seed_retries(create)
    assert [a["seed"] for a in info.value.attempts] == [1, 2, 3]
    assert "no grid for seed 3" in str(info.value)


def test_non_creator_errors_are_not_retried():
    seen = []

    def create(seed):
        seen.append(seed)
        raise RuntimeError("quota or provider trouble is not the creator's fault")

    with pytest.raises(RuntimeError):
        create_with_seed_retries(create)
    assert seen == [1]


# --- train: run_round -----------------------------------------------------------


class _FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _boom(*args, **kwargs):
    raise AssertionError("must not be called after the creator failed")


def test_run_round_retries_creator_seeds_then_raises_round_creator_failed(tmp_path, monkeypatch):
    seeds_tried = []

    def failing_create_puzzle(corpus, strategy, llm, puzzle_id, seed, traces_dir):
        seeds_tried.append(seed)
        raise CreatorError(f"could not assemble a grid within the composition bounds (seed {seed})")

    monkeypatch.setattr(train_mod, "ROUNDS_DIR", tmp_path / "rounds")
    monkeypatch.setattr(train_mod, "GuardianClient", _FakeClient)
    monkeypatch.setattr(train_mod.corpus_mod, "build_day", lambda *a, **k: SimpleNamespace(corpus_sha256="abc"))
    monkeypatch.setattr(train_mod, "create_puzzle", failing_create_puzzle)
    monkeypatch.setattr(train_mod, "play_all", _boom)
    monkeypatch.setattr(train_mod.reflect_mod, "reflect", _boom)
    monkeypatch.setattr(train_mod, "decide_next_strategy", _boom)
    monkeypatch.setattr(train_mod, "save_strategy", _boom)

    strategy = load_strategy()
    with pytest.raises(train_mod.RoundCreatorFailed) as info:
        train_mod.run_round(3, TRAIN_DATES[2], strategy, [], {"v0": strategy})

    assert seeds_tried == [1, 2, 3]
    assert [a["seed"] for a in info.value.attempts] == [1, 2, 3]
    assert info.value.corpus_sha256 == "abc"
    marker = json.loads((tmp_path / "rounds" / "round-3" / "creator_failed.json").read_text(encoding="utf-8"))
    assert marker["news_date"] == "2026-12-26"
    assert len(marker["attempts"]) == 3


# --- train: the loop ------------------------------------------------------------


def _redirect_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(train_mod, "ROUNDS_DIR", tmp_path / "rounds")
    monkeypatch.setattr(train_mod, "STRATEGY_DIR", tmp_path / "strategy")
    monkeypatch.setattr(log_mod, "JSONL_PATH", tmp_path / "improvement_log.jsonl")
    monkeypatch.setattr(log_mod, "MD_PATH", tmp_path / "improvement_log.md")


class FakeRunRound:
    """Round 3's creator fails with every seed; every other round "trains"
    (writes a minimal log entry, bumps the strategy version)."""

    def __init__(self, failing_rounds=(3,)):
        self.failing_rounds = set(failing_rounds)
        self.calls = []

    def __call__(self, round_num, news_date, current_strategy, prior_history, strategy_by_version,
                 seed=1, closed_book=False):
        self.calls.append({
            "round": round_num,
            "strategy": current_strategy.version,
            "history_rounds": [h.round for h in prior_history],
        })
        if round_num in self.failing_rounds:
            raise train_mod.RoundCreatorFailed(
                round_num, news_date, "sha",
                [{"seed": s, "error": f"no in-bounds grid (seed {s})"} for s in CREATOR_SEEDS],
            )
        next_strategy = current_strategy.model_copy(update={"version": f"v{round_num}"})
        train_mod.save_strategy(next_strategy, train_mod.STRATEGY_DIR)  # as the real round does
        e = 2 * round_num
        log_mod.append_entry({
            "round": round_num, "news_date": news_date.isoformat(), "status": "ok",
            "strategy_before": current_strategy.version, "strategy_after": next_strategy.version,
            "metrics": {"band_error_sum": e, "personas_in_band": 1, "signed_bias": 0.0},
            "changes": [], "next_round_outcome": None,
        })
        history = HistoryEntry(
            round=round_num, news_date=news_date.isoformat(), strategy_version=current_strategy.version,
            band_error_sum=e, personas_in_band=1, signed_bias=0.0, changes_summary="no change applied",
        )
        return history, next_strategy


def test_train_records_creator_failed_round_and_continues(tmp_path, monkeypatch, capsys):
    _redirect_outputs(tmp_path, monkeypatch)
    fake = FakeRunRound(failing_rounds=(3,))
    monkeypatch.setattr(train_mod, "run_round", fake)

    code = train_mod.train(TRAIN_DATES, commit=False)

    assert code == 0  # never crashes the run
    assert [c["round"] for c in fake.calls] == [1, 2, 3, 4, 5]
    # Round 4 runs on the strategy round 2 produced: round 3 changed nothing.
    assert fake.calls[3] == {"round": 4, "strategy": "v2", "history_rounds": [1, 2]}
    assert fake.calls[4]["history_rounds"] == [1, 2, 4]

    entries = {e["round"]: e for e in log_mod.read_entries()}
    failed = entries[3]
    assert failed["status"] == "creator_failed"
    assert failed["E"] is None
    assert failed["metrics"] is None
    assert failed["strategy_before"] == failed["strategy_after"] == "v2"
    assert "seed 3: no in-bounds grid (seed 3)" in failed["reason"]
    assert [a["seed"] for a in failed["creator_attempts"]] == [1, 2, 3]
    # Round 2's "next round outcome" is round 4's -- the failed round is skipped.
    assert entries[2]["next_round_outcome"]["round"] == 4

    md = (tmp_path / "improvement_log.md").read_text(encoding="utf-8")
    assert "creator_failed" in md
    assert "creator seed 2: no in-bounds grid (seed 2)" in md
    assert "creator_failed rounds (skipped, strategy unchanged): [3]" in capsys.readouterr().out


def test_resume_skips_a_recorded_creator_failed_round(tmp_path, monkeypatch):
    _redirect_outputs(tmp_path, monkeypatch)
    monkeypatch.setattr(train_mod, "run_round", FakeRunRound(failing_rounds=(3,)))
    train_mod.train(TRAIN_DATES[:5], commit=False)

    again = FakeRunRound(failing_rounds=())
    monkeypatch.setattr(train_mod, "run_round", again)
    assert train_mod.train(TRAIN_DATES, commit=False) == 0
    assert again.calls == []  # every round, the failed one included, is complete


def test_every_round_failing_still_finishes_cleanly_on_v0(tmp_path, monkeypatch):
    _redirect_outputs(tmp_path, monkeypatch)
    fake = FakeRunRound(failing_rounds=(1, 2, 3, 4, 5))
    monkeypatch.setattr(train_mod, "run_round", fake)

    assert train_mod.train(TRAIN_DATES, commit=False) == 0
    assert {c["strategy"] for c in fake.calls} == {"v0"}
    assert all(e["status"] == "creator_failed" for e in log_mod.read_entries())


# --- final ---------------------------------------------------------------------


def test_final_retries_seeds_then_stops_on_a_failing_day_without_substituting(tmp_path, monkeypatch):
    days = list(HELDOUT_DATES)
    created = []

    def create_puzzle(corpus, strategy, llm, puzzle_id, seed, traces_dir):
        created.append((corpus.news_date, seed))
        if corpus.news_date == days[0] and seed == 1:
            raise CreatorError("seed 1 unlucky")
        if corpus.news_date == days[1]:
            raise CreatorError(f"thin day (seed {seed})")
        return SimpleNamespace(
            plays=[], model_dump_json=lambda indent=None: json.dumps({"puzzle_id": puzzle_id}),
        ), None

    monkeypatch.setattr(final_mod, "FINAL_DIR", tmp_path / "final")
    monkeypatch.setattr(final_mod, "WEB_PUZZLES_DIR", tmp_path / "web")
    monkeypatch.setattr(final_mod, "ist_day_has_ended", lambda d: True)
    monkeypatch.setattr(final_mod, "latest_strategy", lambda: load_strategy())
    monkeypatch.setattr(final_mod, "GuardianClient", _FakeClient)
    monkeypatch.setattr(final_mod.corpus_mod, "build_day", lambda d, *a, **k: SimpleNamespace(news_date=d))
    monkeypatch.setattr(final_mod, "create_puzzle", create_puzzle)
    monkeypatch.setattr(final_mod, "play_all", lambda *a, **k: [])
    monkeypatch.setattr(final_mod, "check", lambda puzzle: [])

    with pytest.raises(final_mod.FinalDayFailed) as info:
        final_mod.run_final(days, allow_heldout=True)

    # Day 1 recovered on seed 2; day 2 failed seeds 1, 2, 3; day 3 never
    # attempted -- final stops rather than substituting another day.
    assert created == [(days[0], 1), (days[0], 2), (days[1], 1), (days[1], 2), (days[1], 3)]
    assert info.value.puzzle_id == "final-2"
    assert info.value.news_date == days[1]
    assert [a["seed"] for a in info.value.attempts] == [1, 2, 3]
    assert "without substituting another day" in str(info.value)
    assert isinstance(info.value, RuntimeError)  # run.py final reports it and exits 1
    assert (tmp_path / "final" / "final-1.json").exists()
    # The index lists what was built before the stop: final-1 only.
    index = json.loads((tmp_path / "web" / "index.json").read_text(encoding="utf-8"))
    assert [e["puzzle_id"] for e in index] == ["final-1"]
