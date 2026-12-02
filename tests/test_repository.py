"""Tests for SQLite repository CRUD, persistence across restarts, and week-boundary queries."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from core.clock import FixedClock
from core.models import Item, ItemKind, ScheduleKind
from core.validation import ValidationError
from storage.database import Database
from storage.repository import ItemRepository


def test_crud_and_persistence_across_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "calendro.db"
    clock = FixedClock(datetime(2026, 6, 3, 9, 0))

    with Database(db_path) as db:
        repo = ItemRepository(db, clock=clock)
        created = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Pay electricity bill",
                notes="Before Friday",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 14, 0),
                local_end=datetime(2026, 6, 3, 15, 0),
            )
        )
        assert created.id is not None
        assert created.completed is False

        # Complete task and verify past tasks are NOT auto-completed
        past_task = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Past uncompleted task",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 2, 8, 0),
                local_end=datetime(2026, 6, 2, 9, 0),
            )
        )
        repo.set_task_completed(created.id, True)

    # Reopen from disk to verify persistence after restart
    with Database(db_path) as db2:
        repo2 = ItemRepository(db2, clock=clock)
        reloaded = repo2.get(created.id)
        assert reloaded is not None
        assert reloaded.completed is True
        assert reloaded.local_start == datetime(2026, 6, 3, 14, 0)

        reloaded_past = repo2.get(past_task.id)
        assert reloaded_past is not None
        assert reloaded_past.completed is False

        assert repo2.delete(reloaded_past.id) is True
        assert repo2.get(reloaded_past.id) is None


def test_schedule_and_unschedule_task_roundtrip() -> None:
    clock = FixedClock(datetime(2026, 6, 3, 9, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        t1 = repo.create(Item(id=None, kind=ItemKind.TASK, title="First", schedule_kind=ScheduleKind.NONE))
        clock.advance(timedelta(seconds=5))
        t2 = repo.create(Item(id=None, kind=ItemKind.TASK, title="Second", schedule_kind=ScheduleKind.NONE))

        unscheduled = repo.list_unscheduled_tasks()
        assert [t.title for t in unscheduled] == ["First", "Second"]

        # Schedule t1 onto the calendar
        scheduled = repo.update(
            Item(
                id=t1.id,
                kind=ItemKind.TASK,
                title=t1.title,
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 4, 10, 0),
                local_end=datetime(2026, 6, 4, 11, 0),
            )
        )
        assert scheduled.is_scheduled is True
        assert [t.title for t in repo.list_unscheduled_tasks()] == ["Second"]

        # Remove schedule to return it to Unscheduled
        returned = repo.update(
            Item(
                id=t1.id,
                kind=ItemKind.TASK,
                title=t1.title,
                schedule_kind=ScheduleKind.NONE,
            )
        )
        assert returned.is_scheduled is False
        assert [t.title for t in repo.list_unscheduled_tasks()] == ["First", "Second"]


def test_week_overlap_query_catches_overnight_and_multiday_boundaries() -> None:
    # Week starts Monday 2026-06-01 .. Sunday 2026-06-07
    week_start = date(2026, 6, 1)
    with Database(":memory:") as db:
        repo = ItemRepository(db)

        # Overnight event from previous Sunday 22:00 into Monday 02:00
        prev_overnight = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Night shift",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 5, 31, 22, 0),
                local_end=datetime(2026, 6, 1, 2, 0),
            )
        )
        # Event ending exactly at week start Monday 00:00 (must NOT appear in this week)
        repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Ended right before week",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 5, 31, 21, 0),
                local_end=datetime(2026, 6, 1, 0, 0),
            )
        )
        # Multi-day all-day event spanning Saturday prev week through Tuesday this week
        multiday = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Conference",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 5, 30),
                end_date=date(2026, 6, 3),  # exclusive -> ends Tue June 2
            )
        )
        # Birthday on June 3 (exclusive end June 4)
        birthday = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Alex's Birthday",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 6, 3),
                end_date=date(2026, 6, 4),
            )
        )

        timed, all_day = repo.list_for_week(week_start)
        assert [i.id for i in timed] == [prev_overnight.id]
        assert {i.id for i in all_day} == {multiday.id, birthday.id}


def test_cannot_complete_event_via_repository() -> None:
    with Database(":memory:") as db:
        repo = ItemRepository(db)
        ev = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Lunch",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 12, 0),
                local_end=datetime(2026, 6, 3, 13, 0),
            )
        )
        with pytest.raises(ValidationError):
            repo.set_task_completed(ev.id, True)


def test_offline_search_matches_titles_notes_and_escapes_wildcards() -> None:
    with Database(":memory:") as db:
        repo = ItemRepository(db)
        e1 = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Dentist Appointment",
                notes="Bring insurance card",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 10, 0),
                local_end=datetime(2026, 6, 3, 11, 0),
            )
        )
        t1 = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="50% discount renewal",
                notes="Check dentist coverage too",
                schedule_kind=ScheduleKind.NONE,
            )
        )

        # Case-insensitive match across title and notes (title matches ranked first)
        results = repo.search("dentist")
        assert [r.id for r in results] == [e1.id, t1.id]

        # Notes-only match
        assert [r.id for r in repo.search("insurance")] == [e1.id]

        # Literal '%' wildcard must not match everything
        assert [r.id for r in repo.search("50%")] == [t1.id]
        assert repo.search("99%") == []


def test_list_for_day_includes_overnight_and_multiday_entries() -> None:
    with Database(":memory:") as db:
        repo = ItemRepository(db)
        overnight = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Overnight maintenance",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 2, 22, 0),
                local_end=datetime(2026, 6, 3, 2, 0),
            )
        )
        same_day = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Morning standup",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 9, 0),
                local_end=datetime(2026, 6, 3, 9, 30),
            )
        )
        repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Next day only",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 4, 9, 0),
                local_end=datetime(2026, 6, 4, 10, 0),
            )
        )
        multiday = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Design Sprint",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 6, 1),
                end_date=date(2026, 6, 5),
            )
        )

        timed, all_day = repo.list_for_day(date(2026, 6, 3))
        assert [i.id for i in timed] == [overnight.id, same_day.id]
        assert [i.id for i in all_day] == [multiday.id]

