"""Grid structural validation: run/word consistency, connectivity, answer rules."""
from __future__ import annotations

import re
from typing import Any

from engine.grid.numbering import SIZE, number_grid

WORDS = 8


def _field(word: Any, name: str):
    return getattr(word, name) if hasattr(word, name) else word[name]


def validate_grid(grid: list[str], words: list[Any]) -> list[str]:
    errors: list[str] = []

    if len(grid) != SIZE or any(len(row) != SIZE for row in grid):
        return [f"grid must be {SIZE} rows of {SIZE} characters"]
    for r, row in enumerate(grid):
        if not re.fullmatch(r"[A-Z#]+", row):
            errors.append(f"row {r + 1} contains characters outside A-Z and #")
    if errors:
        return errors

    numbered = number_grid(grid)
    runs = {w.id: (w.direction, w.row, w.col, w.answer) for w in numbered}
    listed = {
        _field(w, "id"): (
            _field(w, "direction"),
            _field(w, "row"),
            _field(w, "col"),
            _field(w, "answer"),
        )
        for w in words
    }

    for w in numbered:
        if len(w.answer) < 3:
            errors.append(
                f"{w.id}: run is only {len(w.answer)} letters ({w.answer!r}), minimum 3"
            )

    for k in runs.keys() | listed.keys():
        if runs.get(k) != listed.get(k):
            errors.append(f"{k}: grid has {runs.get(k)}, words has {listed.get(k)}")

    answers = [_field(w, "answer") for w in words]
    if len(words) != WORDS:
        errors.append(f"need exactly {WORDS} words, found {len(words)}")
    if len(set(answers)) != len(answers):
        errors.append("duplicate answer")
    for a in answers:
        if not re.fullmatch(r"[A-Z]+", a):
            errors.append(f"{a!r}: answer must be A-Z only")
        elif len(a) < 3:
            errors.append(f"{a!r}: answer shorter than 3 letters")

    cells = {(r, c) for r in range(SIZE) for c in range(SIZE) if grid[r][c] != "#"}
    if cells:
        seen: set[tuple[int, int]] = set()
        todo = [next(iter(cells))]
        while todo:
            r, c = todo.pop()
            if (r, c) in seen or (r, c) not in cells:
                continue
            seen.add((r, c))
            todo += [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
        if seen != cells:
            errors.append("words are not all connected")

    return errors
