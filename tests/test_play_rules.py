import json
from pathlib import Path

from tools.check_puzzle import check

FIXTURE = Path(__file__).parent / "fixtures" / "sample_puzzle.json"


def _base_puzzle() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _answers(puzzle: dict) -> dict:
    return {w["id"]: w["answer"] for w in puzzle["words"]}


def test_sports_fan_kept_playing_after_giving_up():
    puzzle = _base_puzzle()
    answers = _answers(puzzle)
    sports_play = next(p for p in puzzle["plays"] if p["persona"] == "sports_fan")
    sports_play["attempts"] = [
        {"word": "2D", "guess": ""},
        {"word": "5D", "guess": ""},
        {"word": "1D", "guess": ""},
        {"word": "3A", "guess": answers["3A"]},
    ]
    sports_play["gave_up"] = True
    sports_play["words_solved"] = 0

    errors = check(puzzle)
    assert any("kept playing after giving up" in e for e in errors)


def test_sports_fan_five_correct_then_three_misses_is_valid():
    puzzle = _base_puzzle()
    answers = _answers(puzzle)
    sports_play = next(p for p in puzzle["plays"] if p["persona"] == "sports_fan")
    word_ids = list(answers)
    correct_ids, miss_ids = word_ids[:5], word_ids[5:8]
    sports_play["attempts"] = [{"word": wid, "guess": answers[wid]} for wid in correct_ids] + [
        {"word": wid, "guess": ""} for wid in miss_ids
    ]
    sports_play["gave_up"] = True
    sports_play["words_solved"] = 5

    errors = check(puzzle)
    assert not any("sports_fan" in e for e in errors)
