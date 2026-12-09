"""IST calendar rules shared by the Loan System and the vendor side (LLD §4.2)."""

from datetime import UTC, date, datetime, time

import pytest

from kartavya_common.clock import IST, in_calling_window, ist_date, ist_day_bounds, ist_time


def ist(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=IST)


def test_ist_date_crosses_midnight_before_utc_does():
    instant = datetime(2026, 12, 13, 18, 45, tzinfo=UTC)  # 00:15 IST on the 14th
    assert ist_date(instant) == date(2026, 12, 14)
    assert ist_time(instant) == time(0, 15)


@pytest.mark.parametrize(
    ("local", "inside"),
    [
        ("2026-12-14T07:59:59", False),
        ("2026-12-14T08:00:00", True),
        ("2026-12-14T18:59:59", True),
        ("2026-12-14T19:00:00", False),
        ("2026-12-19T10:00:00", True),  # Saturday
        ("2026-12-20T10:00:00", False),  # Sunday
    ],
)
def test_calling_window_is_monday_to_saturday_eight_to_seven_ist(local, inside):
    assert in_calling_window(ist(local)) is inside


def test_calling_window_judges_utc_instants_in_ist():
    assert in_calling_window(datetime(2026, 12, 14, 2, 30, tzinfo=UTC)) is True  # 08:00 IST
    assert in_calling_window(datetime(2026, 12, 14, 2, 29, tzinfo=UTC)) is False


def test_ist_day_bounds_are_the_ist_midnights_in_utc():
    start, end = ist_day_bounds(datetime(2026, 12, 13, 20, 0, tzinfo=UTC))  # 01:30 IST, 14th
    assert start == datetime(2026, 12, 13, 18, 30, tzinfo=UTC)
    assert end == datetime(2026, 12, 14, 18, 30, tzinfo=UTC)
    assert start.tzinfo == UTC and end.tzinfo == UTC


def test_naive_instants_are_rejected():
    with pytest.raises(ValueError):
        ist_date(datetime(2026, 12, 14, 10, 0))
