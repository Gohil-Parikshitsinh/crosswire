from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

TRAIN_DATES: tuple[date, ...] = tuple(
    date(2026, 12, 24) + timedelta(days=i) for i in range(5)
)  # 2026-12-24 .. 2026-12-28

# Submission is Sunday 2027-01-03, so the last held-out day is the day
# before it (2027-01-02). Spare days sit between training and held-out and
# are never used by either.
SPARE_DATES: tuple[date, ...] = (date(2026, 12, 29), date(2026, 12, 30))

HELDOUT_DATES: tuple[date, ...] = (
    date(2026, 12, 31),
    date(2027, 1, 1),
    date(2027, 1, 2),
)


def is_heldout(target_date: date) -> bool:
    return target_date in HELDOUT_DATES


def ist_day_has_ended(target_date: date, now_utc: datetime | None = None) -> bool:
    """Whether target_date's IST calendar day has fully elapsed as of now_utc
    (defaults to the current time)."""
    if now_utc is None:
        from datetime import timezone

        now_utc = datetime.now(timezone.utc)
    now_ist = now_utc.astimezone(IST)
    return now_ist.date() > target_date
