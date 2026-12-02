"""SQLite schema migrations managed via PRAGMA user_version."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

LATEST_SCHEMA_VERSION = 1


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


MIGRATIONS: dict[int, Callable[[sqlite3.Connection], None]] = {
    1: _migrate_to_v1,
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

    return current

