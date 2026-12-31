from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from engine.models import Attempt, Play, Puzzle
from engine.news.models import DayCorpus

from . import crossings, ordering
from .context import build_context
from .guess import guess_word
from .pattern import render_pattern
from .personas import PERSONA_ORDER, miss_limit_for
from .prompts import get_prompt_version

_EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()

DEFAULT_TRACES_DIR = Path("outputs") / "traces"


@dataclass
class PlayTrace:
    persona: str
    puzzle_id: str
    closed_book: bool
    prompt_version: str
    context_sha256: str
    context_token_estimate: int
    visible_body_words: int
    triage_scores: dict[str, int]
    order: list[str]
    attempts: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "persona": self.persona,
            "puzzle_id": self.puzzle_id,
            "closed_book": self.closed_book,
            "prompt_version": self.prompt_version,
            "context_sha256": self.context_sha256,
            "context_token_estimate": self.context_token_estimate,
            "visible_body_words": self.visible_body_words,
            "triage_scores": self.triage_scores,
            "order": self.order,
            "attempts": self.attempts,
        }


def _build_persona_context(corpus: DayCorpus, persona: str, closed_book: bool):
    if closed_book:
        return "", _EMPTY_SHA256, 0, 0
    ctx = build_context(corpus, persona)
    return ctx.text, ctx.context_sha256, ctx.token_estimate, ctx.visible_body_words


def play(
    puzzle: Puzzle,
    corpus: DayCorpus,
    persona: str,
    llm: Callable | None = None,
    closed_book: bool = False,
    seed: int = 0,
) -> tuple[Play, PlayTrace]:
    """Play one persona through the whole puzzle: a fixed solver with no
    memory between puzzles, no persona-to-persona leakage, and no access
    to answers or the creator's source fields. Each word is attempted at
    most once; attempts stop the instant the persona's miss streak hits
    its limit."""
    if not puzzle.words:
        raise ValueError("puzzle.words is empty; nothing to play")
    miss_limit = miss_limit_for(persona)
    prompt_version = get_prompt_version()

    context_text, context_sha256, token_estimate, visible_body_words = _build_persona_context(
        corpus, persona, closed_book
    )

    triage_scores = ordering.triage_clues(
        puzzle, persona, context_text, prompt_version, llm=llm, seed=seed
    )

    cell_index = crossings.build_cell_index(puzzle)
    words_by_id = {w.id: w for w in puzzle.words}
    remaining = [w.id for w in puzzle.words]
    solved: dict[str, str] = {}
    attempts: list[Attempt] = []
    attempt_traces: list[dict] = []
    order: list[str] = []
    streak = 0

    while remaining and streak < miss_limit:
        next_id = ordering.choose_next_word(puzzle, remaining, solved, triage_scores, cell_index)
        remaining.remove(next_id)
        order.append(next_id)

        word = words_by_id[next_id]
        length = len(word.answer)
        known = crossings.known_letters(puzzle, next_id, solved, cell_index)
        pattern_str = render_pattern(length, known)

        result = guess_word(
            clue=word.clue,
            length=length,
            known_letters=known,
            context_text=context_text,
            pattern_str=pattern_str,
            prompt_version=prompt_version,
            llm=llm,
            seed=seed,
            closed_book=closed_book,
        )

        correct = result.guess == word.answer
        if correct:
            solved[next_id] = word.answer
            streak = 0
        else:
            streak += 1

        attempts.append(Attempt(word=next_id, guess=result.guess))
        attempt_traces.append(
            {
                "word": next_id,
                "clue": word.clue,
                "pattern": pattern_str,
                "candidates_tried": result.candidates_tried,
                "rejections": result.rejections,
                "guess": result.guess,
                "correct": correct,
                "streak_after": streak,
                "llm_error": result.llm_error,
            }
        )

    gave_up = streak >= miss_limit
    play_obj = Play(
        persona=persona,
        attempts=attempts,
        gave_up=gave_up,
        words_solved=len(solved),
    )
    trace = PlayTrace(
        persona=persona,
        puzzle_id=puzzle.puzzle_id,
        closed_book=closed_book,
        prompt_version=prompt_version,
        context_sha256=context_sha256,
        context_token_estimate=token_estimate,
        visible_body_words=visible_body_words,
        triage_scores=triage_scores,
        order=order,
        attempts=attempt_traces,
    )
    return play_obj, trace


def _save_trace(traces_dir: Path, persona: str, trace: PlayTrace) -> Path:
    traces_dir.mkdir(parents=True, exist_ok=True)
    path = traces_dir / f"{persona}.json"
    path.write_text(json.dumps(trace.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def play_all(
    puzzle: Puzzle,
    corpus: DayCorpus,
    llm: Callable | None = None,
    closed_book: bool = False,
    seed: int = 0,
    traces_dir: Path | None = None,
) -> list[tuple[Play, PlayTrace]]:
    """Play all three personas and save each one's trace to
    outputs/traces/<puzzle_id>/<persona>.json."""
    base_dir = traces_dir if traces_dir is not None else DEFAULT_TRACES_DIR / puzzle.puzzle_id
    results = []
    for persona in PERSONA_ORDER:
        play_obj, trace = play(puzzle, corpus, persona, llm=llm, closed_book=closed_book, seed=seed)
        _save_trace(base_dir, persona, trace)
        results.append((play_obj, trace))
    return results
