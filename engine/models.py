"""Pydantic models mirroring the exact structure of sample_puzzle.json."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Direction = Literal["across", "down"]
Topic = Literal["sports", "entertainment", "current_affairs", "other"]
Persona = Literal["sports_fan", "entertainment_fan", "current_affairs_fan"]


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
    puzzle_id: str
    news_date: str
    grid: list[str] = Field(min_length=9, max_length=9)
    words: list[Word]
    plays: list[Play]
