from __future__ import annotations

from engine.models import Puzzle

Cell = tuple[int, int]
# cell -> {direction: (word_id, 1-indexed position within that word)}
CellIndex = dict[Cell, dict[str, tuple[str, int]]]


def _cell_for(word, i: int) -> Cell:
    if word.direction == "across":
        return (word.row, word.col + i)
    return (word.row + i, word.col)


def build_cell_index(puzzle: Puzzle) -> CellIndex:
    index: CellIndex = {}
    for w in puzzle.words:
        for i in range(len(w.answer)):
            cell = _cell_for(w, i)
            index.setdefault(cell, {})[w.direction] = (w.id, i + 1)
    return index


def known_letters(
    puzzle: Puzzle,
    word_id: str,
    solved: dict[str, str],
    cell_index: CellIndex | None = None,
) -> dict[int, str]:
    """Return {1-indexed position: letter} for word_id, derived only from
    crossing words present in `solved` ({word_id: answer}). Callers must
    pass only the current persona's own solved words -- never another
    persona's -- so no cross-persona knowledge can leak."""
    words = {w.id: w for w in puzzle.words}
    word = words[word_id]
    if cell_index is None:
        cell_index = build_cell_index(puzzle)
    cross_direction = "down" if word.direction == "across" else "across"

    letters: dict[int, str] = {}
    for i in range(len(word.answer)):
        cell = _cell_for(word, i)
        entry = cell_index.get(cell, {}).get(cross_direction)
        if entry is None:
            continue
        cross_id, cross_pos = entry
        cross_answer = solved.get(cross_id)
        if cross_answer is not None and cross_pos - 1 < len(cross_answer):
            letters[i + 1] = cross_answer[cross_pos - 1]
    return letters


def count_known_crossings(
    puzzle: Puzzle,
    word_id: str,
    solved: dict[str, str],
    cell_index: CellIndex | None = None,
) -> int:
    return len(known_letters(puzzle, word_id, solved, cell_index))
