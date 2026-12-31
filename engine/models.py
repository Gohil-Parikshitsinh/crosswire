"""Pydantic models mirroring the exact structure of sample_puzzle.json."""
from __future__ import annotations

from datetime import date as _date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Direction = Literal["across", "down"]
Topic = Literal["sports", "entertainment", "current_affairs", "other"]
Persona = Literal["sports_fan", "entertainment_fan", "current_affairs_fan"]

# puzzle_id is used to build trace/output file paths (e.g.
# outputs/traces/<puzzle_id>/...); restricting it to this charset rules out
# path traversal ("../", absolute paths, null bytes) at the model boundary,
# before it ever reaches a filesystem call.
_PUZZLE_ID_RE = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class Source(BaseModel):
    title: str
    url: str
    published_date: str


class Word(BaseModel):
    id: str
    direction: Direction
    row: int
    col: int
    answer: str
    clue: str
    topic: Topic
    source: Source


class Attempt(BaseModel):
    word: str
    guess: str


class Play(BaseModel):
    persona: Persona
    attempts: list[Attempt]
    gave_up: bool
    words_solved: int


class Puzzle(BaseModel):
    puzzle_id: str = Field(min_length=1, max_length=100, pattern=_PUZZLE_ID_RE)
    news_date: str
    grid: list[str] = Field(min_length=9, max_length=9)
    words: list[Word]
    plays: list[Play]

    @field_validator("news_date")
    @classmethod
    def _news_date_is_iso_calendar_date(cls, v: str) -> str:
        try:
            _date.fromisoformat(v)
        except ValueError as exc:
            raise ValueError(f"news_date must be a valid YYYY-MM-DD date, got {v!r}") from exc
        return v
