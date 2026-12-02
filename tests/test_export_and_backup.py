"""Tests for RFC 5545 .ics export and SQLite online backup/restore."""

from datetime import date, datetime
from pathlib import Path

import pytest

from core.models import Item, ItemKind, ScheduleKind
from core.validation import ValidationError
from storage.database import Database
from storage.export import export_items_to_ics, serialize_items_to_ics
from storage.repository import ItemRepository


def test_serialize_and_export_ics_events_and_tasks(tmp_path: Path) -> None:
    items = [
        Item(
            id=1,
            kind=ItemKind.EVENT,
            title="Standup, Team; Sync",
            notes="Line 1\nLine 2",
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 3, 9, 0),
            local_end=datetime(2026, 6, 3, 9, 30),
        ),
        Item(
            id=2,
            kind=ItemKind.EVENT,
            title="Birthday",
            schedule_kind=ScheduleKind.ALL_DAY,
            start_date=date(2026, 6, 3),
            end_date=date(2026, 6, 4),
        ),
        Item(
            id=3,
            kind=ItemKind.TASK,
            title="Ship v1",
            completed=True,
            schedule_kind=ScheduleKind.TIMED,
            local_start=datetime(2026, 6, 3, 14, 0),
            local_end=datetime(2026, 6, 3, 15, 0),
        ),
        Item(
            id=4,
            kind=ItemKind.TASK,
            title="Inbox task",
            completed=False,
            schedule_kind=ScheduleKind.NONE,
        ),
    ]

    ics = serialize_items_to_ics(items, generated_at=datetime(2026, 6, 3, 12, 0, 0))
    assert "BEGIN:VCALENDAR\r\n" in ics
    assert "SUMMARY:Standup\\, Team\\; Sync\r\n" in ics
    assert "DESCRIPTION:Line 1\\nLine 2\r\n" in ics
    assert "DTSTART:20260603T090000\r\n" in ics
    assert "DTSTART;VALUE=DATE:20260603\r\n" in ics
    assert "DTEND;VALUE=DATE:20260604\r\n" in ics
    assert "BEGIN:VTODO\r\n" in ics
    assert "STATUS:COMPLETED\r\n" in ics
    assert "STATUS:NEEDS-ACTION\r\n" in ics

    out_path = tmp_path / "calendar.ics"
    count = export_items_to_ics(items, out_path)
    assert count == 4
    assert out_path.is_file()


def test_sqlite_backup_and_restore_roundtrip(tmp_path: Path) -> None:
    live_path = tmp_path / "live.db"
    backup_path = tmp_path / "backup.db"
    bad_path = tmp_path / "invalid.db"

    with Database(live_path) as db:
        repo = ItemRepository(db)
        ev = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Important Milestone",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 6, 10),
                end_date=date(2026, 6, 11),
            )
        )
        repo.backup_to(backup_path)
        assert backup_path.is_file()

        # Delete from live DB, then restore from backup
        repo.delete(ev.id)
        assert repo.list_all() == []

        repo.restore_from(backup_path)
        restored = repo.list_all()
        assert len(restored) == 1
        assert restored[0].title == "Important Milestone"

        # Invalid SQLite file without `items` table is rejected cleanly
        import sqlite3
        with sqlite3.connect(str(bad_path)) as c:
            c.execute("CREATE TABLE unrelated (x INTEGER)")
        with pytest.raises(ValidationError, match="not a valid Calendro backup"):
            repo.restore_from(bad_path)

