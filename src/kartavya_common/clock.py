"""Calendar rules in India Standard Time (LLD §4.2).

Instants are aware datetimes (stored in UTC); calendar facts such as due dates are IST dates.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

WINDOW_OPENS = time(8, 0)
WINDOW_CLOSES = time(19, 0)  # exclusive
SUNDAY = 6


def to_ist(instant: datetime) -> datetime:
    if instant.tzinfo is None:
        raise ValueError("instant must be timezone-aware")
    return instant.astimezone(IST)


def ist_date(instant: datetime) -> date:
    return to_ist(instant).date()


def ist_time(instant: datetime) -> time:
    return to_ist(instant).time()


def is_calling_day(instant: datetime) -> bool:
    return to_ist(instant).weekday() != SUNDAY


def in_calling_hours(instant: datetime) -> bool:
    return WINDOW_OPENS <= ist_time(instant) < WINDOW_CLOSES


def in_calling_window(instant: datetime) -> bool:
    """Monday to Saturday, 08:00 <= t < 19:00 IST."""
    return is_calling_day(instant) and in_calling_hours(instant)


def ist_day_bounds(instant: datetime) -> tuple[datetime, datetime]:
    """[start, end) of the instant's IST day, as UTC instants."""
    start = datetime.combine(ist_date(instant), time(0), tzinfo=IST)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)
