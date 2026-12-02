"""Zero-dependency RFC 5545 (.ics) exporter for Calendro events and tasks."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Iterable

from core.models import Item, ScheduleKind


def _escape_ics_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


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
            if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
                lines.append(f"DTSTART:{item.local_start.strftime('%Y%m%dT%H%M%S')}")
                lines.append(f"DTEND:{item.local_end.strftime('%Y%m%dT%H%M%S')}")
            elif item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
                lines.append(f"DTSTART;VALUE=DATE:{item.start_date.strftime('%Y%m%d')}")
                lines.append(f"DTEND;VALUE=DATE:{item.end_date.strftime('%Y%m%d')}")
            lines.append("END:VEVENT")
        else:
            lines.append("BEGIN:VTODO")
            lines.append(f"UID:{uid}")
            lines.append(f"DTSTAMP:{stamp}")
            lines.append(f"SUMMARY:{_escape_ics_text(item.title)}")
            if item.notes:
                lines.append(f"DESCRIPTION:{_escape_ics_text(item.notes)}")
            lines.append(f"STATUS:{'COMPLETED' if item.completed else 'NEEDS-ACTION'}")
            if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
                lines.append(f"DTSTART:{item.local_start.strftime('%Y%m%dT%H%M%S')}")
                lines.append(f"DUE:{item.local_end.strftime('%Y%m%dT%H%M%S')}")
            elif item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
                lines.append(f"DTSTART;VALUE=DATE:{item.start_date.strftime('%Y%m%d')}")
                lines.append(f"DUE;VALUE=DATE:{item.end_date.strftime('%Y%m%d')}")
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

