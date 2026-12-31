"""Creator seed retries, shared by `train` and `final`: a thin news day can
leave the creator unable to assemble a valid in-bounds grid with one seed
yet fine with another, so a CreatorError is retried with the next creator
seed (same strategy, same day) before giving up. Only the creator's seed
changes -- the player is fixed and keeps its own seed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from engine.creator.errors import CreatorError

# Seed 1 first (the run's normal seed), then 2, then 3.
CREATOR_SEEDS: tuple[int, ...] = (1, 2, 3)


class CreatorRetriesExhausted(Exception):
    """create_puzzle raised CreatorError for every seed in CREATOR_SEEDS."""

    def __init__(self, attempts: list[dict]):
        self.attempts = attempts
        detail = "; ".join(f"seed {a['seed']}: {a['error']}" for a in attempts)
        super().__init__(f"creator failed with every seed {[a['seed'] for a in attempts]} -- {detail}")


@dataclass
class CreatorOutcome:
    puzzle: object
    trace: object
    creator_seed: int
    failed_attempts: list[dict]  # [{seed, error}] for seeds tried before the one that worked


def create_with_seed_retries(
    create_fn: Callable[[int], tuple[object, object]],
    seeds: tuple[int, ...] = CREATOR_SEEDS,
    on_retry: Callable[[int, CreatorError], None] | None = None,
) -> CreatorOutcome:
    """Call create_fn(seed) for each seed in turn until one returns; only a
    CreatorError moves on to the next seed (quota / provider errors and
    anything else propagate unchanged). Raises CreatorRetriesExhausted,
    carrying every attempt's error, if all seeds fail."""
    attempts: list[dict] = []
    for seed in seeds:
        try:
            puzzle, trace = create_fn(seed)
        except CreatorError as exc:
            attempts.append({"seed": seed, "error": str(exc)})
            if on_retry is not None:
                on_retry(seed, exc)
            continue
        return CreatorOutcome(puzzle=puzzle, trace=trace, creator_seed=seed, failed_attempts=attempts)
    raise CreatorRetriesExhausted(attempts)
