from engine.grid.validator import validate_grid


def _pad(rows: list[str]) -> list[str]:
    rows = rows + ["#########"] * (9 - len(rows))
    assert all(len(r) == 9 for r in rows)
    assert len(rows) == 9
    return rows


def test_rejects_parallel_touching_words():
    grid = _pad(["AAA######", "BBB######"])
    words = [
        {"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "AAA"},
        {"id": "4A", "direction": "across", "row": 2, "col": 1, "answer": "BBB"},
    ]
    errors = validate_grid(grid, words)
    assert errors


def test_rejects_end_to_end_touching_words():
    grid = _pad(["AAABBB###"])
    words = [
        {"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "AAA"},
        {"id": "2A", "direction": "across", "row": 1, "col": 4, "answer": "BBB"},
    ]
    errors = validate_grid(grid, words)
    assert errors
    assert any("1A" in e for e in errors)


def test_rejects_disconnected_word():
    grid = _pad(["AAA######"] + ["#########"] * 7 + ["######BBB"])
    words = [
        {"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "AAA"},
        {"id": "2A", "direction": "across", "row": 9, "col": 7, "answer": "BBB"},
    ]
    errors = validate_grid(grid, words)
    assert any("not all connected" in e for e in errors)


def test_rejects_two_letter_run():
    grid = _pad(["ABC######", "D########"])
    words = [
        {"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "ABC"},
        {"id": "1D", "direction": "down", "row": 1, "col": 1, "answer": "AD"},
    ]
    errors = validate_grid(grid, words)
    assert any("2 letters" in e for e in errors)


def test_rejects_non_a_to_z_characters():
    grid = _pad(["abc######"])
    words = [{"id": "1A", "direction": "across", "row": 1, "col": 1, "answer": "abc"}]
    errors = validate_grid(grid, words)
    assert errors
    assert any("A-Z" in e for e in errors)


def test_accepts_valid_sample_grid():
    import json
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "sample_puzzle.json"
    puzzle = json.loads(fixture.read_text(encoding="utf-8"))
    errors = validate_grid(puzzle["grid"], puzzle["words"])
    assert errors == []
