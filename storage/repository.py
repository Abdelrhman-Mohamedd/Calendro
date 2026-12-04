"""Repository layer for CRUD operations and week-scoped SQLite queries."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, datetime, time
from pathlib import Path

from core.calendar_logic import week_bounds
from core.clock import Clock, SystemClock
from core.models import (
    DayNote,
    Document,
    Item,
    ItemKind,
    ScheduleKind,
    format_date,
    format_local_dt,
    format_timestamp,
    parse_date,
    parse_local_dt,
)
from core.recurrence import expand_item_occurrences
from core.validation import ValidationError, validate_item
from storage.database import Database

_SELECT_COLUMNS = """
    id, kind, title, notes, completed, schedule_kind,
    local_start, local_end, start_date, end_date,
    category, recurrence_rule, recurrence_until, show_countdown,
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
        category=str(row["category"] or ""),
        recurrence_rule=str(row["recurrence_rule"] or ""),
        recurrence_until=parse_date(row["recurrence_until"]) if row["recurrence_until"] else None,
        show_countdown=bool(row["show_countdown"]),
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
            next_order = 0
            if clean.schedule_kind == ScheduleKind.NONE:
                max_row = self._conn.execute(
                    "SELECT MAX(sort_order) FROM items WHERE kind = 'task' AND schedule_kind = 'none'"
                ).fetchone()
                if max_row is not None and max_row[0] is not None:
                    next_order = int(max_row[0]) + 1
            cursor = self._conn.execute(
                """
                INSERT INTO items (
                    kind, title, notes, completed, schedule_kind,
                    local_start, local_end, start_date, end_date,
                    category, recurrence_rule, recurrence_until, show_countdown,
                    sort_order, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    clean.category,
                    clean.recurrence_rule,
                    format_date(clean.recurrence_until) if clean.recurrence_until else None,
                    1 if clean.show_countdown else 0,
                    next_order,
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
                    category = ?,
                    recurrence_rule = ?,
                    recurrence_until = ?,
                    show_countdown = ?,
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
                    clean.category,
                    clean.recurrence_rule,
                    format_date(clean.recurrence_until) if clean.recurrence_until else None,
                    1 if clean.show_countdown else 0,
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

    def set_task_completed(
        self,
        item_id: int,
        completed: bool,
        *,
        occurrence_date: date | None = None,
    ) -> Item:
        existing = self.get(item_id)
        if existing is None:
            raise LookupError(f"Item {item_id} not found.")
        if existing.kind != ItemKind.TASK:
            raise ValidationError("Only tasks can be marked as completed.")

        updated_at = format_timestamp(self._clock.now())
        if existing.is_recurring and occurrence_date is not None:
            with self._conn:
                if completed:
                    self._conn.execute(
                        """
                        INSERT OR IGNORE INTO item_recurrence_completions (item_id, occurrence_date)
                        VALUES (?, ?)
                        """,
                        (item_id, format_date(occurrence_date)),
                    )
                else:
                    self._conn.execute(
                        """
                        DELETE FROM item_recurrence_completions
                        WHERE item_id = ? AND occurrence_date = ?
                        """,
                        (item_id, format_date(occurrence_date)),
                    )
            return replace(existing, completed=bool(completed), occurrence_date=occurrence_date, updated_at=updated_at)

        with self._conn:
            self._conn.execute(
                "UPDATE items SET completed = ?, updated_at = ? WHERE id = ?",
                (1 if completed else 0, updated_at, item_id),
            )
        return replace(existing, completed=bool(completed), updated_at=updated_at)

    def _recurrence_completions_map(
        self,
        item_ids: list[int],
        start_date: date,
        end_date_exclusive: date,
    ) -> dict[int, set[date]]:
        if not item_ids:
            return {}
        placeholders = ",".join("?" for _ in item_ids)
        rows = self._conn.execute(
            f"""
            SELECT item_id, occurrence_date
            FROM item_recurrence_completions
            WHERE item_id IN ({placeholders})
              AND occurrence_date >= ?
              AND occurrence_date < ?
            """,
            (*item_ids, format_date(start_date), format_date(end_date_exclusive)),
        ).fetchall()
        out: dict[int, set[date]] = {iid: set() for iid in item_ids}
        for r in rows:
            out[int(r["item_id"])].add(parse_date(r["occurrence_date"]))
        return out

    def list_for_range(
        self,
        start_date: date,
        end_date_exclusive: date,
        *,
        category: str | None = None,
    ) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping [start_date, end_date_exclusive), expanding recurrences."""
        from datetime import datetime, time, timedelta

        start_dt = datetime.combine(start_date, time.min)
        end_dt = datetime.combine(end_date_exclusive, time.min)
        cat_filter = (category or "").strip().lower()

        cat_sql = " AND category = ?" if cat_filter else ""
        cat_params: tuple[str, ...] = (cat_filter,) if cat_filter else ()

        timed_rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE schedule_kind = 'timed'
              AND recurrence_rule = ''
              AND local_start < ?
              AND local_end > ?{cat_sql}
            ORDER BY local_start ASC, id ASC
            """,
            (format_local_dt(end_dt), format_local_dt(start_dt), *cat_params),
        ).fetchall()

        all_day_rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE schedule_kind = 'all_day'
              AND recurrence_rule = ''
              AND start_date < ?
              AND end_date > ?{cat_sql}
            ORDER BY start_date ASC, end_date DESC, id ASC
            """,
            (format_date(end_date_exclusive), format_date(start_date), *cat_params),
        ).fetchall()

        timed_items = [_row_to_item(r) for r in timed_rows]
        all_day_items = [_row_to_item(r) for r in all_day_rows]

        # Expand recurring scheduled items overlapping this range
        rec_rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE recurrence_rule != ''
              AND schedule_kind IN ('timed', 'all_day'){cat_sql}
            """,
            cat_params,
        ).fetchall()
        if rec_rows:
            rec_items = [_row_to_item(r) for r in rec_rows]
            rec_ids = [it.id for it in rec_items if it.id is not None]
            # Pad completion lookup window slightly for multi-day spans
            comp_map = self._recurrence_completions_map(
                rec_ids,
                start_date - timedelta(days=7),
                end_date_exclusive + timedelta(days=1),
            )
            for item in rec_items:
                done_dates = comp_map.get(item.id or -1, set())
                occs = expand_item_occurrences(item, start_date, end_date_exclusive, done_dates)
                if item.schedule_kind == ScheduleKind.TIMED:
                    timed_items.extend(occs)
                else:
                    all_day_items.extend(occs)

            timed_items.sort(key=lambda it: (it.local_start or datetime.min, it.id or 0))
            all_day_items.sort(key=lambda it: (it.start_date or date.min, -(it.end_date.toordinal() if it.end_date else 0), it.id or 0))

        return timed_items, all_day_items

    def list_for_week(
        self,
        week_start: date,
        *,
        category: str | None = None,
    ) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping the displayed 7-day week."""
        _start_dt, _end_dt, start_d, end_d = week_bounds(week_start)
        return self.list_for_range(start_d, end_d, category=category)

    def list_for_day(
        self,
        target_date: date,
        *,
        category: str | None = None,
    ) -> tuple[list[Item], list[Item]]:
        """Return (timed_items, all_day_items) overlapping a single calendar day."""
        from datetime import timedelta

        return self.list_for_range(target_date, target_date + timedelta(days=1), category=category)

    def list_unscheduled_tasks(self, *, category: str | None = None) -> list[Item]:
        """Return unscheduled tasks in custom Inbox order (falling back to creation order)."""
        cat_filter = (category or "").strip().lower()
        if cat_filter:
            rows = self._conn.execute(
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM items
                WHERE kind = 'task'
                  AND schedule_kind = 'none'
                  AND category = ?
                ORDER BY sort_order ASC, created_at ASC, id ASC
                """,
                (cat_filter,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM items
                WHERE kind = 'task'
                  AND schedule_kind = 'none'
                ORDER BY sort_order ASC, created_at ASC, id ASC
                """
            ).fetchall()
        return [_row_to_item(r) for r in rows]

    def reorder_unscheduled_tasks(self, ordered_item_ids: list[int]) -> None:
        """Persist custom drag-and-drop Inbox order for unscheduled tasks."""
        if not ordered_item_ids:
            return
        with self._conn:
            for idx, item_id in enumerate(ordered_item_ids):
                self._conn.execute(
                    "UPDATE items SET sort_order = ? WHERE id = ? AND schedule_kind = 'none'",
                    (idx, item_id),
                )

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

    def list_countdown_events(
        self,
        now: datetime,
        *,
        category: str | None = None,
    ) -> list[Item]:
        """Return upcoming/ongoing Events with `show_countdown=True`, ordered soonest first."""
        from datetime import timedelta

        cat_filter = (category or "").strip().lower()
        cat_sql = " AND category = ?" if cat_filter else ""
        cat_params: tuple[str, ...] = (cat_filter,) if cat_filter else ()

        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE kind = 'event'
              AND show_countdown = 1{cat_sql}
            """,
            cat_params,
        ).fetchall()

        today = now.date()
        horizon = today + timedelta(days=366)
        upcoming: list[Item] = []

        for r in rows:
            item = _row_to_item(r)
            if item.is_recurring:
                occs = expand_item_occurrences(item, today, horizon)
                # Pick the single soonest ongoing or future occurrence
                for occ in occs:
                    if occ.schedule_kind == ScheduleKind.TIMED and occ.local_end and occ.local_end > now:
                        upcoming.append(occ)
                        break
                    if occ.schedule_kind == ScheduleKind.ALL_DAY and occ.end_date and occ.end_date > today:
                        upcoming.append(occ)
                        break
            else:
                if item.schedule_kind == ScheduleKind.TIMED and item.local_end and item.local_end > now:
                    upcoming.append(item)
                elif item.schedule_kind == ScheduleKind.ALL_DAY and item.end_date and item.end_date > today:
                    upcoming.append(item)

        def _sort_key(it: Item) -> tuple[datetime, int]:
            if it.schedule_kind == ScheduleKind.TIMED and it.local_start is not None:
                return (it.local_start, it.id or 0)
            if it.start_date is not None:
                return (datetime.combine(it.start_date, time.min), it.id or 0)
            return (datetime.max, it.id or 0)

        upcoming.sort(key=_sort_key)
        return upcoming

    def list_overdue_tasks(self, today: date) -> list[Item]:
        """Return incomplete non-recurring tasks scheduled strictly before `today` (past days)."""
        today_start_dt = format_local_dt(datetime.combine(today, time.min))
        today_str = format_date(today)
        rows = self._conn.execute(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM items
            WHERE kind = 'task'
              AND completed = 0
              AND recurrence_rule = ''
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

    # --- Rich Daily Notes ---

    def get_day_note(self, target_date: date) -> DayNote | None:
        row = self._conn.execute(
            """
            SELECT note_date, content_html, plain_text, updated_at
            FROM day_notes
            WHERE note_date = ?
            """,
            (format_date(target_date),),
        ).fetchone()
        if row is None:
            return None
        return DayNote(
            note_date=parse_date(row["note_date"]),
            content_html=str(row["content_html"]),
            plain_text=str(row["plain_text"]),
            updated_at=str(row["updated_at"]),
        )

    def save_day_note(
        self,
        target_date: date,
        content_html: str,
        plain_text: str,
        *,
        has_rich_blocks: bool = False,
    ) -> DayNote | None:
        """Persist a day's rich document, deleting the row when completely empty."""
        key = format_date(target_date)
        if not plain_text.strip() and not has_rich_blocks:
            self.delete_day_note(target_date)
            return None

        updated_at = format_timestamp(self._clock.now())
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO day_notes (note_date, content_html, plain_text, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(note_date) DO UPDATE SET
                    content_html = excluded.content_html,
                    plain_text = excluded.plain_text,
                    updated_at = excluded.updated_at
                """,
                (key, content_html, plain_text, updated_at),
            )
        return DayNote(
            note_date=target_date,
            content_html=content_html,
            plain_text=plain_text,
            updated_at=updated_at,
        )

    def delete_day_note(self, target_date: date) -> bool:
        with self._conn:
            cursor = self._conn.execute(
                "DELETE FROM day_notes WHERE note_date = ?",
                (format_date(target_date),),
            )
        return cursor.rowcount > 0

    def list_day_note_dates_in_range(
        self,
        start_date: date,
        end_date_exclusive: date,
    ) -> set[date]:
        rows = self._conn.execute(
            """
            SELECT note_date
            FROM day_notes
            WHERE note_date >= ? AND note_date < ?
            """,
            (format_date(start_date), format_date(end_date_exclusive)),
        ).fetchall()
        return {parse_date(r["note_date"]) for r in rows}

    def list_day_notes_in_range(
        self,
        start_date: date,
        end_date_exclusive: date,
    ) -> dict[date, DayNote]:
        """Return {note_date: DayNote} for all rich daily documents in [start_date, end_date_exclusive)."""
        rows = self._conn.execute(
            """
            SELECT note_date, content_html, plain_text, updated_at
            FROM day_notes
            WHERE note_date >= ? AND note_date < ?
            ORDER BY note_date ASC
            """,
            (format_date(start_date), format_date(end_date_exclusive)),
        ).fetchall()
        result: dict[date, DayNote] = {}
        for row in rows:
            d = parse_date(row["note_date"])
            result[d] = DayNote(
                note_date=d,
                content_html=str(row["content_html"]),
                plain_text=str(row["plain_text"]),
                updated_at=str(row["updated_at"]),
            )
        return result

    def search_day_notes(self, query: str, limit: int = 25) -> list[DayNote]:
        """Search daily rich documents offline by plain_text (case-insensitive)."""
        cleaned = query.strip()
        if not cleaned:
            rows = self._conn.execute(
                """
                SELECT note_date, content_html, plain_text, updated_at
                FROM day_notes
                ORDER BY note_date DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            rows = self._conn.execute(
                """
                SELECT note_date, content_html, plain_text, updated_at
                FROM day_notes
                WHERE lower(plain_text) LIKE lower(?) ESCAPE '\\'
                ORDER BY note_date DESC
                LIMIT ?
                """,
                (pattern, limit),
            ).fetchall()
        return [
            DayNote(
                note_date=parse_date(r["note_date"]),
                content_html=str(r["content_html"]),
                plain_text=str(r["plain_text"]),
                updated_at=str(r["updated_at"]),
            )
            for r in rows
        ]

    # --- Inbox-First Rich Documents & Day References ---

    @staticmethod
    def _derive_doc_title(plain_text: str, explicit_title: str = "") -> str:
        if explicit_title.strip():
            return explicit_title.strip()
        for line in plain_text.splitlines():
            cleaned = line.strip()
            if cleaned:
                return cleaned[:120]
        return ""

    def _ref_dates_map(self, doc_ids: list[int]) -> dict[int, tuple[date, ...]]:
        if not doc_ids:
            return {}
        placeholders = ",".join("?" for _ in doc_ids)
        rows = self._conn.execute(
            f"""
            SELECT document_id, ref_date
            FROM document_day_refs
            WHERE document_id IN ({placeholders})
            ORDER BY ref_date ASC
            """,
            tuple(doc_ids),
        ).fetchall()
        grouped: dict[int, list[date]] = {did: [] for did in doc_ids}
        for row in rows:
            grouped[int(row["document_id"])].append(parse_date(row["ref_date"]))
        return {did: tuple(dates) for did, dates in grouped.items()}

    def _rows_to_documents(self, rows: list[sqlite3.Row]) -> list[Document]:
        doc_ids = [int(r["id"]) for r in rows]
        refs_map = self._ref_dates_map(doc_ids)
        result: list[Document] = []
        for r in rows:
            did = int(r["id"])
            result.append(
                Document(
                    id=did,
                    title=str(r["title"]),
                    content_html=str(r["content_html"]),
                    plain_text=str(r["plain_text"]),
                    completed=bool(r["completed"]),
                    pinned=bool(r["pinned"]),
                    sort_order=int(r["sort_order"]),
                    ref_dates=refs_map.get(did, ()),
                    created_at=str(r["created_at"]),
                    updated_at=str(r["updated_at"]),
                )
            )
        return result

    def create_document(
        self,
        title: str = "",
        content_html: str = "",
        plain_text: str = "",
        *,
        ref_date: date | None = None,
    ) -> Document:
        now_str = format_timestamp(self._clock.now())
        derived_title = self._derive_doc_title(plain_text, title)
        with self._conn:
            min_row = self._conn.execute("SELECT MIN(sort_order) FROM documents WHERE completed = 0").fetchone()
            next_order = (int(min_row[0]) - 1) if (min_row is not None and min_row[0] is not None) else 0
            cursor = self._conn.execute(
                """
                INSERT INTO documents (title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, 0, 0, ?, ?, ?)
                """,
                (derived_title, content_html, plain_text, next_order, now_str, now_str),
            )
            doc_id = int(cursor.lastrowid)
            if ref_date is not None:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO document_day_refs (document_id, ref_date, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (doc_id, format_date(ref_date), now_str),
                )
        doc = self.get_document(doc_id)
        assert doc is not None
        return doc

    def get_document(self, doc_id: int) -> Document | None:
        row = self._conn.execute(
            """
            SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
            FROM documents
            WHERE id = ?
            """,
            (doc_id,),
        ).fetchone()
        if row is None:
            return None
        return self._rows_to_documents([row])[0]

    def update_document_content(
        self,
        doc_id: int,
        content_html: str,
        plain_text: str,
        *,
        title: str | None = None,
    ) -> Document:
        existing = self.get_document(doc_id)
        if existing is None:
            raise LookupError(f"Document {doc_id} not found.")
        updated_at = format_timestamp(self._clock.now())
        next_title = (
            self._derive_doc_title(plain_text, title)
            if title is not None
            else self._derive_doc_title(plain_text)
        )
        with self._conn:
            self._conn.execute(
                """
                UPDATE documents
                SET title = ?, content_html = ?, plain_text = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_title, content_html, plain_text, updated_at, doc_id),
            )
        doc = self.get_document(doc_id)
        assert doc is not None
        return doc

    def set_document_completed(self, doc_id: int, completed: bool) -> Document:
        existing = self.get_document(doc_id)
        if existing is None:
            raise LookupError(f"Document {doc_id} not found.")
        updated_at = format_timestamp(self._clock.now())
        with self._conn:
            self._conn.execute(
                "UPDATE documents SET completed = ?, updated_at = ? WHERE id = ?",
                (1 if completed else 0, updated_at, doc_id),
            )
        doc = self.get_document(doc_id)
        assert doc is not None
        return doc

    def set_document_pinned(self, doc_id: int, pinned: bool) -> Document:
        existing = self.get_document(doc_id)
        if existing is None:
            raise LookupError(f"Document {doc_id} not found.")
        updated_at = format_timestamp(self._clock.now())
        with self._conn:
            self._conn.execute(
                "UPDATE documents SET pinned = ?, updated_at = ? WHERE id = ?",
                (1 if pinned else 0, updated_at, doc_id),
            )
        doc = self.get_document(doc_id)
        assert doc is not None
        return doc

    def reorder_documents(self, ordered_doc_ids: list[int]) -> None:
        """Persist custom tab/Inbox order for the given document IDs."""
        if not ordered_doc_ids:
            return
        with self._conn:
            for idx, did in enumerate(ordered_doc_ids):
                self._conn.execute(
                    "UPDATE documents SET sort_order = ? WHERE id = ?",
                    (idx, did),
                )

    def delete_document(self, doc_id: int) -> bool:
        with self._conn:
            self._conn.execute("DELETE FROM document_day_refs WHERE document_id = ?", (doc_id,))
            cursor = self._conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        return cursor.rowcount > 0

    def list_all_documents(self) -> list[Document]:
        """Return every Document (both active Inbox and completed), ordered pinned & custom order first."""
        rows = self._conn.execute(
            """
            SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
            FROM documents
            ORDER BY completed ASC, pinned DESC, sort_order ASC, created_at DESC, id DESC
            """
        ).fetchall()
        return self._rows_to_documents(rows)

    def delete_all_documents(self) -> list[Document]:
        """Delete all Documents and their calendar day references, returning snapshots for batch Undo."""
        snapshots = self.list_all_documents()
        if not snapshots:
            return []
        with self._conn:
            self._conn.execute("DELETE FROM document_day_refs")
            self._conn.execute("DELETE FROM documents")
        return snapshots

    def restore_document(self, snapshot: Document) -> Document:
        """Recreate a deleted Document along with all its calendar day references (for Undo)."""
        now_str = format_timestamp(self._clock.now())
        created_at = snapshot.created_at or now_str
        updated_at = snapshot.updated_at or now_str
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT INTO documents (title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.title,
                    snapshot.content_html,
                    snapshot.plain_text,
                    1 if snapshot.completed else 0,
                    1 if snapshot.pinned else 0,
                    int(snapshot.sort_order),
                    created_at,
                    updated_at,
                ),
            )
            new_id = int(cursor.lastrowid)
            for d in snapshot.ref_dates:
                self._conn.execute(
                    """
                    INSERT OR IGNORE INTO document_day_refs (document_id, ref_date, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (new_id, format_date(d), now_str),
                )
        doc = self.get_document(new_id)
        assert doc is not None
        return doc

    def list_inbox_documents(self) -> list[Document]:
        """Return all active (uncompleted) Documents in Inbox, pinned first then custom sort_order."""
        rows = self._conn.execute(
            """
            SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
            FROM documents
            WHERE completed = 0
            ORDER BY pinned DESC, sort_order ASC, created_at DESC, id DESC
            """
        ).fetchall()
        return self._rows_to_documents(rows)

    def list_completed_documents(self) -> list[Document]:
        """Return all completed Documents ordered most recently updated first."""
        rows = self._conn.execute(
            """
            SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
            FROM documents
            WHERE completed = 1
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()
        return self._rows_to_documents(rows)

    def add_document_reference(self, doc_id: int, ref_date: date) -> bool:
        if self.get_document(doc_id) is None:
            return False
        now_str = format_timestamp(self._clock.now())
        with self._conn:
            cursor = self._conn.execute(
                """
                INSERT OR IGNORE INTO document_day_refs (document_id, ref_date, created_at)
                VALUES (?, ?, ?)
                """,
                (doc_id, format_date(ref_date), now_str),
            )
        return cursor.rowcount > 0

    def remove_document_reference(self, doc_id: int, ref_date: date) -> bool:
        with self._conn:
            cursor = self._conn.execute(
                """
                DELETE FROM document_day_refs
                WHERE document_id = ? AND ref_date = ?
                """,
                (doc_id, format_date(ref_date)),
            )
        return cursor.rowcount > 0

    def move_document_reference(self, doc_id: int, from_date: date, to_date: date) -> bool:
        if from_date == to_date:
            return False
        now_str = format_timestamp(self._clock.now())
        with self._conn:
            deleted = self._conn.execute(
                "DELETE FROM document_day_refs WHERE document_id = ? AND ref_date = ?",
                (doc_id, format_date(from_date)),
            ).rowcount
            if deleted == 0:
                return False
            self._conn.execute(
                """
                INSERT OR IGNORE INTO document_day_refs (document_id, ref_date, created_at)
                VALUES (?, ?, ?)
                """,
                (doc_id, format_date(to_date), now_str),
            )
        return True

    def list_documents_for_day(self, target_date: date) -> list[Document]:
        rows = self._conn.execute(
            """
            SELECT d.id, d.title, d.content_html, d.plain_text, d.completed, d.pinned, d.sort_order, d.created_at, d.updated_at
            FROM documents d
            JOIN document_day_refs r ON r.document_id = d.id
            WHERE r.ref_date = ?
            ORDER BY d.pinned DESC, d.sort_order ASC, r.created_at ASC, d.id ASC
            """,
            (format_date(target_date),),
        ).fetchall()
        return self._rows_to_documents(rows)

    def list_documents_by_date_in_range(
        self,
        start_date: date,
        end_date_exclusive: date,
    ) -> dict[date, list[Document]]:
        rows = self._conn.execute(
            """
            SELECT r.ref_date, d.id, d.title, d.content_html, d.plain_text, d.completed, d.pinned, d.sort_order, d.created_at, d.updated_at
            FROM document_day_refs r
            JOIN documents d ON d.id = r.document_id
            WHERE r.ref_date >= ? AND r.ref_date < ?
            ORDER BY r.ref_date ASC, d.pinned DESC, d.sort_order ASC, r.created_at ASC, d.id ASC
            """,
            (format_date(start_date), format_date(end_date_exclusive)),
        ).fetchall()
        if not rows:
            return {}
        unique_ids = list({int(r["id"]) for r in rows})
        refs_map = self._ref_dates_map(unique_ids)
        grouped: dict[date, list[Document]] = {}
        for r in rows:
            d_key = parse_date(r["ref_date"])
            did = int(r["id"])
            doc = Document(
                id=did,
                title=str(r["title"]),
                content_html=str(r["content_html"]),
                plain_text=str(r["plain_text"]),
                completed=bool(r["completed"]),
                pinned=bool(r["pinned"]),
                sort_order=int(r["sort_order"]),
                ref_dates=refs_map.get(did, ()),
                created_at=str(r["created_at"]),
                updated_at=str(r["updated_at"]),
            )
            grouped.setdefault(d_key, []).append(doc)
        return grouped

    def list_document_ref_dates_in_range(
        self,
        start_date: date,
        end_date_exclusive: date,
    ) -> set[date]:
        rows = self._conn.execute(
            """
            SELECT DISTINCT ref_date
            FROM document_day_refs
            WHERE ref_date >= ? AND ref_date < ?
            """,
            (format_date(start_date), format_date(end_date_exclusive)),
        ).fetchall()
        return {parse_date(r["ref_date"]) for r in rows}

    def search_documents(self, query: str, limit: int = 25) -> list[Document]:
        cleaned = query.strip()
        if not cleaned:
            rows = self._conn.execute(
                """
                SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
                FROM documents
                ORDER BY completed ASC, pinned DESC, sort_order ASC, updated_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            rows = self._conn.execute(
                """
                SELECT id, title, content_html, plain_text, completed, pinned, sort_order, created_at, updated_at
                FROM documents
                WHERE lower(title) LIKE lower(?) ESCAPE '\\'
                   OR lower(plain_text) LIKE lower(?) ESCAPE '\\'
                ORDER BY
                    CASE WHEN lower(title) LIKE lower(?) ESCAPE '\\' THEN 0 ELSE 1 END,
                    completed ASC,
                    pinned DESC,
                    updated_at DESC,
                    id DESC
                LIMIT ?
                """,
                (pattern, pattern, pattern, limit),
            ).fetchall()
        return self._rows_to_documents(rows)

