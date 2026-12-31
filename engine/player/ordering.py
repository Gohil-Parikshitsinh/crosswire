from __future__ import annotations

from typing import Callable

from engine.models import Puzzle

from . import crossings
from .llm_utils import resolve_llm
from .prompts import get_sections

TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "ratings": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 3},
        }
    },
    "required": ["ratings"],
}


def _build_triage_prompt(context_text: str, clues: list[tuple[str, str, int]]) -> tuple[str, str]:
    sections = get_sections()
    clue_lines = "\n".join(f"- {wid} (length {length}): {clue}" for wid, clue, length in clues)
    system = sections["triage.system"]
    user = sections["triage.user"].format(context=context_text, clues=clue_lines)
    return system, user


def triage_clues(
    puzzle: Puzzle,
    persona: str,
    context_text: str,
    prompt_version: str,
    llm: Callable | None = None,
    seed: int = 0,
) -> dict[str, int]:
    """One LLM call rating every clue's answerability (0-3) from context.
    Never asks for or passes answers. Returns {word_id: score}; missing or
    malformed entries default to 0."""
    llm = resolve_llm(llm)
    clues = [(w.id, w.clue, len(w.answer)) for w in puzzle.words]
    system, user = _build_triage_prompt(context_text, clues)

    scores: dict[str, int] = {w.id: 0 for w in puzzle.words}
    try:
        result = llm(
            role="player",
            system=system,
            user=user,
            schema=TRIAGE_SCHEMA,
            seed=seed,
            prompt_version=prompt_version,
        )
        data = getattr(result, "data", None)
    except Exception:
        data = None

    if isinstance(data, dict):
        ratings = data.get("ratings")
        if isinstance(ratings, dict):
            for word_id, raw_score in ratings.items():
                if word_id not in scores:
                    continue
                try:
                    score = int(raw_score)
                except (TypeError, ValueError):
                    continue
                scores[word_id] = max(0, min(3, score))
    return scores


def choose_next_word(
    puzzle: Puzzle,
    remaining_ids: list[str],
    solved: dict[str, str],
    triage_scores: dict[str, int],
    cell_index: crossings.CellIndex | None = None,
) -> str:
    """Pick the next word to attempt from `remaining_ids`: most known
    crossing letters first, then highest triage score, then shorter
    length, then id -- each a tie-break for the one before it."""
    words = {w.id: w for w in puzzle.words}
    if cell_index is None:
        cell_index = crossings.build_cell_index(puzzle)

    def sort_key(word_id: str) -> tuple[int, int, int, str]:
        n_known = crossings.count_known_crossings(puzzle, word_id, solved, cell_index)
        score = triage_scores.get(word_id, 0)
        length = len(words[word_id].answer)
        return (-n_known, -score, length, word_id)

    return min(remaining_ids, key=sort_key)
