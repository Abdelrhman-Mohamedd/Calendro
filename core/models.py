"""Domain models and date/time serialization helpers for Calendro."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum

LOCAL_DT_FORMAT = "%Y-%m-%dT%H:%M"
DATE_FORMAT = "%Y-%m-%d"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"


class ItemKind(str, Enum):
    EVENT = "event"
    TASK = "task"


class ScheduleKind(str, Enum):
    NONE = "none"
    TIMED = "timed"
    ALL_DAY = "all_day"


@dataclass(slots=True)
class Item:
    id: int | None
    kind: ItemKind
    title: str
    notes: str = ""
    completed: bool = False
    schedule_kind: ScheduleKind = ScheduleKind.NONE
    local_start: datetime | None = None
    local_end: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    created_at: str = ""
    updated_at: str = ""

    @property
    def is_event(self) -> bool:
        return self.kind == ItemKind.EVENT

    @property
    def is_task(self) -> bool:
        return self.kind == ItemKind.TASK

    @property
    def is_scheduled(self) -> bool:
        return self.schedule_kind != ScheduleKind.NONE


def format_local_dt(value: datetime) -> str:
    """Format a naive local datetime as zero-padded ISO-8601 minute precision."""
    return value.strftime(LOCAL_DT_FORMAT)


def parse_local_dt(value: str) -> datetime:
    """Parse a zero-padded ISO-8601 local datetime string."""
    return datetime.strptime(value, LOCAL_DT_FORMAT)


def format_date(value: date) -> str:
    """Format a date as zero-padded YYYY-MM-DD."""
    return value.strftime(DATE_FORMAT)


def parse_date(value: str) -> date:
    """Parse a YYYY-MM-DD date string."""
    return date.fromisoformat(value)


def format_timestamp(value: datetime) -> str:
    """Format an audit timestamp as ISO-8601 seconds precision."""
    return value.strftime(TIMESTAMP_FORMAT)

