from __future__ import annotations

from engine.loop.allocate import (
    accumulate_round_stats,
    decide_allocation,
    empty_group_stats,
    estimate_probabilities,
    expected_band_error_sum,
    expected_solves,
    pooled_stats_from_rounds,
)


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


def test_allocator_never_moves_from_an_empty_group():
    stats = empty_group_stats()
    current = {"headline": 8, "body_sports": 0, "body_entertainment": 0, "body_current_affairs": 0, "stretch": 0}
    decision = decide_allocation(current, stats)
    # With no data every probability is 0.5, so no move changes expected
    # band error, and even if it tried, there is nothing to move FROM in
    # the empty groups -- only "headline" can ever be the source.
    for group, count in decision.composition.items():
        assert count >= 0
    assert sum(decision.composition.values()) == 8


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
