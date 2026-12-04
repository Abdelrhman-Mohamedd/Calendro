"""SQLite schema migrations managed via PRAGMA user_version."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

LATEST_SCHEMA_VERSION = 8


def _migrate_to_v1(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kind TEXT NOT NULL CHECK (kind IN ('event', 'task')),
            title TEXT NOT NULL CHECK (length(trim(title)) > 0),
            notes TEXT NOT NULL DEFAULT '',
            completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
            schedule_kind TEXT NOT NULL CHECK (schedule_kind IN ('none', 'timed', 'all_day')),
            local_start TEXT,
            local_end TEXT,
            start_date TEXT,
            end_date TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            CHECK (NOT (kind = 'event' AND schedule_kind = 'none')),
            CHECK (NOT (kind = 'event' AND completed = 1)),
            CHECK (
                (
                    schedule_kind = 'none'
                    AND local_start IS NULL
                    AND local_end IS NULL
                    AND start_date IS NULL
                    AND end_date IS NULL
                )
                OR (
                    schedule_kind = 'timed'
                    AND local_start IS NOT NULL
                    AND local_end IS NOT NULL
                    AND local_start < local_end
                    AND start_date IS NULL
                    AND end_date IS NULL
                )
                OR (
                    schedule_kind = 'all_day'
                    AND start_date IS NOT NULL
                    AND end_date IS NOT NULL
                    AND start_date < end_date
                    AND local_start IS NULL
                    AND local_end IS NULL
                )
            )
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_items_timed
        ON items (schedule_kind, local_start, local_end)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_items_all_day
        ON items (schedule_kind, start_date, end_date)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_items_unscheduled
        ON items (schedule_kind, created_at, id)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """
    )


def _migrate_to_v2(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS day_notes (
            note_date TEXT PRIMARY KEY,
            content_html TEXT NOT NULL DEFAULT '',
            plain_text TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
        """
    )


def _migrate_to_v3(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT '',
            content_html TEXT NOT NULL DEFAULT '',
            plain_text TEXT NOT NULL DEFAULT '',
            completed INTEGER NOT NULL DEFAULT 0 CHECK (completed IN (0, 1)),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS document_day_refs (
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            ref_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (document_id, ref_date)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_doc_refs_date
        ON document_day_refs (ref_date, document_id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_documents_inbox
        ON documents (completed, updated_at, id)
        """
    )

    # Migrate any existing v2 day_notes into first-class Inbox documents + day references
    has_day_notes = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='day_notes'"
    ).fetchone()
    if has_day_notes is not None:
        rows = conn.execute(
            "SELECT note_date, content_html, plain_text, updated_at FROM day_notes"
        ).fetchall()
        for note_date, content_html, plain_text, updated_at in rows:
            title = ""
            for line in str(plain_text).splitlines():
                if line.strip():
                    title = line.strip()
                    break
            cur = conn.execute(
                """
                INSERT INTO documents (title, content_html, plain_text, completed, created_at, updated_at)
                VALUES (?, ?, ?, 0, ?, ?)
                """,
                (title, content_html, plain_text, updated_at, updated_at),
            )
            doc_id = cur.lastrowid
            if doc_id is not None:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO document_day_refs (document_id, ref_date, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (doc_id, note_date, updated_at),
                )


def _migrate_to_v4(conn: sqlite3.Connection) -> None:
    cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(documents)").fetchall()
    }
    if "pinned" not in cols:
        conn.execute(
            "ALTER TABLE documents ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1))"
        )
    if "sort_order" not in cols:
        conn.execute(
            "ALTER TABLE documents ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0"
        )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_documents_order
        ON documents (completed, pinned DESC, sort_order ASC, created_at DESC, id DESC)
        """
    )


def _migrate_to_v5(conn: sqlite3.Connection) -> None:
    cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(items)").fetchall()
    }
    if "sort_order" not in cols:
        conn.execute(
            "ALTER TABLE items ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0"
        )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_items_unscheduled_order
        ON items (schedule_kind, sort_order ASC, created_at ASC, id ASC)
        """
    )


def _migrate_to_v6(conn: sqlite3.Connection) -> None:
    cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(items)").fetchall()
    }
    if "category" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN category TEXT NOT NULL DEFAULT ''")
    if "recurrence_rule" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN recurrence_rule TEXT NOT NULL DEFAULT ''")
    if "recurrence_until" not in cols:
        conn.execute("ALTER TABLE items ADD COLUMN recurrence_until TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS item_recurrence_completions (
            item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            occurrence_date TEXT NOT NULL,
            PRIMARY KEY (item_id, occurrence_date)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_items_recurring
        ON items (recurrence_rule, schedule_kind)
        """
    )


def _migrate_to_v7(conn: sqlite3.Connection) -> None:
    cols = {
        str(row[1])
        for row in conn.execute("PRAGMA table_info(items)").fetchall()
    }
    if "show_countdown" not in cols:
        conn.execute(
            "ALTER TABLE items ADD COLUMN show_countdown INTEGER NOT NULL DEFAULT 0 CHECK (show_countdown IN (0, 1))"
        )


def _migrate_to_v8(conn: sqlite3.Connection) -> None:
    _migrate_to_v7(conn)


MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    1: _migrate_to_v1,
    2: _migrate_to_v2,
    3: _migrate_to_v3,
    4: _migrate_to_v4,
    5: _migrate_to_v5,
    6: _migrate_to_v6,
    7: _migrate_to_v7,
    8: _migrate_to_v8,
}


def get_schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("PRAGMA user_version").fetchone()
    return int(row[0]) if row is not None else 0


def run_migrations(conn: sqlite3.Connection) -> int:
    """Apply all pending migrations in order and return the resulting schema version."""
    current = get_schema_version(conn)
    if current > LATEST_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {current} is newer than supported version "
            f"{LATEST_SCHEMA_VERSION}."
        )

    for version in range(current + 1, LATEST_SCHEMA_VERSION + 1):
        migration = MIGRATIONS[version]
        with conn:
            migration(conn)
            conn.execute(f"PRAGMA user_version = {version}")
        current = version

    # Defensive idempotent column guard for databases touched by dev branches at the same version
    with conn:
        _migrate_to_v7(conn)

    return current

