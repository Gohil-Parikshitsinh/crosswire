from __future__ import annotations

from engine.models import Puzzle

from . import crossings


def render_pattern(length: int, known: dict[int, str]) -> str:
    """e.g. "Length 6. Pattern: W _ C _ E _ . Known: letter 1 = W, letter 3 = C, letter 5 = E"
    Letters must come only from words the current persona solved itself."""
    cells = " ".join(known.get(i + 1, "_") for i in range(length))
    if known:
        known_str = ", ".join(f"letter {pos} = {known[pos]}" for pos in sorted(known))
    else:
        known_str = "none"
    return f"Length {length}. Pattern: {cells} . Known: {known_str}"


def pattern_for_word(
    puzzle: Puzzle,
    word_id: str,
    solved: dict[str, str],
    cell_index: crossings.CellIndex | None = None,
) -> str:
    words = {w.id: w for w in puzzle.words}
    length = len(words[word_id].answer)
    known = crossings.known_letters(puzzle, word_id, solved, cell_index)
    return render_pattern(length, known)
