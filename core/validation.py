"""Input validation and domain invariants for Calendro items."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

from core.models import CATEGORY_LABELS, Item, ItemKind, ScheduleKind
from core.recurrence import normalize_recurrence_rule

MAX_TITLE_LENGTH = 200
MAX_NOTES_LENGTH = 10_000


class ValidationError(ValueError):
    """Raised when an item violates Calendro's domain or input validation rules."""


def validate_item(item: Item) -> Item:
    """Validate and normalize an Item, returning a clean copy."""
    if not isinstance(item.kind, ItemKind):
        raise ValidationError("Item kind must be 'event' or 'task'.")
    if not isinstance(item.schedule_kind, ScheduleKind):
        raise ValidationError("Schedule kind must be 'none', 'timed', or 'all_day'.")

    title = item.title.strip()
    if not title:
        raise ValidationError("Title is required.")
    if len(title) > MAX_TITLE_LENGTH:
        raise ValidationError(f"Title cannot exceed {MAX_TITLE_LENGTH} characters.")

    notes = (item.notes or "").strip()
    if len(notes) > MAX_NOTES_LENGTH:
        raise ValidationError(f"Notes cannot exceed {MAX_NOTES_LENGTH} characters.")

    completed = bool(item.completed)

    if item.kind == ItemKind.EVENT:
        if item.schedule_kind == ScheduleKind.NONE:
            raise ValidationError("Events must have a timed or all-day schedule.")
        if completed:
            raise ValidationError("Events cannot be marked as completed.")

    local_start = item.local_start
    local_end = item.local_end
    start_date = item.start_date
    end_date = item.end_date

    if item.schedule_kind == ScheduleKind.NONE:
        if any(v is not None for v in (local_start, local_end, start_date, end_date)):
            raise ValidationError("Unscheduled tasks cannot have date or time values.")
    elif item.schedule_kind == ScheduleKind.TIMED:
        if start_date is not None or end_date is not None:
            raise ValidationError("Timed items cannot have all-day start or end dates.")
        if not isinstance(local_start, datetime) or not isinstance(local_end, datetime):
            raise ValidationError("Timed items require both a start and end date-time.")
        if local_start.tzinfo is not None or local_end.tzinfo is not None:
            raise ValidationError("Timed items must use naive local wall-clock times.")
        local_start = local_start.replace(second=0, microsecond=0)
        local_end = local_end.replace(second=0, microsecond=0)
        if local_end <= local_start:
            raise ValidationError("End date and time must be after start date and time.")
    elif item.schedule_kind == ScheduleKind.ALL_DAY:
        if local_start is not None or local_end is not None:
            raise ValidationError("All-day items cannot have timed start or end values.")
        if not isinstance(start_date, date) or isinstance(start_date, datetime):
            raise ValidationError("All-day items require a valid start date.")
        if not isinstance(end_date, date) or isinstance(end_date, datetime):
            raise ValidationError("All-day items require a valid exclusive end date.")
        if end_date <= start_date:
            raise ValidationError("All-day end date must be after start date.")

    category = (item.category or "").strip().lower()
    if category not in CATEGORY_LABELS:
        raise ValidationError(f"Unknown category '{category}'.")

    recurrence_rule = normalize_recurrence_rule(item.recurrence_rule)
    recurrence_until = item.recurrence_until
    if item.schedule_kind == ScheduleKind.NONE:
        recurrence_rule = ""
        recurrence_until = None
    elif recurrence_until is not None and (
        not isinstance(recurrence_until, date) or isinstance(recurrence_until, datetime)
    ):
        raise ValidationError("Recurrence end date must be a valid date.")

    show_countdown = bool(item.show_countdown) if item.kind == ItemKind.EVENT else False

    return replace(
        item,
        title=title,
        notes=notes,
        completed=completed,
        local_start=local_start,
        local_end=local_end,
        start_date=start_date,
        end_date=end_date,
        category=category,
        recurrence_rule=recurrence_rule,
        recurrence_until=recurrence_until,
        show_countdown=show_countdown,
    )

