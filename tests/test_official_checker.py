import json
from pathlib import Path

from tools.check_puzzle import check

FIXTURE = Path(__file__).parent / "fixtures" / "sample_puzzle.json"


def test_official_sample_passes():
    puzzle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert check(puzzle) == []
