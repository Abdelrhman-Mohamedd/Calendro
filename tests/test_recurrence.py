"""Tests for native recurrence expansion, per-occurrence task completion, and category filtering."""

from datetime import date, datetime

from core.clock import FixedClock
from core.models import Item, ItemKind, ScheduleKind
from core.recurrence import expand_item_occurrences, format_recurrence_summary
from storage.database import Database
from storage.export import serialize_items_to_ics
from storage.repository import ItemRepository


def test_expand_daily_weekly_monthly_and_yearly_occurrences() -> None:
    # Weekly Mon/Wed/Fri with until date
    weekly = Item(
        id=1,
        kind=ItemKind.EVENT,
        title="Algorithms Class",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 1, 10, 0),  # Monday
        local_end=datetime(2026, 6, 1, 11, 30),
        category="study",
        recurrence_rule="WEEKLY:MO,WE,FR",
        recurrence_until=date(2026, 6, 8),
    )
    occs = expand_item_occurrences(weekly, date(2026, 6, 1), date(2026, 6, 15))
    assert [o.occurrence_date for o in occs] == [
        date(2026, 6, 1),
        date(2026, 6, 3),
        date(2026, 6, 5),
        date(2026, 6, 8),
    ]
    assert format_recurrence_summary(weekly.recurrence_rule, weekly.recurrence_until) == (
        "Weekly (Mon, Wed, Fri) until Jun 8, 2026"
    )

    # Monthly clamping: Jan 31 -> Feb 28 -> Mar 31
    monthly = Item(
        id=2,
        kind=ItemKind.TASK,
        title="Pay Rent",
        schedule_kind=ScheduleKind.ALL_DAY,
        start_date=date(2026, 1, 31),
        end_date=date(2026, 2, 1),
        recurrence_rule="MONTHLY",
    )
    m_occs = expand_item_occurrences(monthly, date(2026, 1, 1), date(2026, 4, 15))
    assert [o.occurrence_date for o in m_occs] == [
        date(2026, 1, 31),
        date(2026, 2, 28),
        date(2026, 3, 31),
    ]

    # Yearly clamping: Feb 29 (2024 leap) -> Feb 28 (2025)
    yearly = Item(
        id=3,
        kind=ItemKind.EVENT,
        title="Leap Anniversary",
        schedule_kind=ScheduleKind.ALL_DAY,
        start_date=date(2024, 2, 29),
        end_date=date(2024, 3, 1),
        recurrence_rule="YEARLY",
    )
    y_occs = expand_item_occurrences(yearly, date(2024, 1, 1), date(2026, 3, 15))
    assert [o.occurrence_date for o in y_occs] == [
        date(2024, 2, 29),
        date(2025, 2, 28),
        date(2026, 2, 28),
    ]


def test_repository_recurring_task_per_occurrence_completion_and_category_filter() -> None:
    clock = FixedClock(datetime(2026, 6, 3, 9, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        habit = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Morning Workout",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 1, 7, 0),
                local_end=datetime(2026, 6, 1, 7, 45),
                category="health",
                recurrence_rule="DAILY",
            )
        )
        study_ev = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Security+ Review",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 14, 0),
                local_end=datetime(2026, 6, 3, 15, 0),
                category="study",
            )
        )
        assert habit.id is not None and study_ev.id is not None

        # Mark ONLY June 2 occurrence completed -> June 1 and June 3 remain incomplete!
        repo.set_task_completed(habit.id, True, occurrence_date=date(2026, 6, 2))

        timed, _ = repo.list_for_range(date(2026, 6, 1), date(2026, 6, 4))
        workouts = [i for i in timed if i.id == habit.id]
        assert len(workouts) == 3
        assert [(w.occurrence_date, w.completed) for w in workouts] == [
            (date(2026, 6, 1), False),
            (date(2026, 6, 2), True),
            (date(2026, 6, 3), False),
        ]

        # Category filter returns only matching items
        health_timed, _ = repo.list_for_range(date(2026, 6, 1), date(2026, 6, 4), category="health")
        assert all(i.category == "health" for i in health_timed)
        assert len(health_timed) == 3

        study_timed, _ = repo.list_for_range(date(2026, 6, 1), date(2026, 6, 4), category="study")
        assert [i.id for i in study_timed] == [study_ev.id]

        # ICS serialization preserves RRULE and CATEGORIES
        ics = serialize_items_to_ics([habit, study_ev])
        assert "RRULE:FREQ=DAILY" in ics
        assert "CATEGORIES:Health" in ics
        assert "CATEGORIES:Study" in ics


def test_event_countdown_formatting_and_repository_query() -> None:
    from core.calendar_logic import format_event_countdown

    now = datetime(2026, 6, 3, 10, 0)
    ev_soon = Item(
        id=1,
        kind=ItemKind.EVENT,
        title="Exam",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 13, 15),
        local_end=datetime(2026, 6, 3, 15, 0),
        show_countdown=True,
    )
    ev_now = Item(
        id=2,
        kind=ItemKind.EVENT,
        title="Live Talk",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 3, 9, 30),
        local_end=datetime(2026, 6, 3, 10, 30),
        show_countdown=True,
    )
    ev_allday = Item(
        id=3,
        kind=ItemKind.EVENT,
        title="Launch Day",
        schedule_kind=ScheduleKind.ALL_DAY,
        start_date=date(2026, 6, 15),
        end_date=date(2026, 6, 16),
        show_countdown=True,
    )
    ev_off = Item(
        id=4,
        kind=ItemKind.EVENT,
        title="No Countdown",
        schedule_kind=ScheduleKind.ALL_DAY,
        start_date=date(2026, 6, 15),
        end_date=date(2026, 6, 16),
        show_countdown=False,
    )
    assert format_event_countdown(ev_soon, now) == "3h 15m"
    assert format_event_countdown(ev_now, now) == "Now"
    assert format_event_countdown(ev_allday, now) == "12d"
    assert format_event_countdown(ev_off, now) == ""

    clock = FixedClock(now)
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        c1 = repo.create(ev_allday)
        c2 = repo.create(ev_soon)
        repo.create(ev_off)
        countdowns = repo.list_countdown_events(now)
        assert [c.id for c in countdowns] == [c2.id, c1.id]


