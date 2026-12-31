"""Crossword fill solver.

Places exactly 8 of ~20 candidate words onto a 9x9 grid with DFS
backtracking, a fail-first (most-constrained-word) variable heuristic, a
beam of the top-scored placements per step, and seeded randomized restarts
within a time budget.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from engine.grid.numbering import number_grid

SIZE = 9
BEAM_WIDTH = 4
DEFAULT_RESTARTS = 500
DEFAULT_TIME_BUDGET = 10.0


@dataclass(frozen=True)
class Candidate:
    answer: str
    topic: str = "other"


@dataclass
class Placement:
    answer: str
    topic: str
    direction: str  # "across" | "down"
    row: int  # 0-indexed
    col: int  # 0-indexed
    cells: list[tuple[int, int, str]]  # all (r, c, letter) of this word
    new_cells: list[tuple[int, int, str]]  # cells not previously filled
    crossing_cells: list[tuple[int, int]]  # cells that crossed an existing word
    score: float = 0.0


@dataclass
class SolveResult:
    placements: list[Placement]
    grid: list[str]
    attempts_used: int
    elapsed: float


class _GridState:
    def __init__(self) -> None:
        self.grid: list[list[str | None]] = [[None] * SIZE for _ in range(SIZE)]
        self.h_owner: list[list[bool]] = [[False] * SIZE for _ in range(SIZE)]
        self.v_owner: list[list[bool]] = [[False] * SIZE for _ in range(SIZE)]
        self.across_cells: set[tuple[int, int]] = set()
        self.down_cells: set[tuple[int, int]] = set()
        self.placed: list[Placement] = []
        self.topic_counts: dict[str, int] = {}

    def bbox(self) -> tuple[int, int, int, int] | None:
        rs = [r for r in range(SIZE) for c in range(SIZE) if self.grid[r][c] is not None]
        cs = [c for r in range(SIZE) for c in range(SIZE) if self.grid[r][c] is not None]
        if not rs:
            return None
        return min(rs), max(rs), min(cs), max(cs)

    def quadrants_used(self) -> set[tuple[int, int]]:
        used = set()
        for p in self.placed:
            n = len(p.answer)
            if p.direction == "across":
                mid_r, mid_c = p.row, p.col + (n - 1) / 2
            else:
                mid_r, mid_c = p.row + (n - 1) / 2, p.col
            used.add((0 if mid_r < 4.5 else 1, 0 if mid_c < 4.5 else 1))
        return used

    def apply(self, placement: Placement) -> None:
        for r, c, ch in placement.new_cells:
            self.grid[r][c] = ch
            if placement.direction == "across":
                self.h_owner[r][c] = True
                self.down_cells.discard((r, c))
                self.across_cells.add((r, c))
            else:
                self.v_owner[r][c] = True
                self.across_cells.discard((r, c))
                self.down_cells.add((r, c))
        for r, c in placement.crossing_cells:
            if placement.direction == "across":
                self.h_owner[r][c] = True
                self.down_cells.discard((r, c))
            else:
                self.v_owner[r][c] = True
                self.across_cells.discard((r, c))
        self.placed.append(placement)
        self.topic_counts[placement.topic] = self.topic_counts.get(placement.topic, 0) + 1

    def undo(self, placement: Placement) -> None:
        self.placed.pop()
        self.topic_counts[placement.topic] -= 1
        for r, c in placement.crossing_cells:
            if placement.direction == "across":
                self.h_owner[r][c] = False
                self.down_cells.add((r, c))
            else:
                self.v_owner[r][c] = False
                self.across_cells.add((r, c))
        for r, c, _ch in placement.new_cells:
            self.grid[r][c] = None
            if placement.direction == "across":
                self.h_owner[r][c] = False
                self.across_cells.discard((r, c))
            else:
                self.v_owner[r][c] = False
                self.down_cells.discard((r, c))

    def to_rows(self) -> list[str]:
        return ["".join(ch if ch else "#" for ch in row) for row in self.grid]


def _score(state: _GridState, direction: str, r: int, c: int, n: int, crossings: int) -> float:
    before = state.bbox()
    if direction == "across":
        new_r0, new_r1, new_c0, new_c1 = r, r, c, c + n - 1
    else:
        new_r0, new_r1, new_c0, new_c1 = r, r + n - 1, c, c
    if before is None:
        area_before = 0
    else:
        br0, br1, bc0, bc1 = before
        area_before = (br1 - br0 + 1) * (bc1 - bc0 + 1)
    if before is None:
        ar0, ar1, ac0, ac1 = new_r0, new_r1, new_c0, new_c1
    else:
        br0, br1, bc0, bc1 = before
        ar0, ar1 = min(br0, new_r0), max(br1, new_r1)
        ac0, ac1 = min(bc0, new_c0), max(bc1, new_c1)
    area_after = (ar1 - ar0 + 1) * (ac1 - ac0 + 1)
    delta_area = area_after - area_before

    mid_r = r if direction == "across" else r + (n - 1) / 2
    mid_c = c + (n - 1) / 2 if direction == "across" else c
    quadrant = (0 if mid_r < 4.5 else 1, 0 if mid_c < 4.5 else 1)
    quadrant_bonus = 5 if quadrant not in state.quadrants_used() else 0

    return crossings * 10 - delta_area * 2 + quadrant_bonus


def _try_across(state: _GridState, answer: str, topic: str, r: int, c: int) -> Placement | None:
    n = len(answer)
    if r < 0 or r >= SIZE or c < 0 or c + n > SIZE:
        return None
    if c - 1 >= 0 and state.grid[r][c - 1] is not None:
        return None
    if c + n < SIZE and state.grid[r][c + n] is not None:
        return None
    cells, new_cells, crossing_cells = [], [], []
    crossings = 0
    for i, ch in enumerate(answer):
        cc = c + i
        existing = state.grid[r][cc]
        if existing is not None:
            if existing != ch or state.h_owner[r][cc]:
                return None
            crossings += 1
            crossing_cells.append((r, cc))
        else:
            if r - 1 >= 0 and state.grid[r - 1][cc] is not None:
                return None
            if r + 1 < SIZE and state.grid[r + 1][cc] is not None:
                return None
            new_cells.append((r, cc, ch))
        cells.append((r, cc, ch))
    if crossings == 0 and state.placed:
        return None
    score = _score(state, "across", r, c, n, crossings)
    return Placement(answer, topic, "across", r, c, cells, new_cells, crossing_cells, score)


def _try_down(state: _GridState, answer: str, topic: str, r: int, c: int) -> Placement | None:
    n = len(answer)
    if c < 0 or c >= SIZE or r < 0 or r + n > SIZE:
        return None
    if r - 1 >= 0 and state.grid[r - 1][c] is not None:
        return None
    if r + n < SIZE and state.grid[r + n][c] is not None:
        return None
    cells, new_cells, crossing_cells = [], [], []
    crossings = 0
    for i, ch in enumerate(answer):
        rr = r + i
        existing = state.grid[rr][c]
        if existing is not None:
            if existing != ch or state.v_owner[rr][c]:
                return None
            crossings += 1
            crossing_cells.append((rr, c))
        else:
            if c - 1 >= 0 and state.grid[rr][c - 1] is not None:
                return None
            if c + 1 < SIZE and state.grid[rr][c + 1] is not None:
                return None
            new_cells.append((rr, c, ch))
        cells.append((rr, c, ch))
    if crossings == 0 and state.placed:
        return None
    score = _score(state, "down", r, c, n, crossings)
    return Placement(answer, topic, "down", r, c, cells, new_cells, crossing_cells, score)


def _generate_placements(state: _GridState, candidate: Candidate) -> list[Placement]:
    answer, topic = candidate.answer, candidate.topic
    n = len(answer)
    results: dict[tuple[str, int, int], Placement] = {}

    if not state.placed:
        for r in range(SIZE):
            for c in range(SIZE - n + 1):
                p = _try_across(state, answer, topic, r, c)
                if p:
                    results[("across", r, c)] = p
        for c in range(SIZE):
            for r in range(SIZE - n + 1):
                p = _try_down(state, answer, topic, r, c)
                if p:
                    results[("down", r, c)] = p
        return list(results.values())

    for (r, c) in state.down_cells:
        letter = state.grid[r][c]
        for i, ch in enumerate(answer):
            if ch == letter:
                p = _try_across(state, answer, topic, r, c - i)
                if p:
                    key = ("across", p.row, p.col)
                    if key not in results or p.score > results[key].score:
                        results[key] = p
    for (r, c) in state.across_cells:
        letter = state.grid[r][c]
        for i, ch in enumerate(answer):
            if ch == letter:
                p = _try_down(state, answer, topic, r - i, c)
                if p:
                    key = ("down", p.row, p.col)
                    if key not in results or p.score > results[key].score:
                        results[key] = p
    return list(results.values())


def _beam(placements: list[Placement], rng, width: int) -> list[Placement]:
    ordered = sorted(placements, key=lambda p: p.score, reverse=True)
    top = ordered[:width]
    shuffled = top[:]
    rng.shuffle(shuffled)
    shuffled.sort(key=lambda p: p.score, reverse=True)
    return shuffled


def _topic_max_ok(state: _GridState, topic: str, topic_limits: dict | None) -> bool:
    if not topic_limits or topic not in topic_limits:
        return True
    limit = topic_limits[topic]
    if "max" not in limit:
        return True
    return state.topic_counts.get(topic, 0) < limit["max"]


def _place_next(
    state: _GridState,
    remaining: list[Candidate],
    target: int,
    rng,
    topic_limits: dict | None,
    deadline: float,
) -> bool:
    if len(state.placed) == target:
        if topic_limits:
            for topic, limit in topic_limits.items():
                if state.topic_counts.get(topic, 0) < limit.get("min", 0):
                    return False
        return True
    if time.monotonic() > deadline:
        return False
    if not remaining:
        return False

    eligible = [cand for cand in remaining if _topic_max_ok(state, cand.topic, topic_limits)]
    if not eligible:
        return False

    options: list[tuple[Candidate, list[Placement]]] = []
    for cand in eligible:
        placements = _generate_placements(state, cand)
        if placements:
            options.append((cand, placements))
    if not options:
        return False

    if not state.placed:
        rng.shuffle(options)
        cand, placements = options[0]
    else:
        rng.shuffle(options)
        cand, placements = min(options, key=lambda o: len(o[1]))

    beam = _beam(placements, rng, BEAM_WIDTH)
    new_remaining = [c for c in remaining if c is not cand]
    for placement in beam:
        if time.monotonic() > deadline:
            return False
        state.apply(placement)
        if _place_next(state, new_remaining, target, rng, topic_limits, deadline):
            return True
        state.undo(placement)
    return False


def solve_grid(
    candidates: list[Candidate],
    seed: int | None = None,
    restarts: int = DEFAULT_RESTARTS,
    time_budget: float = DEFAULT_TIME_BUDGET,
    target_words: int = 8,
    topic_limits: dict | None = None,
) -> SolveResult | None:
    rng = __import__("random").Random(seed)
    start = time.monotonic()
    deadline = start + time_budget
    attempts = 0
    for attempt in range(restarts):
        attempts = attempt + 1
        if time.monotonic() > deadline:
            break
        state = _GridState()
        order = list(candidates)
        rng.shuffle(order)
        if _place_next(state, order, target_words, rng, topic_limits, deadline):
            grid = state.to_rows()
            placements = sorted(state.placed, key=lambda p: (p.row, p.col))
            return SolveResult(placements, grid, attempts, time.monotonic() - start)
    return None


def placements_to_words(result: SolveResult) -> list[dict]:
    """Convert a SolveResult's placements into word dicts with assigned ids."""
    numbered = number_grid(result.grid)
    by_pos = {(w.direction, w.row, w.col): w.id for w in numbered}
    words = []
    for p in result.placements:
        word_id = by_pos[(p.direction, p.row + 1, p.col + 1)]
        words.append(
            {
                "id": word_id,
                "direction": p.direction,
                "row": p.row + 1,
                "col": p.col + 1,
                "answer": p.answer,
                "topic": p.topic,
            }
        )
    return words
