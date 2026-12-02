"""Tests for SQLite schema migrations and CHECK constraints."""

import sqlite3

import pytest

from storage.migrations import LATEST_SCHEMA_VERSION, get_schema_version, run_migrations


def test_migrations_create_schema_and_are_idempotent() -> None:
    conn = sqlite3.connect(":memory:")
    assert get_schema_version(conn) == 0

    version = run_migrations(conn)
    assert version == LATEST_SCHEMA_VERSION
    assert get_schema_version(conn) == LATEST_SCHEMA_VERSION

    # Running again should be a clean no-op
    assert run_migrations(conn) == LATEST_SCHEMA_VERSION

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {"items", "app_settings"}.issubset(tables)
    conn.close()


def test_migrations_reject_newer_database_version() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute(f"PRAGMA user_version = {LATEST_SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="newer than supported"):
        run_migrations(conn)
    conn.close()


def test_database_check_constraints_block_invalid_rows() -> None:
    conn = sqlite3.connect(":memory:")
    run_migrations(conn)

    # Unscheduled event must fail CHECK constraint
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """
            INSERT INTO items (kind, title, notes, completed, schedule_kind, created_at, updated_at)
            VALUES ('event', 'Invalid', '', 0, 'none', '2026-06-03T10:00:00', '2026-06-03T10:00:00')
            """
        )

    # Completed event must fail CHECK constraint
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """
            INSERT INTO items (
                kind, title, notes, completed, schedule_kind,
                local_start, local_end, created_at, updated_at
            )
            VALUES (
                'event', 'Invalid', '', 1, 'timed',
                '2026-06-03T09:00', '2026-06-03T10:00',
                '2026-06-03T08:00:00', '2026-06-03T08:00:00'
            )
            """
        )

    # Timed item with end <= start must fail CHECK constraint
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            """
            INSERT INTO items (
                kind, title, notes, completed, schedule_kind,
                local_start, local_end, created_at, updated_at
            )
            VALUES (
                'task', 'Reversed', '', 0, 'timed',
                '2026-06-03T11:00', '2026-06-03T10:00',
                '2026-06-03T08:00:00', '2026-06-03T08:00:00'
            )
            """
        )
    conn.close()

