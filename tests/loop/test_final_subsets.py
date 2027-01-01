"""`final` on a subset of the held-out days: final-N is always the N-th
held-out date, days can be built across separate runs, the web index
accumulates, and every final puzzle must come from one strategy. The
creator and player are faked (no LLM, no network)."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from engine.creator.strategy import load_strategy
from engine.loop import final as final_mod
from engine.news.config import HELDOUT_DATES


class _FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def fake_final(tmp_path, monkeypatch):
    state = {"version": "v5", "created": []}

    def create_puzzle(corpus, strategy, llm, puzzle_id, seed, traces_dir):
        state["created"].append((puzzle_id, corpus.news_date))
        payload = {"puzzle_id": puzzle_id, "news_date": corpus.news_date.isoformat()}
        return SimpleNamespace(plays=[], model_dump_json=lambda indent=None: json.dumps(payload)), None

    monkeypatch.setattr(final_mod, "FINAL_DIR", tmp_path / "final")
    monkeypatch.setattr(final_mod, "WEB_PUZZLES_DIR", tmp_path / "web")
    monkeypatch.setattr(final_mod, "ist_day_has_ended", lambda d: True)
    monkeypatch.setattr(
        final_mod, "latest_strategy", lambda: load_strategy().model_copy(update={"version": state["version"]})
    )
    monkeypatch.setattr(final_mod, "GuardianClient", _FakeClient)
    monkeypatch.setattr(final_mod.corpus_mod, "build_day", lambda d, *a, **k: SimpleNamespace(news_date=d))
    monkeypatch.setattr(final_mod, "create_puzzle", create_puzzle)
    monkeypatch.setattr(final_mod, "play_all", lambda *a, **k: [])
    monkeypatch.setattr(final_mod, "check", lambda puzzle: [])
    state["web"] = tmp_path / "web"
    return state


def _index(state):
    return json.loads((state["web"] / "index.json").read_text(encoding="utf-8"))


def test_final_n_is_the_nth_heldout_date():
    assert [final_mod.final_puzzle_id(d) for d in HELDOUT_DATES] == ["final-1", "final-2", "final-3"]
    assert final_mod.final_puzzle_id(date(2027, 1, 2)) == "final-3"


def test_saturday_then_sunday_assembles_final_1_to_3(fake_final):
    d1, d2, d3 = HELDOUT_DATES
    final_mod.run_final([d2, d1], allow_heldout=True)  # order given doesn't matter
    assert fake_final["created"] == [("final-1", d1), ("final-2", d2)]
    assert [e["puzzle_id"] for e in _index(fake_final)] == ["final-1", "final-2"]
    status = final_mod.final_status()
    assert status["missing"] == ["final-3 (2027-01-02)"]

    final_mod.run_final([d3], allow_heldout=True)
    assert fake_final["created"][-1] == ("final-3", d3)
    index = _index(fake_final)
    assert [(e["puzzle_id"], e["news_date"]) for e in index] == [
        ("final-1", d1.isoformat()), ("final-2", d2.isoformat()), ("final-3", d3.isoformat()),
    ]
    assert final_mod.final_status()["missing"] == []
    manifest = final_mod.load_manifest()
    assert {e["strategy_version"] for e in manifest.values()} == {"v5"}


def test_final_refuses_to_mix_strategies_across_runs(fake_final):
    final_mod.run_final([HELDOUT_DATES[0]], allow_heldout=True)
    fake_final["version"] = "v6"
    with pytest.raises(ValueError, match="one strategy"):
        final_mod.run_final([HELDOUT_DATES[2]], allow_heldout=True)
    # Rebuilding the already-built day with the new strategy is allowed.
    final_mod.run_final([HELDOUT_DATES[0]], allow_heldout=True)
    assert final_mod.load_manifest()["final-1"]["strategy_version"] == "v6"


@pytest.mark.parametrize(
    "dates",
    [
        [date(2026, 12, 30)],  # spare, not held-out
        [date(2026, 12, 28)],  # training
        [HELDOUT_DATES[0], HELDOUT_DATES[0]],
        [],
    ],
)
def test_final_rejects_bad_date_sets(fake_final, dates):
    with pytest.raises(ValueError):
        final_mod.run_final(dates, allow_heldout=True)
    assert fake_final["created"] == []


def test_final_still_needs_allow_heldout_and_an_ended_ist_day(fake_final, monkeypatch):
    with pytest.raises(ValueError, match="--allow-heldout"):
        final_mod.run_final([HELDOUT_DATES[0]])
    monkeypatch.setattr(final_mod, "ist_day_has_ended", lambda d: d != HELDOUT_DATES[2])
    with pytest.raises(ValueError, match="has not ended"):
        final_mod.run_final([HELDOUT_DATES[2]], allow_heldout=True)
    assert fake_final["created"] == []
