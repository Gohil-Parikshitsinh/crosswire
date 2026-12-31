"""Diagnosis: pure-code per-word and per-persona breakdowns of one round's
plays. No LLM call -- this is the material the reflection step reasons
over, built entirely from play logs (word id, guess, correct, order) and
the creator's own trace (word group/topic/clue). Never touches player
prompts, code or ordering rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.models import Play, Puzzle
from engine.player.personas import PERSONA_ORDER


@dataclass(frozen=True)
class WordDiagnosis:
    word_id: str
    answer: str
    group: str
    topic: str
    clue: str
    solved_by: list[str]
    missed_by: list[str]
    never_reached_by: list[str]
    closed_book_solved_by: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "word_id": self.word_id,
            "answer": self.answer,
            "group": self.group,
            "topic": self.topic,
            "clue": self.clue,
            "solved_by": self.solved_by,
            "missed_by": self.missed_by,
            "never_reached_by": self.never_reached_by,
            "closed_book_solved_by": self.closed_book_solved_by,
        }


@dataclass(frozen=True)
class PersonaDiagnosis:
    persona: str
    gave_up: bool
    give_up_streak_words: list[str]
    give_up_streak_groups: list[str]
    missed_groups: list[str]

    def to_dict(self) -> dict:
        return {
            "persona": self.persona,
            "gave_up": self.gave_up,
            "give_up_streak_words": self.give_up_streak_words,
            "give_up_streak_groups": self.give_up_streak_groups,
            "missed_groups": self.missed_groups,
        }


@dataclass(frozen=True)
class RoundDiagnosis:
    words: list[WordDiagnosis]
    personas: dict[str, PersonaDiagnosis]

    def to_dict(self) -> dict:
        return {
            "words": [w.to_dict() for w in self.words],
            "personas": {p: d.to_dict() for p, d in self.personas.items()},
        }


def _words_by_id(words_meta: list[dict]) -> dict[str, dict]:
    return {w["id"]: w for w in words_meta}


def _give_up_streak(play: Play, by_id: dict[str, dict]) -> list[str]:
    """The trailing run of consecutive misses that ended the play, in
    attempt order. Empty unless the play actually gave up."""
    if not play.gave_up:
        return []
    streak: list[str] = []
    for a in reversed(play.attempts):
        word = by_id.get(a.word)
        correct = word is not None and a.guess == word["answer"]
        if correct:
            break
        streak.append(a.word)
    return list(reversed(streak))


def diagnose_word(word_meta: dict, plays_by_persona: dict[str, Play], closed_book_plays: dict[str, Play] | None) -> WordDiagnosis:
    word_id = word_meta["id"]
    solved_by, missed_by, never_reached_by = [], [], []
    for persona in PERSONA_ORDER:
        play = plays_by_persona.get(persona)
        if play is None:
            continue
        attempt = next((a for a in play.attempts if a.word == word_id), None)
        if attempt is None:
            never_reached_by.append(persona)
        elif attempt.guess == word_meta["answer"]:
            solved_by.append(persona)
        else:
            missed_by.append(persona)

    closed_book_solved_by = []
    if closed_book_plays:
        for persona in PERSONA_ORDER:
            play = closed_book_plays.get(persona)
            if play is None:
                continue
            attempt = next((a for a in play.attempts if a.word == word_id), None)
            if attempt is not None and attempt.guess == word_meta["answer"]:
                closed_book_solved_by.append(persona)

    return WordDiagnosis(
        word_id=word_id,
        answer=word_meta["answer"],
        group=word_meta["group"],
        topic=word_meta["topic"],
        clue=word_meta.get("clue", ""),
        solved_by=solved_by,
        missed_by=missed_by,
        never_reached_by=never_reached_by,
        closed_book_solved_by=closed_book_solved_by,
    )


def diagnose_persona(play: Play, by_id: dict[str, dict]) -> PersonaDiagnosis:
    streak_words = _give_up_streak(play, by_id)
    streak_groups = sorted({by_id[w]["group"] for w in streak_words if w in by_id})
    missed_groups = sorted(
        {by_id[a.word]["group"] for a in play.attempts if a.word in by_id and a.guess != by_id[a.word]["answer"]}
    )
    return PersonaDiagnosis(
        persona=play.persona,
        gave_up=play.gave_up,
        give_up_streak_words=streak_words,
        give_up_streak_groups=streak_groups,
        missed_groups=missed_groups,
    )


def diagnose_round(
    puzzle: Puzzle,
    words_meta: list[dict],
    closed_book_plays: dict[str, Play] | None = None,
) -> RoundDiagnosis:
    """words_meta: the creator trace's placed_words (id/answer/group/topic),
    with each word's clue merged in from puzzle.words."""
    clue_by_id = {w.id: w.clue for w in puzzle.words}
    enriched = [dict(w, clue=clue_by_id.get(w["id"], "")) for w in words_meta]
    by_id = _words_by_id(enriched)
    plays_by_persona = {p.persona: p for p in puzzle.plays}

    words = [diagnose_word(w, plays_by_persona, closed_book_plays) for w in enriched]
    personas = {
        persona: diagnose_persona(plays_by_persona[persona], by_id)
        for persona in PERSONA_ORDER
        if persona in plays_by_persona
    }
    return RoundDiagnosis(words=words, personas=personas)
