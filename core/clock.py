"""Replaceable local clock abstraction for testable time handling."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    """Protocol for reading the current local wall-clock time."""

    def now(self) -> datetime:
        """Return the current naive local datetime."""
        ...

    def today(self) -> date:
        """Return the current local date."""
        ...


class SystemClock:
    """Default clock backed by the device's local wall clock."""

    def now(self) -> datetime:
        return datetime.now()

    def today(self) -> date:
        return self.now().date()


class FixedClock:
    """Deterministic clock for unit testing midnight, sleep/wake, and timezone shifts."""

    def __init__(self, initial: datetime) -> None:
        if initial.tzinfo is not None:
            raise ValueError("FixedClock expects a naive local datetime.")
        self._now = initial

    def now(self) -> datetime:
        return self._now

    def today(self) -> date:
        return self._now.date()

    def set_now(self, new_now: datetime) -> None:
        if new_now.tzinfo is not None:
            raise ValueError("FixedClock expects a naive local datetime.")
        self._now = new_now

    def advance(self, delta: timedelta) -> datetime:
        self._now = self._now + delta
        return self._now

