"""Repository layer for CRUD operations and week-scoped SQLite queries."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, datetime, time
from pathlib import Path

from core.calendar_logic import week_bounds
from core.clock import Clock, SystemClock
from core.models import (
    Item,
    ItemKind,
    ScheduleKind,
    format_date,
    format_local_dt,
    format_timestamp,
    parse_date,
    parse_local_dt,
)
from core.validation import ValidationError, validate_item
from storage.database import Database

_SELECT_COLUMNS = """
    id, kind, title, notes, completed, schedule_kind,
    local_start, local_end, start_date, end_date,
    created_at, updated_at
"""


def _row_to_item(row: sqlite3.Row) -> Item:
    return Item(
        id=int(row["id"]),
        kind=ItemKind(row["kind"]),
        title=row["title"],
        notes=row["notes"],
        completed=bool(row["completed"]),
        schedule_kind=ScheduleKind(row["schedule_kind"]),
        local_start=parse_local_dt(row["local_start"]) if row["local_start"] else None,
        local_end=parse_local_dt(row["local_end"]) if row["local_end"] else None,
        start_date=parse_date(row["start_date"]) if row["start_date"] else None,
        end_date=parse_date(row["end_date"]) if row["end_date"] else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class ItemRepository:
    """Parameterized SQLite repository for Calendro events, tasks, and settings."""

    def __init__(self, database: Database, clock: Clock | None = None) -> None:
        self._db = database
        self._clock: Clock = clock if clock is not None else SystemClock()

    @property
    def _conn(self) -> sqlite3.Connection:
        return self._db.connection

    def create(self, item: Item) -> Item:
        clean = validate_item(item)
        now_str = format_timestamp(self._clock.now())
        created_at = clean.created_at or now_str
        updated_at = now_str

        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO items (
                    kind, title, notes, completed, schedule_kind,
                    local_start, local_end, start_date, end_date,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean.kind.value,
                    clean.title,
                    clean.notes,
                    1 if clean.completed else 0,
                    clean.schedule_kind.value,
                    format_local_dt(clean.local_start) if clean.local_start else None,
                    format_local_dt(clean.local_end) if clean.local_end else None,
                    format_date(clean.start_date) if clean.start_date else None,
                    format_date(clean.end_date) if clean.end_date else None,
                    created_at,
                    updated_at,
                ),
            )
            item_id = cursor.lastrowid

        return replace(
            clean,
            id=int(item_id) if item_id is not None else None,
            created_at=created_at,
            updated_at=updated_at,
        )

    def update(self, item: Item) -> Item:
        if item.id is None:
            raise ValidationError("Cannot update an item without an id.")
        clean = validate_item(item)
        updated_at = format_timestamp(self._clock.now())

        with self._conn:
            cursor = self._conn.execute(
                """
                UPDATE items
                SET kind = ?,
                    title = ?,
                    notes = ?,
                    completed = ?,
                    schedule_kind = ?,
                    local_start = ?,
                    local_end = ?,
                    start_date = ?,
                    end_date = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    clean.kind.value,
                    clean.title,
                    clean.notes,
                    1 if clean.completed else 0,
                    clean.schedule_kind.value,
                    format_local_dt(clean.local_start) if clean.local_start else None,
                    format_local_dt(clean.local_end) if clean.local_end else None,
                    format_date(clean.start_date) if clean.start_date else None,
                    format_date(clean.end_date) if clean.end_date else None,
                    updated_at,
                    clean.id,
                ),
            )
            if cursor.rowcount == 0:
                raise LookupError(f"Item {clean.id} not found.")

        existing = self.get(clean.id)
        if existing is None:
            raise LookupError(f"Item {clean.id} not found after update.")
        return existing

    def delete(self, item_id: int) -> bool:
        with self._conn:
            cursor = self._conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
        return cursor.rowcount > 0

    def get(self, item_id: int) -> Item | None:
        row = self._conn.execute(
            f"SELECT {_SELECT_COLUMNS} FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        return _row_to_item(row) if row is not None else None

    def set_task_completed(self, item_id: int, completed: bool) -> Item:
        existing = self.get(item_id)
        if existing is None:
            raise LookupError(f"Item {item_id} not found.")
        if existing.kind != ItemKind.TASK:
            raise ValidationError("Only tasks can be marked as completed.")

        updated_at = format_timestamp(self._clock.now())
        with self._conn:
            self._conn.execute(
                "UPDATE items SET completed = ?, updated_at = ? WHERE id = ?",
                (1 if completed else 0, updated_at, item_id),
            )
        return replace(existing, completed=bool(completed), updated_at=updated_at)

    def list_for_range(
        self,
        start_date: date,
        end_date_exclusive: date,
    ) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping [start_date, end_date_exclusive)."""
        from datetime import datetime, time

        start_dt = datetime.combine(start_date, time.min)
        end_dt = datetime.combine(end_date_exclusive, time.min)

        timed_rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE schedule_kind = 'timed'
              AND local_start < ?
              AND local_end > ?
            ORDER BY local_start ASC, id ASC
            """,
            (format_local_dt(end_dt), format_local_dt(start_dt)),
        ).fetchall()

        all_day_rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE schedule_kind = 'all_day'
              AND start_date < ?
              AND end_date > ?
            ORDER BY start_date ASC, end_date DESC, id ASC
            """,
            (format_date(end_date_exclusive), format_date(start_date)),
        ).fetchall()

        return [_row_to_item(r) for r in timed_rows], [_row_to_item(r) for r in all_day_rows]

    def list_for_week(self, week_start: date) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping the displayed 7-day week."""
        _start_dt, _end_dt, start_d, end_d = week_bounds(week_start)
        return self.list_for_range(start_d, end_d)

    def list_for_day(self, target_date: date) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping a single calendar day."""
        from datetime import timedelta

        return self.list_for_range(target_date, target_date + timedelta(days=1))

    def list_unscheduled_tasks(self) -> list[Item]:
        """Return unscheduled tasks in deterministic creation order."""
        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE kind = 'task'
              AND schedule_kind = 'none'
            ORDER BY created_at ASC, id ASC
            """
        ).fetchall()
        return [_row_to_item(r) for r in rows]

    def list_all(self) -> list[Item]:
        """Return all stored events and tasks ordered cleanly for export."""
        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            ORDER BY COALESCE(local_start, start_date, created_at) ASC, id ASC
            """
        ).fetchall()
        return [_row_to_item(r) for r in rows]

    def list_overdue_tasks(self, today: date) -> list[Item]:
        """Return incomplete tasks scheduled strictly before `today` (past days)."""
        today_start_dt = format_local_dt(datetime.combine(today, time.min))
        today_str = format_date(today)
        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE kind = 'task'
              AND completed = 0
              AND (
                  (schedule_kind = 'timed' AND local_end <= ?)
                  OR (schedule_kind = 'all_day' AND end_date <= ?)
              )
            ORDER BY COALESCE(local_start, start_date) ASC, id ASC
            """,
            (today_start_dt, today_str),
        ).fetchall()
        return [_row_to_item(r) for r in rows]

    def backup_to(self, destination: Path | str) -> Path:
        """Create a consistent SQLite online backup of the local database."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(dest)) as target_conn:
            self._conn.backup(target_conn)
        return dest

    def restore_from(self, source: Path | str) -> None:
        """Validate a backup SQLite database and restore it safely into the active DB."""
        from storage.migrations import run_migrations

        src = Path(source)
        if not src.is_file():
            raise FileNotFoundError(f"Backup file not found: {src}")

        with sqlite3.connect(str(src)) as src_conn:
            table_check = src_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='items'"
            ).fetchone()
            if table_check is None:
                raise ValidationError("Selected file is not a valid Calendro backup database.")
            src_conn.backup(self._conn)

        self._conn.row_factory = sqlite3.Row
        run_migrations(self._conn)

    def search(self, query: str, limit: int = 50) -> list[Item]:
        """Search items offline across title and notes (case-insensitive)."""
        cleaned = query.strip()
        if not cleaned:
            rows = self._conn.execute(
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM items
                ORDER BY
                    CASE schedule_kind
                        WHEN 'timed' THEN 0
                        WHEN 'all_day' THEN 1
                        ELSE 2
                    END,
                    COALESCE(local_start, start_date, created_at) DESC,
                    id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [_row_to_item(r) for r in rows]

        escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE lower(title) LIKE lower(?) ESCAPE '\\'
               OR lower(notes) LIKE lower(?) ESCAPE '\\'
            ORDER BY
                CASE WHEN lower(title) LIKE lower(?) ESCAPE '\\' THEN 0 ELSE 1 END,
                COALESCE(local_start, start_date, created_at) ASC,
                id ASC
            LIMIT ?
            """,
            (pattern, pattern, pattern, limit),
        ).fetchall()
        return [_row_to_item(r) for r in rows]

    def get_setting(self, key: str, default: str = "") -> str:
        row = self._conn.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO app_settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

