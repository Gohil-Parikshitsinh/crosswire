"""Round metrics: turns a puzzle's plays (plus the creator's trace, for each
word's visibility group) into the numbers the reflection/controller steps
reason over. Pure code -- no LLM calls here.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.models import Play, Puzzle
from engine.player.personas import PERSONA_ORDER

BAND_LOW = 5
BAND_HIGH = 6


def band_error(words_solved: int) -> int:
    """e_p = max(0, 5 - s_p) + max(0, s_p - 6): 0 inside the target band
    [5, 6], growing by 1 per word outside it on either side."""
    return max(0, BAND_LOW - words_solved) + max(0, words_solved - BAND_HIGH)


def in_band(words_solved: int) -> bool:
    return BAND_LOW <= words_solved <= BAND_HIGH


@dataclass(frozen=True)
class PersonaMetrics:
    persona: str
    words_solved: int
    band_error: int
    gave_up: bool
    attempts: int
    in_band: bool
    solve_rate_by_group: dict[str, float]
    solve_rate_by_topic: dict[str, float]

    def to_dict(self) -> dict:
        return {
            "persona": self.persona,
            "words_solved": self.words_solved,
            "band_error": self.band_error,
            "gave_up": self.gave_up,
            "attempts": self.attempts,
            "in_band": self.in_band,
            "solve_rate_by_group": self.solve_rate_by_group,
            "solve_rate_by_topic": self.solve_rate_by_topic,
        }


@dataclass(frozen=True)
class RoundMetrics:
    puzzle_id: str
    personas: dict[str, PersonaMetrics]
    band_error_sum: int
    personas_in_band: int
    signed_bias: float
    target_composition: dict[str, int] = field(default_factory=dict)
    realized_composition: dict[str, int] = field(default_factory=dict)
    closed_book_leakage: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "puzzle_id": self.puzzle_id,
            "personas": {p: m.to_dict() for p, m in self.personas.items()},
            "band_error_sum": self.band_error_sum,
            "personas_in_band": self.personas_in_band,
            "signed_bias": self.signed_bias,
            "target_composition": self.target_composition,
            "realized_composition": self.realized_composition,
            "closed_book_leakage": self.closed_book_leakage,
        }


def _words_by_id(words_meta: list[dict]) -> dict[str, dict]:
    return {w["id"]: w for w in words_meta}


def _rate_by_key(play: Play, words_meta: list[dict], key: str) -> dict[str, float]:
    """Fraction of the words in each group/topic (key="group" or "topic")
    that this persona solved, out of every placed word in that group/topic
    (not just the ones it attempted -- a word never reached counts as
    unsolved, which is the point: it shows what a give-up streak cost)."""
    by_id = _words_by_id(words_meta)
    totals: dict[str, int] = {}
    solved: dict[str, int] = {}
    for w in words_meta:
        bucket = w[key]
        totals[bucket] = totals.get(bucket, 0) + 1
    correct_ids = {a.word for a in play.attempts if a.word in by_id and a.guess == by_id[a.word]["answer"]}
    for word_id in correct_ids:
        bucket = by_id[word_id][key]
        solved[bucket] = solved.get(bucket, 0) + 1
    return {bucket: solved.get(bucket, 0) / total for bucket, total in totals.items()}


def persona_metrics(play: Play, words_meta: list[dict]) -> PersonaMetrics:
    s = play.words_solved
    return PersonaMetrics(
        persona=play.persona,
        words_solved=s,
        band_error=band_error(s),
        gave_up=play.gave_up,
        attempts=len(play.attempts),
        in_band=in_band(s),
        solve_rate_by_group=_rate_by_key(play, words_meta, "group"),
        solve_rate_by_topic=_rate_by_key(play, words_meta, "topic"),
    )


def closed_book_leakage(closed_book_plays: dict[str, Play], words_meta: list[dict]) -> dict[str, list[str]]:
    """{word_id: [persona, ...]} for every word at least one persona solved
    with no news context at all -- i.e. from the model's own memory rather
    than from reading the puzzle's source articles."""
    by_id = _words_by_id(words_meta)
    leakage: dict[str, list[str]] = {}
    for persona in PERSONA_ORDER:
        play = closed_book_plays.get(persona)
        if play is None:
            continue
        for a in play.attempts:
            if a.word in by_id and a.guess == by_id[a.word]["answer"]:
                leakage.setdefault(a.word, []).append(persona)
    return leakage


def compute_round_metrics(
    puzzle: Puzzle,
    words_meta: list[dict],
    closed_book_plays: dict[str, Play] | None = None,
    target_composition: dict[str, int] | None = None,
    realized_composition: dict[str, int] | None = None,
) -> RoundMetrics:
    """words_meta: the creator trace's placed_words (each with id/answer/
    group/topic) -- the only place a word's visibility group is recorded.
    target/realized_composition: the creator trace's own record of what
    the strategy asked for vs. what this round's pool could actually
    support (see engine/creator/select.py) -- they differ only when the
    fallback ladder had to relax the composition."""
    plays_by_persona = {p.persona: p for p in puzzle.plays}
    personas = {
        persona: persona_metrics(plays_by_persona[persona], words_meta)
        for persona in PERSONA_ORDER
        if persona in plays_by_persona
    }
    band_error_sum = sum(m.band_error for m in personas.values())
    personas_in_band = sum(1 for m in personas.values() if m.in_band)
    mean_solved = sum(m.words_solved for m in personas.values()) / len(personas) if personas else 0.0
    signed_bias = mean_solved - 5.5

    leakage = closed_book_leakage(closed_book_plays, words_meta) if closed_book_plays else {}

    return RoundMetrics(
        puzzle_id=puzzle.puzzle_id,
        personas=personas,
        band_error_sum=band_error_sum,
        personas_in_band=personas_in_band,
        signed_bias=signed_bias,
        target_composition=target_composition or {},
        realized_composition=realized_composition or {},
        closed_book_leakage=leakage,
    )
