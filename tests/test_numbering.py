import json
from pathlib import Path

from engine.grid.numbering import GridWord, number_grid

FIXTURE = Path(__file__).parent / "fixtures" / "sample_puzzle.json"

EXPECTED = {
    GridWord("1D", "down", 1, 1, "TRAILER"),
    GridWord("2D", "down", 1, 7, "WICKET"),
    GridWord("3A", "across", 3, 1, "ALBUM"),
    GridWord("4D", "down", 3, 3, "BUDGET"),
    GridWord("5D", "down", 3, 5, "MEDAL"),
    GridWord("6D", "down", 4, 9, "MERGER"),
    GridWord("7A", "across", 6, 5, "ACTOR"),
    GridWord("8A", "across", 9, 4, "SINGER"),
}


def test_numbering_matches_sample_exactly():
    puzzle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = set(number_grid(puzzle["grid"]))
    assert result == EXPECTED


def test_numbering_shares_number_for_across_and_down_start():
    grid = [
        "AB#######",
        "C########",
    ] + ["#########"] * 7
    result = number_grid(grid)
    ids = {w.id for w in result}
    assert "1A" in ids and "1D" in ids
    by_id = {w.id: w for w in result}
    assert by_id["1A"] == GridWord("1A", "across", 1, 1, "AB")
    assert by_id["1D"] == GridWord("1D", "down", 1, 1, "AC")
