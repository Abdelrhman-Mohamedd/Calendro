"""Zero-dependency RFC 5545 (.ics) exporter and importer for Calendro events and tasks."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.models import CATEGORY_LABELS, Item, ItemKind, ScheduleKind
from core.recurrence import recurrence_to_ics_rrule


def _escape_ics_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def _unescape_ics_text(value: str) -> str:
    out: list[str] = []
    i = 0
    n = len(value)
    while i < n:
        if value[i] == "\\" and i + 1 < n:
            nxt = value[i + 1]
            if nxt in {"n", "N"}:
                out.append("\n")
            elif nxt in {",", ";", "\\"}:
                out.append(nxt)
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


def _fold_ics_line(line: str) -> str:
    """Fold lines at 75 octets per RFC 5545 Section 3.1."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    parts: list[str] = []
    buf = ""
    limit = 75
    for ch in line:
        candidate = buf + ch
        if len(candidate.encode("utf-8")) > limit:
            parts.append(buf)
            buf = " " + ch
            limit = 75
        else:
            buf = candidate
    if buf:
        parts.append(buf)
    return "\r\n".join(parts)


def _unfold_ics_lines(ics_text: str) -> list[str]:
    """Unfold RFC 5545 continuation lines starting with space or horizontal tab."""
    raw_lines = ics_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    unfolded: list[str] = []
    for line in raw_lines:
        if line and line[0] in {" ", "\t"} and unfolded:
            unfolded[-1] += line[1:]
        else:
            unfolded.append(line)
    return unfolded


def _parse_ics_property(line: str) -> tuple[str, dict[str, str], str] | None:
    """Split an ICS line into (PROP_NAME, {PARAM: VAL}, value), respecting quoted params."""
    in_quotes = False
    colon_idx = -1
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == ":" and not in_quotes:
            colon_idx = idx
            break
    if colon_idx <= 0:
        return None
    left = line[:colon_idx]
    val = line[colon_idx + 1 :]
    parts = left.split(";")
    name = parts[0].strip().upper()
    params: dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k.strip().upper()] = v.strip().strip('"')
    return name, params, val


def _parse_ics_datetime(value: str, params: dict[str, str]) -> tuple[date | datetime | None, bool]:
    """Parse an ICS DATE or DATE-TIME value into (local_naive_dt | date, is_all_day)."""
    raw = value.strip()
    if not raw:
        return None, False

    if params.get("VALUE", "").upper() == "DATE" or (len(raw) == 8 and raw.isdigit()):
        try:
            return datetime.strptime(raw[:8], "%Y%m%d").date(), True
        except ValueError:
            return None, False

    is_utc = raw.endswith("Z")
    core = raw[:-1] if is_utc else raw
    try:
        dt = datetime.strptime(core[:15], "%Y%m%dT%H%M%S")
    except ValueError:
        try:
            return datetime.strptime(core[:8], "%Y%m%d").date(), True
        except ValueError:
            return None, False

    if is_utc:
        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    elif "TZID" in params:
        tzid = params["TZID"]
        try:
            dt = dt.replace(tzinfo=ZoneInfo(tzid)).astimezone().replace(tzinfo=None)
        except (ZoneInfoNotFoundError, ValueError):
            pass

    return dt.replace(second=0, microsecond=0), False


_DUR_RE = re.compile(
    r"^(?P<sign>[+-])?P(?:(?P<weeks>\d+)W|(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<mins>\d+)M)?(?:(?P<secs>\d+)S)?)?)$"
)


def _parse_ics_duration(value: str) -> timedelta | None:
    m = _DUR_RE.match(value.strip().upper())
    if not m:
        return None
    td = timedelta(
        weeks=int(m.group("weeks") or 0),
        days=int(m.group("days") or 0),
        hours=int(m.group("hours") or 0),
        minutes=int(m.group("mins") or 0),
        seconds=int(m.group("secs") or 0),
    )
    if m.group("sign") == "-":
        td = -td
    return td if td > timedelta(0) else None


_RRULE_DAYS = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _expand_rrule_dates(
    start_d: date,
    rrule_str: str,
    *,
    max_occurrences: int = 60,
) -> list[date]:
    """Expand common DAILY / WEEKLY / MONTHLY RRULEs safely (great for timetables & classes)."""
    parts: dict[str, str] = {}
    for token in rrule_str.strip().split(";"):
        if "=" in token:
            k, v = token.split("=", 1)
            parts[k.strip().upper()] = v.strip().upper()

    freq = parts.get("FREQ", "")
    if freq not in {"DAILY", "WEEKLY", "MONTHLY"}:
        return [start_d]

    try:
        interval = max(1, int(parts.get("INTERVAL", "1")))
    except ValueError:
        interval = 1

    count_limit = max_occurrences
    if "COUNT" in parts:
        try:
            count_limit = max(1, min(max_occurrences, int(parts["COUNT"])))
        except ValueError:
            pass

    until_date = start_d + timedelta(days=366)
    if "UNTIL" in parts:
        u_val, _ = _parse_ics_datetime(parts["UNTIL"], {})
        if isinstance(u_val, datetime):
            until_date = u_val.date()
        elif isinstance(u_val, date):
            until_date = u_val

    results: list[date] = []

    if freq == "DAILY":
        cur = start_d
        while cur <= until_date and len(results) < count_limit:
            results.append(cur)
            cur += timedelta(days=interval)
    elif freq == "WEEKLY":
        byday_raw = parts.get("BYDAY", "")
        target_weekdays = sorted(
            {_RRULE_DAYS[d[-2:]] for d in byday_raw.split(",") if len(d) >= 2 and d[-2:] in _RRULE_DAYS}
        )
        if not target_weekdays:
            target_weekdays = [start_d.weekday()]
        week_monday = start_d - timedelta(days=start_d.weekday())
        week_idx = 0
        while len(results) < count_limit and week_idx < 120:
            base_mon = week_monday + timedelta(days=7 * interval * week_idx)
            if base_mon > until_date:
                break
            for wd in target_weekdays:
                cand = base_mon + timedelta(days=wd)
                if cand < start_d:
                    continue
                if cand > until_date or len(results) >= count_limit:
                    break
                results.append(cand)
            week_idx += 1
    elif freq == "MONTHLY":
        y, m, dom = start_d.year, start_d.month, start_d.day
        step = 0
        while len(results) < count_limit and step < 60:
            total_m = (y * 12 + (m - 1)) + step * interval
            ny, nm = divmod(total_m, 12)
            nm += 1
            last_dom = calendar.monthrange(ny, nm)[1]
            cand = date(ny, nm, min(dom, last_dom))
            if cand > until_date:
                break
            results.append(cand)
            step += 1

    return results or [start_d]


def parse_ics_items(ics_text: str) -> list[Item]:
    """Parse RFC 5545 VEVENT and VTODO components into validated Calendro Items."""
    lines = _unfold_ics_lines(ics_text)
    items: list[Item] = []

    in_comp: str | None = None
    in_alarm = False
    props: dict[str, tuple[dict[str, str], str]] = {}

    def _flush_component(comp_type: str, comp_props: dict[str, tuple[dict[str, str], str]]) -> None:
        summary = _unescape_ics_text(comp_props.get("SUMMARY", ({}, ""))[1]).strip()
        if not summary:
            summary = "Untitled Event" if comp_type == "VEVENT" else "Untitled Task"

        desc = _unescape_ics_text(comp_props.get("DESCRIPTION", ({}, ""))[1]).strip()
        loc = _unescape_ics_text(comp_props.get("LOCATION", ({}, ""))[1]).strip()
        notes_parts = [p for p in (f"Location: {loc}" if loc else "", desc) if p]
        notes = "\n\n".join(notes_parts)

        dtstart_entry = comp_props.get("DTSTART")
        dtend_entry = comp_props.get("DTEND") or comp_props.get("DUE")
        dur_entry = comp_props.get("DURATION")
        rrule_val = comp_props.get("RRULE", ({}, ""))[1]
        status = comp_props.get("STATUS", ({}, ""))[1].strip().upper()

        start_val, start_all_day = _parse_ics_datetime(dtstart_entry[1], dtstart_entry[0]) if dtstart_entry else (None, False)
        end_val, end_all_day = _parse_ics_datetime(dtend_entry[1], dtend_entry[0]) if dtend_entry else (None, False)
        dur = _parse_ics_duration(dur_entry[1]) if dur_entry else None

        if comp_type == "VTODO":
            completed = status == "COMPLETED"
            if start_val is None and end_val is None:
                items.append(
                    Item(
                        id=None,
                        kind=ItemKind.TASK,
                        title=summary,
                        notes=notes,
                        completed=completed,
                        schedule_kind=ScheduleKind.NONE,
                    )
                )
                return
            if start_val is None and end_val is not None:
                start_val = end_val
                start_all_day = end_all_day

            if start_all_day and isinstance(start_val, date) and not isinstance(start_val, datetime):
                end_d = (
                    end_val
                    if isinstance(end_val, date) and not isinstance(end_val, datetime) and end_val > start_val
                    else start_val + timedelta(days=1)
                )
                span_days = (end_d - start_val).days
                occ_dates = _expand_rrule_dates(start_val, rrule_val) if rrule_val else [start_val]
                for occ in occ_dates:
                    items.append(
                        Item(
                            id=None,
                            kind=ItemKind.TASK,
                            title=summary,
                            notes=notes,
                            completed=completed,
                            schedule_kind=ScheduleKind.ALL_DAY,
                            start_date=occ,
                            end_date=occ + timedelta(days=max(1, span_days)),
                        )
                    )
                return

            if isinstance(start_val, datetime):
                if isinstance(end_val, datetime) and end_val > start_val:
                    delta = end_val - start_val
                elif dur is not None:
                    delta = dur
                else:
                    delta = timedelta(hours=1)
                occ_dates = _expand_rrule_dates(start_val.date(), rrule_val) if rrule_val else [start_val.date()]
                for occ in occ_dates:
                    s_dt = datetime.combine(occ, start_val.time())
                    items.append(
                        Item(
                            id=None,
                            kind=ItemKind.TASK,
                            title=summary,
                            notes=notes,
                            completed=completed,
                            schedule_kind=ScheduleKind.TIMED,
                            local_start=s_dt,
                            local_end=s_dt + delta,
                        )
                    )
            return

        # VEVENT (must be scheduled)
        if start_val is None:
            return

        if start_all_day and isinstance(start_val, date) and not isinstance(start_val, datetime):
            if isinstance(end_val, date) and not isinstance(end_val, datetime) and end_val > start_val:
                span_days = (end_val - start_val).days
            elif dur is not None and dur.days >= 1:
                span_days = dur.days
            else:
                span_days = 1
            occ_dates = _expand_rrule_dates(start_val, rrule_val) if rrule_val else [start_val]
            for occ in occ_dates:
                items.append(
                    Item(
                        id=None,
                        kind=ItemKind.EVENT,
                        title=summary,
                        notes=notes,
                        completed=False,
                        schedule_kind=ScheduleKind.ALL_DAY,
                        start_date=occ,
                        end_date=occ + timedelta(days=max(1, span_days)),
                    )
                )
            return

        if isinstance(start_val, datetime):
            if isinstance(end_val, datetime) and end_val > start_val:
                delta = end_val - start_val
            elif dur is not None:
                delta = dur
            else:
                delta = timedelta(hours=1)
            occ_dates = _expand_rrule_dates(start_val.date(), rrule_val) if rrule_val else [start_val.date()]
            for occ in occ_dates:
                s_dt = datetime.combine(occ, start_val.time())
                items.append(
                    Item(
                        id=None,
                        kind=ItemKind.EVENT,
                        title=summary,
                        notes=notes,
                        completed=False,
                        schedule_kind=ScheduleKind.TIMED,
                        local_start=s_dt,
                        local_end=s_dt + delta,
                    )
                )

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        upper = stripped.upper()
        if upper == "BEGIN:VALARM":
            in_alarm = True
            continue
        if upper == "END:VALARM":
            in_alarm = False
            continue
        if in_alarm:
            continue
        if upper in {"BEGIN:VEVENT", "BEGIN:VTODO"}:
            in_comp = upper.split(":", 1)[1]
            props = {}
            continue
        if upper in {"END:VEVENT", "END:VTODO"}:
            if in_comp is not None:
                _flush_component(in_comp, props)
            in_comp = None
            props = {}
            continue
        if in_comp is not None:
            parsed = _parse_ics_property(stripped)
            if parsed is not None:
                pname, pparams, pval = parsed
                props[pname] = (pparams, pval)

    return items


def import_items_from_ics(source: Path | str) -> list[Item]:
    """Read and parse an .ics file into Calendro Item instances."""
    text = Path(source).read_text(encoding="utf-8-sig", errors="replace")
    return parse_ics_items(text)


def serialize_items_to_ics(items: Iterable[Item], *, generated_at: datetime | None = None) -> str:
    """Serialize Calendro events (VEVENT) and tasks (VTODO) to RFC 5545 iCalendar text."""
    stamp = (generated_at or datetime.now()).strftime("%Y%m%dT%H%M%S")
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Calendro//Calendro Desktop//EN",
        "CALSCALE:GREGORIAN",
    ]

    for idx, item in enumerate(items, start=1):
        uid = f"calendro-{item.id if item.id is not None else idx}@calendro.local"
        if item.is_event:
            lines.append("BEGIN:VEVENT")
            lines.append(f"UID:{uid}")
            lines.append(f"DTSTAMP:{stamp}")
            lines.append(f"SUMMARY:{_escape_ics_text(item.title)}")
            if item.notes:
                lines.append(f"DESCRIPTION:{_escape_ics_text(item.notes)}")
            if item.category and item.category in CATEGORY_LABELS:
                lines.append(f"CATEGORIES:{CATEGORY_LABELS[item.category]}")
            if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
                lines.append(f"DTSTART:{item.local_start.strftime('%Y%m%dT%H%M%S')}")
                lines.append(f"DTEND:{item.local_end.strftime('%Y%m%dT%H%M%S')}")
            elif item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
                lines.append(f"DTSTART;VALUE=DATE:{item.start_date.strftime('%Y%m%d')}")
                lines.append(f"DTEND;VALUE=DATE:{item.end_date.strftime('%Y%m%d')}")
            rrule = recurrence_to_ics_rrule(item.recurrence_rule, item.recurrence_until)
            if rrule:
                lines.append(f"RRULE:{rrule}")
            lines.append("END:VEVENT")
        else:
            lines.append("BEGIN:VTODO")
            lines.append(f"UID:{uid}")
            lines.append(f"DTSTAMP:{stamp}")
            lines.append(f"SUMMARY:{_escape_ics_text(item.title)}")
            if item.notes:
                lines.append(f"DESCRIPTION:{_escape_ics_text(item.notes)}")
            if item.category and item.category in CATEGORY_LABELS:
                lines.append(f"CATEGORIES:{CATEGORY_LABELS[item.category]}")
            lines.append(f"STATUS:{'COMPLETED' if item.completed else 'NEEDS-ACTION'}")
            if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
                lines.append(f"DTSTART:{item.local_start.strftime('%Y%m%dT%H%M%S')}")
                lines.append(f"DUE:{item.local_end.strftime('%Y%m%dT%H%M%S')}")
            elif item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
                lines.append(f"DTSTART;VALUE=DATE:{item.start_date.strftime('%Y%m%d')}")
                lines.append(f"DUE;VALUE=DATE:{item.end_date.strftime('%Y%m%d')}")
            rrule = recurrence_to_ics_rrule(item.recurrence_rule, item.recurrence_until)
            if rrule:
                lines.append(f"RRULE:{rrule}")
            lines.append("END:VTODO")

    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold_ics_line(line) for line in lines) + "\r\n"


def export_items_to_ics(items: Iterable[Item], destination: Path | str) -> int:
    """Write items to an .ics file and return the number of exported entries."""
    item_list = list(items)
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(serialize_items_to_ics(item_list), encoding="utf-8")
    return len(item_list)

