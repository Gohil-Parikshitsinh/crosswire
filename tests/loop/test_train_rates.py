from __future__ import annotations

import json

from engine.loop import train as train_mod


def _write_round(base, n, answer):
    d = base / f"round-{n}"
    d.mkdir(parents=True)
    words = [{"group": "headline", "answer": answer, "solved_by": ["sports_fan"], "missed_by": []}]
    (d / "diagnosis.json").write_text(json.dumps({"words": words}), encoding="utf-8")


def test_allocator_rates_come_only_from_the_current_runs_prior_rounds(tmp_path, monkeypatch):
    rounds = tmp_path / "outputs" / "rounds"
    old_run = tmp_path / "outputs" / "runs" / "run-1" / "rounds"
    _write_round(rounds, 1, "CURRENT1")
    _write_round(rounds, 2, "CURRENT2")
    _write_round(rounds, 3, "FUTURE")  # not yet "prior" for round 3
    _write_round(old_run, 1, "OLDRUN")  # a previous run: must never be pooled
    monkeypatch.setattr(train_mod, "ROUNDS_DIR", rounds)

    words = train_mod._load_prior_rounds_words(3)

    answers = [w["answer"] for round_words in words for w in round_words]
    assert answers == ["CURRENT1", "CURRENT2"]
