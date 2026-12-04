"""Native recurrence expansion engine (DAILY, WEEKLY, MONTHLY, YEARLY) for Calendro items."""

from __future__ import annotations

import calendar
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from core.models import Item, ScheduleKind

WEEKDAY_CODES: tuple[str, ...] = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WEEKDAY_SHORT: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
CODE_TO_WEEKDAY: dict[str, int] = {code: idx for idx, code in enumerate(WEEKDAY_CODES)}


def normalize_recurrence_rule(rule: str) -> str:
    """Validate and canonicalize a recurrence rule string (or return '' if empty)."""
    raw = (rule or "").strip().upper()
    if not raw:
        return ""
    if raw in {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}:
        return raw
    if raw.startswith("WEEKLY:"):
        days_part = raw.split(":", 1)[1]
        codes = [c.strip() for c in days_part.split(",") if c.strip() in CODE_TO_WEEKDAY]
        # Deduplicate in Mon..Sun order
        ordered = [c for c in WEEKDAY_CODES if c in set(codes)]
        return f"WEEKLY:{','.join(ordered)}" if ordered else "WEEKLY"
    return ""


def parse_recurrence_rule(rule: str) -> tuple[str, list[int]]:
    """Return (freq, weekday_indices) where freq is '', 'DAILY', 'WEEKLY', 'MONTHLY', or 'YEARLY'."""
    norm = normalize_recurrence_rule(rule)
    if not norm:
        return "", []
    if norm.startswith("WEEKLY:"):
        codes = norm.split(":", 1)[1].split(",")
        return "WEEKLY", [CODE_TO_WEEKDAY[c] for c in codes if c in CODE_TO_WEEKDAY]
    return norm, []


def format_recurrence_summary(rule: str, until: date | None = None) -> str:
    """Return a concise human-readable recurrence label for tooltips & badges."""
    freq, weekdays = parse_recurrence_rule(rule)
    if not freq:
        return ""
    if freq == "DAILY":
        base = "Daily"
    elif freq == "WEEKLY":
        if weekdays:
            base = "Weekly (" + ", ".join(WEEKDAY_SHORT[w] for w in weekdays) + ")"
        else:
            base = "Weekly"
    elif freq == "MONTHLY":
        base = "Monthly"
    elif freq == "YEARLY":
        base = "Yearly"
    else:
        return ""
    if until is not None:
        return f"{base} until {until.strftime('%b %d, %Y').replace(' 0', ' ')}"
    return base


def recurrence_to_ics_rrule(rule: str, until: date | None = None) -> str:
    """Convert a Calendro recurrence_rule into an RFC 5545 RRULE value."""
    freq, weekdays = parse_recurrence_rule(rule)
    if not freq:
        return ""
    parts = [f"FREQ={freq}"]
    if freq == "WEEKLY" and weekdays:
        parts.append("BYDAY=" + ",".join(WEEKDAY_CODES[w] for w in weekdays))
    if until is not None:
        parts.append(f"UNTIL={until.strftime('%Y%m%d')}T235959")
    return ";".join(parts)


def expand_item_occurrences(
    item: Item,
    range_start: date,
    range_end_exclusive: date,
    completed_dates: set[date] | None = None,
) -> list[Item]:
    """Expand a recurring scheduled Item into concrete occurrences overlapping [range_start, range_end_exclusive)."""
    freq, weekdays = parse_recurrence_rule(item.recurrence_rule)
    if not freq or not item.is_scheduled:
        return [item]

    if item.schedule_kind == ScheduleKind.TIMED:
        if item.local_start is None or item.local_end is None:
            return []
        anchor_date = item.local_start.date()
        duration = item.local_end - item.local_start
        span_days = max(0, (item.local_end - timedelta(seconds=1)).date().toordinal() - anchor_date.toordinal())
    elif item.schedule_kind == ScheduleKind.ALL_DAY:
        if item.start_date is None or item.end_date is None:
            return []
        anchor_date = item.start_date
        duration = item.end_date - item.start_date
        span_days = max(0, (item.end_date - item.start_date).days - 1)
    else:
        return []

    last_possible = range_end_exclusive - timedelta(days=1)
    if item.recurrence_until is not None and item.recurrence_until < last_possible:
        last_possible = item.recurrence_until
    if last_possible < anchor_date:
        return []

    # An occurrence starting up to `span_days` before `range_start` can still overlap `range_start`
    earliest_start = max(anchor_date, range_start - timedelta(days=span_days))
    if earliest_start > last_possible:
        return []

    occ_dates: list[date] = []

    if freq == "DAILY":
        cur = earliest_start
        while cur <= last_possible:
            occ_dates.append(cur)
            cur += timedelta(days=1)
    elif freq == "WEEKLY":
        target_wds = weekdays if weekdays else [anchor_date.weekday()]
        cur = earliest_start
        while cur <= last_possible:
            if cur.weekday() in target_wds:
                occ_dates.append(cur)
            cur += timedelta(days=1)
    elif freq == "MONTHLY":
        y, m = earliest_start.year, earliest_start.month
        # Step back 1 month safely to avoid missing boundary dates
        if m == 1:
            y, m = y - 1, 12
        else:
            m -= 1
        while True:
            last_dom = calendar.monthrange(y, m)[1]
            cand = date(y, m, min(anchor_date.day, last_dom))
            if cand > last_possible:
                break
            if cand >= earliest_start:
                occ_dates.append(cand)
            if m == 12:
                y, m = y + 1, 1
            else:
                m += 1
    elif freq == "YEARLY":
        for y in range(earliest_start.year - 1, last_possible.year + 1):
            last_dom = calendar.monthrange(y, anchor_date.month)[1]
            cand = date(y, anchor_date.month, min(anchor_date.day, last_dom))
            if earliest_start <= cand <= last_possible:
                occ_dates.append(cand)

    done_set = completed_dates or set()
    range_start_dt = datetime.combine(range_start, time.min)
    range_end_dt = datetime.combine(range_end_exclusive, time.min)

    expanded: list[Item] = []
    for occ_d in occ_dates:
        occ_completed = (occ_d in done_set) if item.is_task else False
        if item.schedule_kind == ScheduleKind.TIMED and item.local_start is not None:
            s_dt = datetime.combine(occ_d, item.local_start.time())
            e_dt = s_dt + duration
            if s_dt < range_end_dt and e_dt > range_start_dt:
                expanded.append(
                    replace(
                        item,
                        local_start=s_dt,
                        local_end=e_dt,
                        completed=occ_completed,
                        occurrence_date=occ_d,
                    )
                )
        elif item.schedule_kind == ScheduleKind.ALL_DAY:
            s_d = occ_d
            e_d = occ_d + duration
            if s_d < range_end_exclusive and e_d > range_start:
                expanded.append(
                    replace(
                        item,
                        start_date=s_d,
                        end_date=e_d,
                        completed=occ_completed,
                        occurrence_date=occ_d,
                    )
                )

    return expanded

