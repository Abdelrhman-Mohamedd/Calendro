"""Tests for the replaceable local clock abstraction."""

from datetime import date, datetime, timedelta, timezone

import pytest

from core.clock import FixedClock, SystemClock


def test_fixed_clock_reads_and_advances() -> None:
    clock = FixedClock(datetime(2026, 6, 3, 23, 55))
    assert clock.now() == datetime(2026, 6, 3, 23, 55)
    assert clock.today() == date(2026, 6, 3)

    # Cross midnight
    clock.advance(timedelta(minutes=10))
    assert clock.now() == datetime(2026, 6, 4, 0, 5)
    assert clock.today() == date(2026, 6, 4)


def test_fixed_clock_set_now_simulates_wake_from_sleep() -> None:
    clock = FixedClock(datetime(2026, 12, 1, 8, 0))
    clock.set_now(datetime(2026, 12, 2, 14, 30))
    assert clock.today() == date(2026, 12, 2)
    assert clock.now().hour == 14


def test_fixed_clock_rejects_aware_datetime() -> None:
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 6, 3, 12, 0, tzinfo=timezone.utc))

    clock = FixedClock(datetime(2026, 6, 3, 12, 0))
    with pytest.raises(ValueError):
        clock.set_now(datetime(2026, 6, 3, 13, 0, tzinfo=timezone.utc))


def test_system_clock_returns_naive_local_time() -> None:
    clock = SystemClock()
    now = clock.now()
    assert now.tzinfo is None
    assert clock.today() == now.date()

