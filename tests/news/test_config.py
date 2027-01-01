from datetime import date, datetime, timezone

from engine.news import config


def test_train_spare_heldout_dates():
    assert config.TRAIN_DATES == (
        date(2026, 12, 24),
        date(2026, 12, 25),
        date(2026, 12, 26),
        date(2026, 12, 27),
        date(2026, 12, 28),
    )
    assert config.SPARE_DATES == (date(2026, 12, 29), date(2026, 12, 30))
    assert config.HELDOUT_DATES == (
        date(2026, 12, 31),
        date(2027, 1, 1),
        date(2027, 1, 2),
    )
    # Train, spare and held-out never overlap.
    assert not set(config.TRAIN_DATES) & set(config.SPARE_DATES)
    assert not set(config.TRAIN_DATES) & set(config.HELDOUT_DATES)
    assert not set(config.SPARE_DATES) & set(config.HELDOUT_DATES)


def test_is_heldout():
    for d in config.HELDOUT_DATES:
        assert config.is_heldout(d)
    for d in config.TRAIN_DATES + config.SPARE_DATES:
        assert not config.is_heldout(d)


def test_ist_day_has_ended_true_for_past_day():
    # 2026-12-25 00:00 UTC is well past the end of 2026-12-24's IST day
    # (which ends at 2026-12-24 18:30 UTC).
    now_utc = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)
    assert config.ist_day_has_ended(date(2026, 12, 24), now_utc=now_utc)


def test_ist_day_has_ended_false_for_current_day():
    now_utc = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)  # 2026-12-24 15:30 IST
    assert not config.ist_day_has_ended(date(2026, 12, 24), now_utc=now_utc)


def test_ist_day_has_ended_false_right_before_midnight_ist():
    # 2026-12-24 18:29 UTC == 2026-12-24 23:59 IST: day not over yet.
    now_utc = datetime(2026, 12, 24, 18, 29, tzinfo=timezone.utc)
    assert not config.ist_day_has_ended(date(2026, 12, 24), now_utc=now_utc)


def test_ist_day_has_ended_true_right_after_midnight_ist():
    # 2026-12-24 18:30 UTC == 2026-12-25 00:00 IST: day is over.
    now_utc = datetime(2026, 12, 24, 18, 30, tzinfo=timezone.utc)
    assert config.ist_day_has_ended(date(2026, 12, 24), now_utc=now_utc)


def test_last_heldout_day_is_the_day_before_submission():
    assert config.HELDOUT_DATES[-1] == date(2027, 1, 2)
    # 2 Jan's IST day ends at 2027-01-02 18:30 UTC: refused before, allowed after.
    assert not config.ist_day_has_ended(date(2027, 1, 2), now_utc=datetime(2027, 1, 2, 18, 29, tzinfo=timezone.utc))
    assert config.ist_day_has_ended(date(2027, 1, 2), now_utc=datetime(2027, 1, 2, 18, 30, tzinfo=timezone.utc))
