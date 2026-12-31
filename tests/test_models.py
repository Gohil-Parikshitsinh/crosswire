"""puzzle_id and news_date are interpolated into trace/output file paths
(see engine/player/player.py and engine/creator/creator.py): the model
boundary must reject anything that isn't a safe path component before it
ever reaches a filesystem call, no matter where a Puzzle is constructed."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from engine.models import Puzzle

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_puzzle.json"


def _base_puzzle_dict() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_valid_puzzle_id_and_news_date_are_accepted():
    Puzzle.model_validate(_base_puzzle_dict())


@pytest.mark.parametrize(
    "bad_id",
    [
        "../../etc/passwd",
        "../secret",
        "a/b",
        "a\\b",
        "",
        "UPPER-CASE",
        "with space",
        "trailing-",
        "-leading",
        "a..b",
        "a.json",
        "\x00nullbyte",
    ],
)
def test_path_unsafe_puzzle_id_is_rejected(bad_id):
    data = _base_puzzle_dict()
    data["puzzle_id"] = bad_id
    with pytest.raises(ValidationError):
        Puzzle.model_validate(data)


@pytest.mark.parametrize("good_id", ["2026-12-30", "final-1", "a", "test-1", "a1-b2-c3"])
def test_path_safe_puzzle_ids_are_accepted(good_id):
    data = _base_puzzle_dict()
    data["puzzle_id"] = good_id
    Puzzle.model_validate(data)


@pytest.mark.parametrize(
    "bad_date",
    [
        "2026-13-40",      # not a real calendar date
        "../../etc/passwd",
        "2026/12/30",
        "not-a-date",
        "",
        "2026-02-30",      # February has no 30th
    ],
)
def test_malformed_news_date_is_rejected(bad_date):
    data = _base_puzzle_dict()
    data["news_date"] = bad_date
    with pytest.raises(ValidationError):
        Puzzle.model_validate(data)
