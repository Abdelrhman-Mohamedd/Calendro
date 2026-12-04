"""Pure weekly calendar calculations: week bounds, overnight splitting, and overlap layout."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable

from core.models import Item, ScheduleKind

MINUTES_PER_DAY = 24 * 60
DEFAULT_MIN_VISUAL_MINUTES = 20


@dataclass(slots=True)
class TimedSegment:
    """A visual block representing one day's slice of a timed event or task."""

    item: Item
    day_index: int
    start_minute: int
    end_minute: int
    continues_before: bool = False
    continues_after: bool = False
    column: int = 0
    column_count: int = 1


@dataclass(slots=True)
class AllDaySpan:
    """A positioned horizontal bar in the all-day section of a week."""

    item: Item
    start_col: int
    end_col: int  # exclusive, 1..7
    row: int = 0
    continues_before: bool = False
    continues_after: bool = False


def week_start_for(target: date, first_weekday: int = 0) -> date:
    """Return the starting date of the 7-day week containing `target`.

    `first_weekday` follows Python's `date.weekday()` convention: 0 = Monday, 6 = Sunday.
    """
    if not 0 <= first_weekday <= 6:
        raise ValueError("first_weekday must be between 0 (Monday) and 6 (Sunday).")
    offset = (target.weekday() - first_weekday) % 7
    return target - timedelta(days=offset)


def week_dates(week_start: date) -> list[date]:
    """Return the 7 consecutive dates for the week beginning at `week_start`."""
    return [week_start + timedelta(days=i) for i in range(7)]


def month_grid_dates(year: int, month: int, first_weekday: int = 0) -> list[date]:
    """Return 35 or 42 consecutive dates forming a full calendar grid for (year, month)."""
    first_of_month = date(year, month, 1)
    last_day_num = calendar.monthrange(year, month)[1]
    last_of_month = date(year, month, last_day_num)

    grid_start = week_start_for(first_of_month, first_weekday)
    last_week_start = week_start_for(last_of_month, first_weekday)
    grid_end = last_week_start + timedelta(days=6)

    total_days = (grid_end - grid_start).days + 1
    return [grid_start + timedelta(days=i) for i in range(total_days)]


def shift_month(target: date, delta_months: int) -> date:
    """Shift `target` by `delta_months`, clamping day to the resulting month's length."""
    zero_based = (target.year * 12 + (target.month - 1)) + delta_months
    new_year, new_month_zero = divmod(zero_based, 12)
    new_month = new_month_zero + 1
    max_day = calendar.monthrange(new_year, new_month)[1]
    return date(new_year, new_month, min(target.day, max_day))


def week_bounds(week_start: date) -> tuple[datetime, datetime, date, date]:
    """Return (start_dt, end_dt, start_date, end_date) for interval-overlap queries."""
    end_date = week_start + timedelta(days=7)
    return (
        datetime.combine(week_start, time.min),
        datetime.combine(end_date, time.min),
        week_start,
        end_date,
    )


def format_event_countdown(item: Item, now: datetime) -> str:
    """Return a concise live countdown label for an Event ('Now', 'Today', '42m', '3h 15m', '1d 4h', '12d', or '')."""
    if not item.is_event or not item.show_countdown:
        return ""
    today = now.date()
    if item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
        if item.start_date <= today < item.end_date:
            return "Today"
        diff_days = (item.start_date - today).days
        if diff_days == 1:
            return "1d"
        if diff_days > 1:
            return f"{diff_days}d"
        return ""
    if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
        if item.local_start <= now < item.local_end:
            return "Now"
        if now >= item.local_end:
            return ""
        total_mins = int((item.local_start - now).total_seconds() // 60)
        if total_mins <= 0:
            return "<1m"
        days, rem_mins = divmod(total_mins, MINUTES_PER_DAY)
        hours, mins = divmod(rem_mins, 60)
        if days >= 2:
            return f"{days}d"
        if days == 1:
            return f"1d {hours}h" if hours > 0 else "1d"
        if hours >= 1:
            return f"{hours}h {mins}m" if mins > 0 else f"{hours}h"
        return f"{mins}m"
    return ""


def current_time_position(now: datetime, week_start: date) -> tuple[int, int] | None:
    """Return (day_index, minute_of_day) if `now` falls inside the displayed week."""
    day_index = (now.date() - week_start).days
    if 0 <= day_index < 7:
        return day_index, now.hour * 60 + now.minute
    return None


def split_timed_item_for_week(item: Item, week_start: date) -> list[TimedSegment]:
    """Split a timed item into per-day segments clipped to the displayed week."""
    if item.schedule_kind != ScheduleKind.TIMED or item.local_start is None or item.local_end is None:
        return []

    week_start_dt = datetime.combine(week_start, time.min)
    week_end_dt = datetime.combine(week_start + timedelta(days=7), time.min)

    if item.local_end <= week_start_dt or item.local_start >= week_end_dt:
        return []

    clipped_start = max(item.local_start, week_start_dt)
    clipped_end = min(item.local_end, week_end_dt)

    segments: list[TimedSegment] = []
    cursor_date = clipped_start.date()
    last_date = (clipped_end - timedelta(minutes=1)).date()

    while cursor_date <= last_date:
        day_start_dt = datetime.combine(cursor_date, time.min)
        day_end_dt = day_start_dt + timedelta(days=1)

        seg_start_dt = max(clipped_start, day_start_dt)
        seg_end_dt = min(clipped_end, day_end_dt)

        start_min = int((seg_start_dt - day_start_dt).total_seconds() // 60)
        end_min = int((seg_end_dt - day_start_dt).total_seconds() // 60)

        if end_min > start_min:
            day_index = (cursor_date - week_start).days
            segments.append(
                TimedSegment(
                    item=item,
                    day_index=day_index,
                    start_minute=start_min,
                    end_minute=end_min,
                    continues_before=item.local_start < day_start_dt,
                    continues_after=item.local_end > day_end_dt,
                )
            )

        cursor_date += timedelta(days=1)

    return segments


def layout_day_segments(
    segments: list[TimedSegment],
    min_visual_minutes: int = DEFAULT_MIN_VISUAL_MINUTES,
) -> list[TimedSegment]:
    """Assign side-by-side column positions to overlapping timed segments in a single day."""
    if not segments:
        return []

    ordered = sorted(
        segments,
        key=lambda seg: (
            seg.start_minute,
            -(seg.end_minute - seg.start_minute),
            seg.item.id if seg.item.id is not None else 0,
            seg.item.title.lower(),
        ),
    )

    def effective_end(seg: TimedSegment) -> int:
        return min(MINUTES_PER_DAY, max(seg.end_minute, seg.start_minute + min_visual_minutes))

    clusters: list[list[TimedSegment]] = []
    current_cluster: list[TimedSegment] = []
    cluster_end = -1

    for seg in ordered:
        if not current_cluster:
            current_cluster = [seg]
            cluster_end = effective_end(seg)
        elif seg.start_minute < cluster_end:
            current_cluster.append(seg)
            cluster_end = max(cluster_end, effective_end(seg))
        else:
            clusters.append(current_cluster)
            current_cluster = [seg]
            cluster_end = effective_end(seg)

    if current_cluster:
        clusters.append(current_cluster)

    result: list[TimedSegment] = []
    for cluster in clusters:
        column_ends: list[int] = []
        for seg in cluster:
            placed_col: int | None = None
            for col_idx, col_end in enumerate(column_ends):
                if col_end <= seg.start_minute:
                    placed_col = col_idx
                    column_ends[col_idx] = effective_end(seg)
                    break
            if placed_col is None:
                placed_col = len(column_ends)
                column_ends.append(effective_end(seg))
            seg.column = placed_col

        total_cols = len(column_ends)
        for seg in cluster:
            seg.column_count = total_cols
            result.append(seg)

    return result


def layout_week_timed_items(
    items: Iterable[Item],
    week_start: date,
    min_visual_minutes: int = DEFAULT_MIN_VISUAL_MINUTES,
) -> dict[int, list[TimedSegment]]:
    """Split and lay out all timed items across the 7 days of the week."""
    by_day: dict[int, list[TimedSegment]] = {day: [] for day in range(7)}
    for item in items:
        for seg in split_timed_item_for_week(item, week_start):
            by_day[seg.day_index].append(seg)

    for day in range(7):
        by_day[day] = layout_day_segments(by_day[day], min_visual_minutes=min_visual_minutes)

    return by_day


def layout_week_all_day_items(items: Iterable[Item], week_start: date) -> list[AllDaySpan]:
    """Clip and pack all-day items into non-overlapping horizontal lanes for the week."""
    week_end = week_start + timedelta(days=7)
    spans: list[AllDaySpan] = []

    for item in items:
        if item.schedule_kind != ScheduleKind.ALL_DAY or item.start_date is None or item.end_date is None:
            continue
        if item.end_date <= week_start or item.start_date >= week_end:
            continue

        clipped_start = max(item.start_date, week_start)
        clipped_end = min(item.end_date, week_end)

        start_col = (clipped_start - week_start).days
        end_col = (clipped_end - week_start).days
        if end_col <= start_col:
            continue

        spans.append(
            AllDaySpan(
                item=item,
                start_col=start_col,
                end_col=end_col,
                continues_before=item.start_date < week_start,
                continues_after=item.end_date > week_end,
            )
        )

    spans.sort(
        key=lambda span: (
            span.start_col,
            -(span.end_col - span.start_col),
            0 if span.item.is_event else 1,
            span.item.id if span.item.id is not None else 0,
            span.item.title.lower(),
        )
    )

    lane_ends: list[int] = []
    for span in spans:
        placed_row: int | None = None
        for row_idx, lane_end in enumerate(lane_ends):
            if lane_end <= span.start_col:
                placed_row = row_idx
                lane_ends[row_idx] = span.end_col
                break
        if placed_row is None:
            placed_row = len(lane_ends)
            lane_ends.append(span.end_col)
        span.row = placed_row

    return spans

