import time

from engine.grid.numbering import number_grid
from engine.grid.solver import Candidate, placements_to_words, solve_grid
from engine.grid.validator import validate_grid

WORD_POOL = [
    "KOHLI", "BUDGET", "TARIFF", "ALBUM", "TRAILER", "MEDAL", "WICKET",
    "SENSEX", "MERGER", "SINGER", "ACTOR", "PREMIER", "STRIKE", "RUPEE",
    "OSCAR", "LEAGUE", "ELECTION", "STARTUP", "CHIP", "TOUR",
]


def _candidates():
    return [Candidate(answer=w) for w in WORD_POOL]


def test_solver_places_eight_words_fast_and_valid():
    start = time.monotonic()
    result = solve_grid(_candidates(), seed=42)
    elapsed = time.monotonic() - start
    assert result is not None
    assert elapsed < 10.0
    assert len(result.placements) == 8
    answers = {p.answer for p in result.placements}
    assert len(answers) == 8

    words = placements_to_words(result)
    errors = validate_grid(result.grid, words)
    assert errors == []

    numbered_ids = {w.id for w in number_grid(result.grid)}
    assert numbered_ids == {w["id"] for w in words}


def test_solver_is_deterministic_for_a_fixed_seed():
    result1 = solve_grid(_candidates(), seed=7)
    result2 = solve_grid(_candidates(), seed=7)
    assert result1 is not None and result2 is not None
    assert result1.grid == result2.grid
    assert {p.answer for p in result1.placements} == {p.answer for p in result2.placements}


def test_solver_respects_topic_limits():
    topics = {
        "KOHLI": "sports", "WICKET": "sports", "MEDAL": "sports", "STRIKE": "sports",
        "ALBUM": "entertainment", "TRAILER": "entertainment", "SINGER": "entertainment",
        "ACTOR": "entertainment", "OSCAR": "entertainment",
        "BUDGET": "current_affairs", "TARIFF": "current_affairs", "SENSEX": "current_affairs",
        "MERGER": "current_affairs", "ELECTION": "current_affairs",
        "PREMIER": "other", "RUPEE": "other", "LEAGUE": "other", "STARTUP": "other",
        "CHIP": "other", "TOUR": "other",
    }
    candidates = [Candidate(answer=w, topic=t) for w, t in topics.items()]
    limits = {"sports": {"min": 1, "max": 2}, "entertainment": {"min": 1, "max": 2}}
    result = solve_grid(candidates, seed=1, topic_limits=limits)
    assert result is not None
    counts: dict[str, int] = {}
    for p in result.placements:
        counts[p.topic] = counts.get(p.topic, 0) + 1
    assert 1 <= counts.get("sports", 0) <= 2
    assert 1 <= counts.get("entertainment", 0) <= 2


def test_no_shared_letters_fails_fast_within_time_budget():
    # Every word uses a disjoint alphabet subset, so no two can ever cross;
    # only the first word placed has any chance, the rest never fit.
    candidates = [
        Candidate(answer="ABC"),
        Candidate(answer="DEF"),
        Candidate(answer="GHI"),
        Candidate(answer="JKL"),
        Candidate(answer="MNO"),
        Candidate(answer="PQR"),
        Candidate(answer="STU"),
        Candidate(answer="VWX"),
    ]
    start = time.monotonic()
    result = solve_grid(candidates, seed=1, restarts=50, time_budget=2.0)
    elapsed = time.monotonic() - start
    assert result is None
    assert elapsed < 2.5


def test_solver_success_rate_over_fifty_draws():
    successes = 0
    trials = 50
    for seed in range(trials):
        result = solve_grid(_candidates(), seed=seed)
        if result is not None:
            successes += 1
    rate = successes / trials
    print(f"\nsolver success rate over {trials} draws: {rate:.0%} ({successes}/{trials})")
    assert rate >= 0.90, f"success rate {rate:.0%} below 90% threshold"
