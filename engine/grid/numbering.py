"""Grid numbering: scan rows top to bottom, cells left to right.

A cell gets the next number if it starts an across word (2+ letters) or a
down word (2+ letters); if it starts both, the number is shared between
the two entries.
"""
from __future__ import annotations

from dataclasses import dataclass

SIZE = 9


@dataclass(frozen=True)
class GridWord:
    id: str
    direction: str
    row: int
    col: int
    answer: str


def _at(grid: list[str], r: int, c: int) -> str:
    if 0 <= r < len(grid) and 0 <= c < len(grid[0]):
        return grid[r][c]
    return "#"


def number_grid(grid: list[str]) -> list[GridWord]:
    words: list[GridWord] = []
    n = 0
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    for r in range(rows):
        for c in range(cols):
            if _at(grid, r, c) == "#":
                continue
            starts = []
            for direction, dr, dc in (("across", 0, 1), ("down", 1, 0)):
                if _at(grid, r - dr, c - dc) == "#" and _at(grid, r + dr, c + dc) != "#":
                    word, y, x = "", r, c
                    while _at(grid, y, x) != "#":
                        word += _at(grid, y, x)
                        y += dr
                        x += dc
                    starts.append((direction, word))
            if starts:
                n += 1
                for direction, word in starts:
                    letter = "A" if direction == "across" else "D"
                    words.append(GridWord(f"{n}{letter}", direction, r + 1, c + 1, word))
    return words
