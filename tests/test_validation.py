"""Tests for domain and input validation rules."""

from datetime import date, datetime, timezone

import pytest

from core.models import Item, ItemKind, ScheduleKind
from core.validation import ValidationError, validate_item


def test_valid_timed_event_normalizes_whitespace_and_seconds() -> None:
    item = Item(
        id=None,
        kind=ItemKind.EVENT,
        title="  Dentist Appointment  ",
        notes="  Bring ID  ",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 10, 15, 42),
        local_end=datetime(2026, 6, 3, 11, 0, 12),
    )
    clean = validate_item(item)
    assert clean.title == "Dentist Appointment"
    assert clean.notes == "Bring ID"
    assert clean.local_start == datetime(2026, 6, 3, 10, 15)
    assert clean.local_end == datetime(2026, 6, 3, 11, 0)


def test_rejects_empty_title() -> None:
    item = Item(id=None, kind=ItemKind.TASK, title="   ", schedule_kind=ScheduleKind.NONE)
    with pytest.raises(ValidationError, match="Title is required"):
        validate_item(item)


def test_rejects_unscheduled_event() -> None:
    item = Item(id=None, kind=ItemKind.EVENT, title="Meeting", schedule_kind=ScheduleKind.NONE)
    with pytest.raises(ValidationError, match="Events must have"):
        validate_item(item)


def test_rejects_completed_event() -> None:
    item = Item(
        id=None,
        kind=ItemKind.EVENT,
        title="Meeting",
        completed=True,
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 9, 0),
        local_end=datetime(2026, 6, 3, 10, 0),
    )
    with pytest.raises(ValidationError, match="Events cannot be marked as completed"):
        validate_item(item)


def test_rejects_timed_end_before_or_equal_start() -> None:
    item = Item(
        id=None,
        kind=ItemKind.TASK,
        title="Write tests",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 10, 0),
        local_end=datetime(2026, 6, 3, 10, 0),
    )
    with pytest.raises(ValidationError, match="End date and time must be after"):
        validate_item(item)


def test_rejects_timezone_aware_timed_item() -> None:
    item = Item(
        id=None,
        kind=ItemKind.EVENT,
        title="Flight",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 10, 0, tzinfo=timezone.utc),
        local_end=datetime(2026, 6, 3, 12, 0, tzinfo=timezone.utc),
    )
    with pytest.raises(ValidationError, match="naive local"):
        validate_item(item)


def test_rejects_invalid_all_day_end_date() -> None:
    item = Item(
        id=None,
        kind=ItemKind.EVENT,
        title="Birthday",
        schedule_kind=ScheduleKind.ALL_DAY,
        start_date=date(2026, 6, 3),
        end_date=date(2026, 6, 3),
    )
    with pytest.raises(ValidationError, match="All-day end date must be after"):
        validate_item(item)


def test_rejects_mixed_schedule_fields() -> None:
    item = Item(
        id=None,
        kind=ItemKind.TASK,
        title="Bad mix",
        schedule_kind=ScheduleKind.NONE,
        start_date=date(2026, 6, 3),
    )
    with pytest.raises(ValidationError, match="Unscheduled tasks cannot have"):
        validate_item(item)

