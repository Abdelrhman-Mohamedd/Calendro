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


def test_document_export_to_markdown_and_pdf(tmp_path: Path) -> None:
    from PySide6.QtWidgets import QApplication

    from storage.doc_export import (
        export_document_to_markdown,
        export_document_to_pdf,
        sanitize_export_filename,
    )
    from ui.rich_day_editor import RichTextEdit
    from ui.styles import DARK_THEME

    app = QApplication.instance() or QApplication([])
    assert app is not None

    assert sanitize_export_filename("Security+ Exam: Week 1 / Notes", ".pdf") == "Security+-Exam-Week-1-Notes.pdf"
    assert sanitize_export_filename("   ", ".md") == "calendro-document.md"

    # Build a rich document in Dark Mode with headings, inline styles, checklists, divider, table, and emoji
    ed = RichTextEdit()
    ed.apply_palette(DARK_THEME)
    ed.insert_markdown(
        "# 🔐 Security+ Study Plan\n"
        "Focus on **bold** and *italic* and `tls-1.3` concepts.\n"
        "> Practice makes permanent.\n"
        "- [x] Complete Domain 1\n"
        "- [ ] Complete Domain 2\n"
        "---\n"
        "| Domain | Status |\n"
        "| --- | --- |\n"
        "| Threats | Done |\n"
        "| Crypto | In Progress |\n"
    )
    html = ed.toHtml()

    # Export to Markdown (.md)
    md_path = tmp_path / "study_plan.md"
    result_md = export_document_to_markdown(html, md_path)
    assert result_md == md_path
    assert md_path.is_file()
    written_md = md_path.read_text(encoding="utf-8")
    assert "# 🔐 Security+ Study Plan" in written_md
    assert "**bold**" in written_md
    assert "*italic*" in written_md
    assert "`tls-1.3`" in written_md
    assert "> Practice makes permanent." in written_md
    assert "- [x] Complete Domain 1" in written_md
    assert "- [ ] Complete Domain 2" in written_md
    assert "---" in written_md
    assert "| Domain | Status |" in written_md
    assert "| Crypto | In Progress |" in written_md

    # Export to PDF (.pdf)
    pdf_path = tmp_path / "study_plan.pdf"
    result_pdf = export_document_to_pdf(html, "Security+ Study Plan", pdf_path)
    assert result_pdf == pdf_path
    assert pdf_path.is_file()
    raw = pdf_path.read_bytes()
    assert raw.startswith(b"%PDF-")
    assert len(raw) > 2000


def test_import_ics_roundtrip_and_recurring_timetable(tmp_path: Path) -> None:
    from storage.export import import_items_from_ics, parse_ics_items

    # 1) Roundtrip Calendro's own exported .ics
    original = [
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
            title="Exam Week",
            schedule_kind=ScheduleKind.ALL_DAY,
            start_date=date(2026, 6, 8),
            end_date=date(2026, 6, 10),
        ),
        Item(
            id=3,
            kind=ItemKind.TASK,
            title="Submit report",
            completed=True,
            schedule_kind=ScheduleKind.NONE,
        ),
    ]
    ics_path = tmp_path / "roundtrip.ics"
    export_items_to_ics(original, ics_path)
    imported = import_items_from_ics(ics_path)
    assert len(imported) == 3
    assert imported[0].title == "Standup, Team; Sync"
    assert imported[0].notes == "Line 1\nLine 2"
    assert imported[0].local_start == datetime(2026, 6, 3, 9, 0)
    assert imported[0].local_end == datetime(2026, 6, 3, 9, 30)
    assert imported[1].schedule_kind == ScheduleKind.ALL_DAY
    assert imported[1].start_date == date(2026, 6, 8)
    assert imported[1].end_date == date(2026, 6, 10)
    assert imported[2].is_task and imported[2].completed is True

    # 2) University timetable .ics with folded lines, LOCATION, DURATION, and WEEKLY RRULE
    timetable_ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:CS101 Algorithms\r\n"
        " Lecture\r\n"
        "LOCATION:Hall B\r\n"
        "DESCRIPTION:Bring laptop\r\n"
        "DTSTART:20260907T100000\r\n"
        "DURATION:PT1H30M\r\n"
        "RRULE:FREQ=WEEKLY;BYDAY=MO,WE;COUNT=4\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    classes = parse_ics_items(timetable_ics)
    assert len(classes) == 4
    assert [c.local_start for c in classes] == [
        datetime(2026, 9, 7, 10, 0),
        datetime(2026, 9, 9, 10, 0),
        datetime(2026, 9, 14, 10, 0),
        datetime(2026, 9, 16, 10, 0),
    ]
    assert all(c.local_end == c.local_start + (datetime(2026, 1, 1, 11, 30) - datetime(2026, 1, 1, 10, 0)) for c in classes)
    assert classes[0].title == "CS101 AlgorithmsLecture"
    assert "Location: Hall B" in classes[0].notes
    assert "Bring laptop" in classes[0].notes



