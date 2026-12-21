"""Tests for weekly calculations, overnight splitting, overlap layout, and all-day packing."""

from datetime import date, datetime

from core.calendar_logic import (
    current_time_position,
    layout_week_all_day_items,
    layout_week_timed_items,
    month_grid_dates,
    shift_month,
    split_timed_item_for_week,
    week_dates,
    week_start_for,
)
from core.models import Item, ItemKind, ScheduleKind


def test_week_start_saturday_monday_and_sunday() -> None:
    # 2026-06-03 is a Wednesday
    wed = date(2026, 6, 3)
    sat_start = week_start_for(wed, first_weekday=5)
    assert sat_start == date(2026, 5, 30)  # Saturday
    sat_week = week_dates(sat_start)
    assert sat_week[0] == date(2026, 5, 30) and sat_week[0].weekday() == 5  # Saturday
    assert sat_week[-1] == date(2026, 6, 5) and sat_week[-1].weekday() == 4  # Friday
    assert week_start_for(date(2026, 5, 30), first_weekday=5) == date(2026, 5, 30)
    assert week_start_for(date(2026, 6, 5), first_weekday=5) == date(2026, 5, 30)
    assert week_start_for(date(2026, 6, 6), first_weekday=5) == date(2026, 6, 6)

    assert week_start_for(wed, first_weekday=0) == date(2026, 6, 1)  # Monday
    assert week_start_for(wed, first_weekday=6) == date(2026, 5, 31)  # Sunday


def test_current_time_position_visibility() -> None:
    week_start = date(2026, 6, 1)
    assert current_time_position(datetime(2026, 6, 3, 14, 30), week_start) == (2, 870)
    assert current_time_position(datetime(2026, 5, 31, 23, 59), week_start) is None
    assert current_time_position(datetime(2026, 6, 8, 0, 0), week_start) is None


def test_overnight_splitting_within_and_across_week_boundaries() -> None:
    week_start = date(2026, 6, 1)  # Mon

    # Overnight Mon 22:00 -> Tue 02:30
    overnight = Item(
        id=1,
        kind=ItemKind.EVENT,
        title="Overnight deploy",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 1, 22, 0),
        local_end=datetime(2026, 6, 2, 2, 30),
    )
    segs = split_timed_item_for_week(overnight, week_start)
    assert len(segs) == 2
    assert (segs[0].day_index, segs[0].start_minute, segs[0].end_minute) == (0, 22 * 60, 24 * 60)
    assert segs[0].continues_before is False and segs[0].continues_after is True
    assert (segs[1].day_index, segs[1].start_minute, segs[1].end_minute) == (1, 0, 150)
    assert segs[1].continues_before is True and segs[1].continues_after is False

    # Overnight crossing from previous week Sun 23:00 -> Mon 01:00
    cross_prev = Item(
        id=2,
        kind=ItemKind.EVENT,
        title="Late Sunday",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 5, 31, 23, 0),
        local_end=datetime(2026, 6, 1, 1, 0),
    )
    segs_prev = split_timed_item_for_week(cross_prev, week_start)
    assert len(segs_prev) == 1
    assert (segs_prev[0].day_index, segs_prev[0].start_minute, segs_prev[0].end_minute) == (0, 0, 60)
    assert segs_prev[0].continues_before is True and segs_prev[0].continues_after is False

    # Ends exactly at midnight -> should not create an empty next-day segment
    exact_midnight = Item(
        id=3,
        kind=ItemKind.EVENT,
        title="Ends at midnight",
        schedule_kind=ScheduleKind.TIMED,
        local_start=datetime(2026, 6, 1, 21, 0),
        local_end=datetime(2026, 6, 2, 0, 0),
    )
    segs_mid = split_timed_item_for_week(exact_midnight, week_start)
    assert len(segs_mid) == 1
    assert (segs_mid[0].day_index, segs_mid[0].start_minute, segs_mid[0].end_minute) == (0, 21 * 60, 24 * 60)
    assert segs_mid[0].continues_after is False


def test_overlapping_timed_items_layout_side_by_side() -> None:
    week_start = date(2026, 6, 1)
    items = [
        Item(
            id=1,
            kind=ItemKind.EVENT,
            title="A",
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 2, 9, 0),
            local_end=datetime(2026, 6, 2, 11, 0),
        ),
        Item(
            id=2,
            kind=ItemKind.EVENT,
            title="B",
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 2, 9, 30),
            local_end=datetime(2026, 6, 2, 10, 30),
        ),
        Item(
            id=3,
            kind=ItemKind.TASK,
            title="C",
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 2, 10, 30),
            local_end=datetime(2026, 6, 2, 11, 30),
        ),
        Item(
            id=4,
            kind=ItemKind.EVENT,
            title="D (separate cluster)",
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 2, 14, 0),
            local_end=datetime(2026, 6, 2, 15, 0),
        ),
    ]

    laid_out = layout_week_timed_items(items, week_start)
    tue = {seg.item.title: seg for seg in laid_out[1]}

    # A, B, C form one 2-column cluster (C reuses B's column at 10:30!)
    assert tue["A"].column_count == 2
    assert tue["B"].column_count == 2
    assert tue["C"].column_count == 2
    assert tue["A"].column == 0
    assert tue["B"].column == 1
    assert tue["C"].column == 1

    # D is independent and gets full width
    assert tue["D (separate cluster)"].column == 0
    assert tue["D (separate cluster)"].column_count == 1


def test_all_day_exclusive_end_dates_and_lane_packing() -> None:
    week_start = date(2026, 6, 1)  # Mon
    items = [
        Item(
            id=1,
            kind=ItemKind.EVENT,
            title="Birthday",
            schedule_kind=ScheduleKind.ALL_DAY,
            start_date=date(2026, 6, 3),
            end_date=date(2026, 6, 4),  # exclusive -> Wed only (col 2..3)
        ),
        Item(
            id=2,
            kind=ItemKind.EVENT,
            title="Trip",
            schedule_kind=ScheduleKind.ALL_DAY,
            start_date=date(2026, 5, 31),
            end_date=date(2026, 6, 5),  # clipped to Mon..Thu (col 0..4)
        ),
        Item(
            id=3,
            kind=ItemKind.TASK,
            title="Friday review",
            schedule_kind=ScheduleKind.ALL_DAY,
            start_date=date(2026, 6, 5),
            end_date=date(2026, 6, 6),  # Fri (col 4..5) -> shares row 0 with Trip!
        ),
    ]

    spans = {s.item.title: s for s in layout_week_all_day_items(items, week_start)}
    assert (spans["Trip"].start_col, spans["Trip"].end_col, spans["Trip"].row) == (0, 4, 0)
    assert spans["Trip"].continues_before is True and spans["Trip"].continues_after is False

    assert (spans["Birthday"].start_col, spans["Birthday"].end_col, spans["Birthday"].row) == (2, 3, 1)
    assert (spans["Friday review"].start_col, spans["Friday review"].end_col, spans["Friday review"].row) == (4, 5, 0)


def test_month_grid_dates_and_shift_month() -> None:
    # Dec 2026 starts on Tuesday, ends on Thursday -> 5 rows (35 days) starting Mon Nov 30 or Sun Nov 29
    grid_mon = month_grid_dates(2026, 12, first_weekday=0)
    assert len(grid_mon) == 35
    assert grid_mon[0] == date(2026, 11, 30)
    assert grid_mon[-1] == date(2027, 1, 3)

    grid_sat = month_grid_dates(2026, 12, first_weekday=5)
    assert len(grid_sat) == 35
    assert grid_sat[0] == date(2026, 11, 28) and grid_sat[0].weekday() == 5  # Saturday
    assert grid_sat[-1] == date(2027, 1, 1) and grid_sat[-1].weekday() == 4  # Friday

    grid_sun = month_grid_dates(2026, 12, first_weekday=6)
    assert len(grid_sun) == 35
    assert grid_sun[0] == date(2026, 11, 29)
    assert grid_sun[-1] == date(2027, 1, 2)

    # Shift month clamps end-of-month safely (Jan 31 -> Feb 28 in non-leap year)
    assert shift_month(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert shift_month(date(2026, 1, 15), -1) == date(2025, 12, 15)

