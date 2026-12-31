from __future__ import annotations

from engine.loop.allocate import (
    COMPOSITION_BOUNDS,
    accumulate_round_stats,
    all_valid_compositions,
    decide_allocation,
    empty_group_stats,
    estimate_probabilities,
    expected_band_error_sum,
    expected_solves,
    pooled_stats_from_rounds,
    within_bounds,
)

GROUPS = ("headline", "body_sports", "body_entertainment", "body_current_affairs", "stretch")
PERSONAS = ("sports_fan", "entertainment_fan", "current_affairs_fan")
V0 = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}


def _word(group: str, solved_by: list[str], missed_by: list[str]) -> dict:
    return {"group": group, "solved_by": solved_by, "missed_by": missed_by}


def test_beta_smoothed_probability_with_no_data_is_one_half():
    probs = estimate_probabilities(empty_group_stats())
    for persona_probs in probs.values():
        for p in persona_probs.values():
            assert p == 0.5


def test_beta_smoothing_matches_formula():
    stats = empty_group_stats()
    stats["sports_fan"]["headline"] = (3, 4)  # 3 solved of 4 attempts
    probs = estimate_probabilities(stats)
    assert probs["sports_fan"]["headline"] == (3 + 1) / (4 + 2)  # 4/6


def test_accumulate_round_stats_counts_solved_and_missed_as_attempts():
    stats = empty_group_stats()
    words = [
        _word("headline", solved_by=["sports_fan"], missed_by=["entertainment_fan"]),
        _word("body_sports", solved_by=[], missed_by=["sports_fan"]),
    ]
    stats = accumulate_round_stats(stats, words)
    assert stats["sports_fan"]["headline"] == (1, 1)
    assert stats["entertainment_fan"]["headline"] == (0, 1)
    assert stats["sports_fan"]["body_sports"] == (0, 1)
    # Never mentioned for this group/persona -> untouched.
    assert stats["entertainment_fan"]["body_sports"] == (0, 0)


def test_never_reached_does_not_count_as_an_attempt():
    stats = empty_group_stats()
    # A word neither solved nor missed by a persona (never reached) must
    # not appear in solved_by/missed_by at all, by diagnose.py's own
    # construction -- so it simply leaves that persona/group untouched.
    words = [_word("stretch", solved_by=[], missed_by=[])]
    stats = accumulate_round_stats(stats, words)
    for persona_stats in stats.values():
        assert persona_stats["stretch"] == (0, 0)


def test_pooled_stats_sums_across_multiple_rounds():
    round1 = [_word("headline", solved_by=["sports_fan"], missed_by=[])]
    round2 = [_word("headline", solved_by=[], missed_by=["sports_fan"])]
    stats = pooled_stats_from_rounds([round1, round2])
    assert stats["sports_fan"]["headline"] == (1, 2)


def test_expected_solves_is_composition_weighted_sum_of_probabilities():
    stats = empty_group_stats()
    stats["sports_fan"]["headline"] = (3, 4)  # p = 4/6
    stats["sports_fan"]["body_sports"] = (0, 0)  # p = 0.5
    probs = estimate_probabilities(stats)
    composition = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    solves = expected_solves(composition, probs)
    expected = 4 * (4 / 6) + 1 * 0.5 + 1 * 0.5 + 1 * 0.5 + 1 * 0.5
    assert solves["sports_fan"] == expected


def test_allocator_picks_composition_that_lifts_the_low_persona():
    # entertainment_fan solves almost nothing in body_entertainment or
    # headline, but is excellent at body_current_affairs (an unrealistic
    # skill profile, chosen only to make the "right" move unambiguous);
    # the other personas are perfectly average everywhere. The allocator
    # should move a word toward body_current_affairs, away from headline,
    # since the (unrealistic) data says that is the one move that most
    # reduces entertainment_fan's expected band error.
    stats = empty_group_stats()
    for persona in ("sports_fan", "current_affairs_fan"):
        for group in ("headline", "body_sports", "body_entertainment", "body_current_affairs", "stretch"):
            stats[persona][group] = (5, 10)  # p = 0.5
    stats["entertainment_fan"]["headline"] = (0, 20)  # p ~ 1/22
    stats["entertainment_fan"]["body_entertainment"] = (0, 20)
    stats["entertainment_fan"]["body_sports"] = (0, 20)
    stats["entertainment_fan"]["stretch"] = (0, 20)
    stats["entertainment_fan"]["body_current_affairs"] = (20, 20)  # p ~ 21/22

    current = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    decision = decide_allocation(current, stats)

    assert decision.changed is True
    assert decision.move == {"from": "headline", "to": "body_current_affairs"}
    assert decision.composition["body_current_affairs"] == 2
    assert decision.composition["headline"] == 3
    assert sum(decision.composition.values()) == 8
    assert decision.expected_band_error_sum < decision.current_expected_band_error_sum


def test_allocator_keeps_current_composition_on_tie_or_no_improvement():
    # Every persona equally likely everywhere -- no move can possibly
    # help, so the allocator must keep the current composition.
    stats = empty_group_stats()
    for persona in ("sports_fan", "entertainment_fan", "current_affairs_fan"):
        for group in ("headline", "body_sports", "body_entertainment", "body_current_affairs", "stretch"):
            stats[persona][group] = (5, 10)
    current = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    decision = decide_allocation(current, stats)
    assert decision.changed is False
    assert decision.move is None
    assert decision.composition == current


def test_out_of_bounds_current_composition_is_projected_to_the_nearest_valid_one():
    # Run 2's strategy_v4 ({headline: 6, body_entertainment: 0, ...}) is
    # outside the new bounds; the allocator must move back inside them.
    current = {"headline": 6, "body_sports": 1, "body_entertainment": 0, "body_current_affairs": 1, "stretch": 0}
    decision = decide_allocation(current, empty_group_stats())
    assert decision.projected_from == current
    assert decision.changed is True
    assert within_bounds(decision.composition, COMPOSITION_BOUNDS)
    assert decision.composition["body_entertainment"] >= 1
    assert decision.composition["headline"] <= 5


def test_allocator_result_always_sums_to_eight_and_stays_nonnegative():
    stats = empty_group_stats()
    stats["sports_fan"]["stretch"] = (0, 50)  # sports_fan is terrible at stretch
    current = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    decision = decide_allocation(current, stats)
    assert sum(decision.composition.values()) == 8
    assert all(v >= 0 for v in decision.composition.values())


def test_expected_band_error_sum_matches_metrics_band_error():
    from engine.loop.metrics import band_error

    stats = empty_group_stats()
    stats["sports_fan"]["headline"] = (8, 8)  # p=1
    probs = estimate_probabilities(stats)
    composition = {"headline": 4, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 1}
    total = expected_band_error_sum(composition, probs)
    solves = expected_solves(composition, probs)
    expected_total = sum(band_error(s) for s in solves.values())
    assert total == expected_total


def test_every_valid_composition_respects_floors_caps_and_sum():
    valid = all_valid_compositions(COMPOSITION_BOUNDS)
    assert valid  # the bounds are satisfiable
    for c in valid:
        assert sum(c.values()) == 8
        assert 3 <= c["headline"] <= 5
        assert 0 <= c["stretch"] <= 1
        for g in ("body_sports", "body_entertainment", "body_current_affairs"):
            assert c[g] >= 1


def test_allocator_never_drops_a_body_group_below_one():
    # Nobody can solve body_entertainment, everyone is perfect at headline:
    # an unbounded search would move body_entertainment -> headline, but
    # the floor keeps it at 1.
    stats = empty_group_stats()
    for p in PERSONAS:
        stats[p]["headline"] = (40, 40)
        stats[p]["body_entertainment"] = (0, 40)
        stats[p]["stretch"] = (0, 40)
    decision = decide_allocation(V0, stats)
    assert decision.composition["body_entertainment"] >= 1
    assert within_bounds(decision.composition, COMPOSITION_BOUNDS)


def _headline_only_solvers():
    # Everyone solves headline words, nobody solves body words: five
    # headline words leave every persona just under the band (~4.9), so an
    # unbounded search wants a sixth.
    stats = empty_group_stats()
    for p in PERSONAS:
        stats[p]["headline"] = (40, 40)
        for g in ("body_sports", "body_entertainment", "body_current_affairs", "stretch"):
            stats[p][g] = (0, 40)
    return stats


H5 = {"headline": 5, "body_sports": 1, "body_entertainment": 1, "body_current_affairs": 1, "stretch": 0}


def test_allocator_never_exceeds_five_headline_words():
    decision = decide_allocation(H5, _headline_only_solvers())
    assert decision.composition == H5
    assert decision.changed is False


def test_allocator_never_exceeds_one_stretch_word():
    stats = empty_group_stats()
    for p in PERSONAS:
        stats[p]["stretch"] = (40, 40)  # absurdly, everyone loves stretch
        stats[p]["headline"] = (0, 40)
    decision = decide_allocation(V0, stats)
    assert decision.composition["stretch"] <= 1


def test_unbounded_search_still_available_when_bounds_disabled():
    decision = decide_allocation(H5, _headline_only_solvers(), bounds=None)
    assert decision.composition["headline"] == 6
    assert sum(decision.composition.values()) == 8
