"""Creator strategy: the tunable knobs that shape one day's puzzle.

Loaded from a JSON file (default strategy/strategy_v0.json) and validated
with pydantic, each knob bounded so a bad config fails fast instead of
producing a broken puzzle.
"""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

# The five visibility-class groups a candidate can fall into, matching the
# composition's keys and the Candidate.topic strings passed to solve_grid's
# topic_limits (see engine/creator/select.py and engine/creator/grounding.py).
GROUP_KEYS: tuple[str, ...] = (
    "headline",
    "body_sports",
    "body_entertainment",
    "body_current_affairs",
    "stretch",
)

TARGET_WORDS = 8

# Hard per-group bounds on every composition: the one the allocator picks
# AND the one the creator actually places (its fill-in step may relax the
# target only to another composition inside these bounds, never outside).
# Every persona keeps at least one word from its own topic's body (without
# it, a purely expected-band-error search drifts toward all-headline
# puzzles and starves each fan of the content it is best at -- run 2
# showed exactly that), headline stays in 3..5 and stretch (solved by
# almost nobody) in 0..1. Sum is always TARGET_WORDS.
COMPOSITION_BOUNDS: dict[str, tuple[int, int]] = {
    "headline": (3, 5),
    "body_sports": (1, TARGET_WORDS),
    "body_entertainment": (1, TARGET_WORDS),
    "body_current_affairs": (1, TARGET_WORDS),
    "stretch": (0, 1),
}


BODY_GROUPS: tuple[str, ...] = ("body_sports", "body_entertainment", "body_current_affairs")


def bounds_with_relaxed_floors(
    relaxed_groups: list[str] | tuple[str, ...], bounds: dict[str, tuple[int, int]] = COMPOSITION_BOUNDS
) -> dict[str, tuple[int, int]]:
    """The bounds with the floor of each given BODY group dropped to 0 (soft
    floor: used only for a puzzle whose pool has no candidate at all in that
    group, even after the targeted extra-candidate call). Headline, stretch
    and every other group's bounds are unchanged."""
    out = dict(bounds)
    for group in relaxed_groups:
        if group not in BODY_GROUPS:
            raise ValueError(f"only body-group floors can be relaxed, not {group!r}")
        out[group] = (0, bounds[group][1])
    return out


def composition_within_bounds(
    composition: dict[str, int], bounds: dict[str, tuple[int, int]] = COMPOSITION_BOUNDS
) -> bool:
    """True iff the composition sums to TARGET_WORDS and every group lies
    inside its [lo, hi] bound."""
    if sum(composition.get(g, 0) for g in GROUP_KEYS) != TARGET_WORDS:
        return False
    return all(lo <= composition.get(g, 0) <= hi for g, (lo, hi) in bounds.items())

DEFAULT_STRATEGY_PATH = (
    Path(__file__).resolve().parent.parent.parent / "strategy" / "strategy_v0.json"
)


class Composition(BaseModel):
    headline: int = Field(ge=0, le=TARGET_WORDS)
    body_sports: int = Field(ge=0, le=TARGET_WORDS)
    body_entertainment: int = Field(ge=0, le=TARGET_WORDS)
    body_current_affairs: int = Field(ge=0, le=TARGET_WORDS)
    stretch: int = Field(ge=0, le=TARGET_WORDS)

    @model_validator(mode="after")
    def _sums_to_target(self) -> "Composition":
        total = sum(self.as_dict().values())
        if total != TARGET_WORDS:
            raise ValueError(f"composition must sum to {TARGET_WORDS} words, got {total}")
        return self

    def as_dict(self) -> dict[str, int]:
        return {key: getattr(self, key) for key in GROUP_KEYS}


class ClueStrategy(BaseModel):
    directness: int = Field(ge=1, le=5)
    fill_in_blank_max: int = Field(ge=0, le=TARGET_WORDS)
    wordplay_max: int = Field(ge=0, le=TARGET_WORDS)
    context_hint: bool = True


class AnswerStrategy(BaseModel):
    min_len: int = Field(ge=3, le=9)
    max_len: int = Field(ge=3, le=9)
    max_len8plus: int = Field(ge=0, le=TARGET_WORDS)
    prefer_short_name_form: bool = True

    @model_validator(mode="after")
    def _min_le_max(self) -> "AnswerStrategy":
        if self.min_len > self.max_len:
            raise ValueError("answers.min_len must be <= answers.max_len")
        return self


class CandidateStrategy(BaseModel):
    count: int = Field(ge=TARGET_WORDS, le=60)
    min_per_topic: int = Field(ge=0, le=30)


class GridStrategy(BaseModel):
    restarts: int = Field(ge=1, le=20000)
    time_budget_s: float = Field(gt=0, le=120)
    beam: int = Field(ge=1, le=20)


class Strategy(BaseModel):
    version: str
    composition: Composition
    clues: ClueStrategy
    answers: AnswerStrategy
    candidates: CandidateStrategy
    grid: GridStrategy
    lessons: list[str] = Field(default_factory=list, max_length=6)

    def topic_limits(self) -> dict[str, dict[str, int]]:
        """The solve_grid topic_limits for this strategy's exact composition
        (min == max per group, so every group is filled exactly)."""
        return {key: {"min": value, "max": value} for key, value in self.composition.as_dict().items()}


def load_strategy(path: Path = DEFAULT_STRATEGY_PATH) -> Strategy:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Strategy.model_validate(data)
