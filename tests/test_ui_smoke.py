"""Headless PySide6 smoke tests for MainWindow, WeekView, TaskSidebar, and ItemEditorDialog."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from core.clock import FixedClock
from core.models import Item, ItemKind, ScheduleKind
from storage.database import Database
from storage.repository import ItemRepository
from ui.editor import ItemEditorDialog
from ui.main_window import MainWindow
from ui.search_dialog import SearchDialog


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_main_window_lifecycle_navigation_theme_and_clock_rollover(qapp: QApplication) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 23, 50))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Team sync",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 10, 0),
                local_end=datetime(2026, 6, 3, 11, 0),
            )
        )
        task = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Buy groceries",
                schedule_kind=ScheduleKind.NONE,
            )
        )
        repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Birthday",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 6, 3),
                end_date=date(2026, 6, 4),
            )
        )

        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        # Verify navigation
        start_week = win._displayed_week_start
        win.go_next_week()
        assert win._displayed_week_start == start_week + timedelta(days=7)
        win.go_previous_week()
        assert win._displayed_week_start == start_week
        win.go_next_week()
        win.go_today()
        assert win._displayed_week_start == start_week

        # Toggle theme and verify persistence + tooltip update
        win.set_theme("dark")
        assert repo.get_setting("theme") == "dark"
        assert "Light" in win._sidebar._theme_btn.toolTip()
        win.toggle_theme()
        assert repo.get_setting("theme") == "light"
        assert "Dark" in win._sidebar._theme_btn.toolTip()
        win.set_theme("system")
        assert repo.get_setting("theme") == "system"

        # Toggle task completion via window handler
        win._toggle_task_completion(task.id, True)
        assert repo.get(task.id).completed is True

        # Advance clock past midnight and across week boundary -> refresh_clock updates today
        clock.advance(timedelta(days=5))
        win.refresh_clock()
        assert win._last_known_today == date(2026, 6, 8)
        assert win._displayed_week_start <= date(2026, 6, 8) < win._displayed_week_start + timedelta(days=7)

        win.close()


def test_editor_converts_all_day_inclusive_picker_to_exclusive_storage(qapp: QApplication) -> None:
    dialog = ItemEditorDialog(
        default_kind=ItemKind.EVENT,
        default_schedule=ScheduleKind.ALL_DAY,
        default_date=date(2026, 6, 3),
    )
    dialog._title_edit.setText("June 3 Birthday")
    dialog._handle_save()

    assert dialog.result_item is not None
    assert dialog.result_item.schedule_kind == ScheduleKind.ALL_DAY
    assert dialog.result_item.start_date == date(2026, 6, 3)
    assert dialog.result_item.end_date == date(2026, 6, 4)


def test_quick_actions_undo_sidebar_persistence_and_search(qapp: QApplication) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        ev = repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Standup",
                notes="Daily sync notes",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 9, 0),
                local_end=datetime(2026, 6, 3, 9, 30),
            )
        )
        task = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Write docs",
                notes="Include shortcuts",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 14, 0),
                local_end=datetime(2026, 6, 3, 15, 0),
            )
        )

        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        # Daily task counter counts Wednesday's task (0/1 -> 1/1)
        wed_idx = (date(2026, 6, 3) - win._displayed_week_start).days
        assert win._week_view._header._task_counts[wed_idx] == (0, 1)
        win._toggle_task_completion(task.id, True)
        assert win._week_view._header._task_counts[wed_idx] == (1, 1)

        # Undo completion toggle
        assert win.undo_last_action() is True
        assert repo.get(task.id).completed is False

        # Move to tomorrow + Undo
        win.move_item_by_days(ev, 1)
        assert repo.get(ev.id).local_start == datetime(2026, 6, 4, 9, 0)
        assert win.undo_last_action() is True
        assert repo.get(ev.id).local_start == datetime(2026, 6, 3, 9, 0)

        # Unschedule task + Undo
        win.unschedule_task(task)
        assert repo.get(task.id).schedule_kind == ScheduleKind.NONE
        assert win.undo_last_action() is True
        assert repo.get(task.id).schedule_kind == ScheduleKind.TIMED

        # Duplicate + Undo
        win.duplicate_item(ev)
        assert len(repo.search("Standup")) == 2
        assert win.undo_last_action() is True
        assert len(repo.search("Standup")) == 1

        # Delete + Undo (toast shown, then restored)
        win.delete_item(ev)
        assert repo.get(ev.id) is None
        assert win._toast.isVisible() is True
        assert win.undo_last_action() is True
        assert len(repo.search("Standup")) == 1

        # Jump to date via month jumper helper
        win.jump_to_date(date(2026, 9, 15))
        assert win._displayed_week_start <= date(2026, 9, 15) < win._displayed_week_start + timedelta(days=7)

        # Quick Search dialog finds notes match
        search = SearchDialog(repo)
        search._query_input.setText("shortcuts")
        assert search._results_list.count() == 1
        search._accept_current()
        assert search.selected_item is not None
        assert search.selected_item.title == "Write docs"

        # Collapsible sidebar + window layout persistence
        win.toggle_sidebar()
        assert win._sidebar_visible is False
        assert repo.get_setting("sidebar_visible") == "0"
        win.resize(1240, 800)
        win.save_layout_settings()
        win.close()

        win2 = MainWindow(repository=repo, clock=clock)
        assert win2._sidebar_visible is False
        assert win2.width() == 1240
        assert win2.height() == 800
        win2.close()


def test_today_focus_mode_toggle_navigation_and_persistence(qapp: QApplication) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 30))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        repo.create(
            Item(
                id=None,
                kind=ItemKind.EVENT,
                title="Design Review",
                notes="Walk through new dark mode tokens and daily cards",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 9, 0),
                local_end=datetime(2026, 6, 3, 10, 0),
            )
        )
        repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Ship release",
                notes="Verify Linux and Windows packaging",
                completed=False,
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 14, 0),
                local_end=datetime(2026, 6, 3, 15, 0),
            )
        )

        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        assert win._view_mode == "week"
        assert win._view_stack.currentWidget() is win._week_view

        # Switch to Today Focus (1-day mode)
        win.set_view_mode("day")
        qapp.processEvents()
        assert win._view_mode == "day"
        assert repo.get_setting("view_mode") == "day"
        assert win._view_stack.currentWidget() is win._day_view
        assert win._focused_date == date(2026, 6, 3)
        assert win._day_view._header._total_items == 2
        assert win._day_view._header._tasks_total == 1

        # Step day-by-day with go_next / go_previous / go_today
        win.go_next()
        assert win._focused_date == date(2026, 6, 4)
        assert win._day_view._header._total_items == 0
        win.go_previous()
        assert win._focused_date == date(2026, 6, 3)

        # Midnight rollover advances focused date when viewing today
        clock.advance(timedelta(days=1))
        win.refresh_clock()
        assert win._focused_date == date(2026, 6, 4)
        win.close()

        # Reopen window -> always opens on Week tab by default
        win2 = MainWindow(repository=repo, clock=clock)
        assert win2._view_mode == "week"
        assert win2._view_stack.currentWidget() is win2._week_view

        # Switch to Month view, step months, and click-focus any arbitrary day
        win2.set_view_mode("month")
        qapp.processEvents()
        assert win2._view_mode == "month"
        assert win2._view_stack.currentWidget() is win2._month_view
        assert "June 2026" in win2._week_range_btn.text()

        win2.go_next()
        assert "July 2026" in win2._week_range_btn.text()
        win2.go_previous()
        assert "June 2026" in win2._week_range_btn.text()

        # Focus any arbitrary day (e.g. June 19) -> switches straight to Day view for June 19
        win2.focus_day(date(2026, 6, 19))
        assert win2._view_mode == "day"
        assert win2._focused_date == date(2026, 6, 19)
        assert win2._view_stack.currentWidget() is win2._day_view
        win2.close()


def test_editor_duration_chips_and_auto_shift(qapp: QApplication) -> None:
    from PySide6.QtCore import QTime

    dialog = ItemEditorDialog(
        default_kind=ItemKind.EVENT,
        default_schedule=ScheduleKind.TIMED,
        default_date=date(2026, 6, 3),
        default_hour=9,
    )
    # Apply 2h chip -> 09:00 to 11:00
    dialog.apply_duration_minutes(120)
    assert dialog._end_time_edit.time() == QTime(11, 0)

    # Shift start time to 14:30 -> preserves 2h duration automatically (16:30)
    dialog._start_time_edit.setTime(QTime(14, 30))
    assert dialog._end_time_edit.time() == QTime(16, 30)

    dialog._title_edit.setText("Deep Work")
    dialog._handle_save()
    assert dialog.result_item is not None
    assert dialog.result_item.local_start == datetime(2026, 6, 3, 14, 30)
    assert dialog.result_item.local_end == datetime(2026, 6, 3, 16, 30)


def test_drag_drop_handlers_and_overdue_rollover_with_batch_undo(qapp: QApplication) -> None:
    clock = FixedClock(datetime(2026, 6, 5, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        inbox_task = repo.create(
            Item(id=None, kind=ItemKind.TASK, title="Inbox item", schedule_kind=ScheduleKind.NONE)
        )
        overdue_timed = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Overdue timed",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 3, 14, 0),
                local_end=datetime(2026, 6, 3, 15, 30),
            )
        )
        overdue_all_day = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Overdue all-day",
                schedule_kind=ScheduleKind.ALL_DAY,
                start_date=date(2026, 6, 2),
                end_date=date(2026, 6, 3),
            )
        )

        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        # Overdue banner should reflect 2 past incomplete tasks
        assert win._sidebar._overdue_btn.isVisible() is True
        assert "2 overdue" in win._sidebar._overdue_btn.text()

        # Rollover all overdue tasks to Today + verify batch Undo restores both
        moved = win.move_overdue_tasks_to_today()
        assert moved == 2
        assert repo.get(overdue_timed.id).local_start == datetime(2026, 6, 5, 14, 0)
        assert repo.get(overdue_timed.id).local_end == datetime(2026, 6, 5, 15, 30)
        assert repo.get(overdue_all_day.id).start_date == date(2026, 6, 5)
        assert win._sidebar._overdue_btn.isVisible() is False

        assert win.undo_last_action() is True
        assert repo.get(overdue_timed.id).local_start == datetime(2026, 6, 3, 14, 0)
        assert repo.get(overdue_all_day.id).start_date == date(2026, 6, 2)

        # Drag Inbox task onto June 6 -> schedules it
        win.handle_item_dropped_on_date(inbox_task.id, date(2026, 6, 6))
        scheduled = repo.get(inbox_task.id)
        assert scheduled.schedule_kind == ScheduleKind.TIMED
        assert scheduled.local_start.date() == date(2026, 6, 6)

        # Drag scheduled task onto June 8 -> moves preserving time
        win.handle_item_dropped_on_date(inbox_task.id, date(2026, 6, 8))
        assert repo.get(inbox_task.id).local_start.date() == date(2026, 6, 8)

        # Drag scheduled task back to Inbox -> unschedules it
        win.handle_item_dropped_on_inbox(inbox_task.id)
        assert repo.get(inbox_task.id).schedule_kind == ScheduleKind.NONE

        win.close()


def test_manual_dialog_renders_all_sections(qapp: QApplication) -> None:
    from ui.manual_dialog import ManualDialog
    from ui.styles import DARK_THEME

    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        # Open non-modal interactive manual
        win.open_manual_dialog()
        dlg = win._manual_dialog
        assert dlg is not None
        assert dlg.isVisible() is True
        assert dlg._toc.count() == 7

        # Live search filters topics
        dlg._search_input.setText("Ctrl+K")
        assert dlg._toc.count() >= 1
        dlg._search_input.clear()
        assert dlg._toc.count() == 7

        # Embedded task sandbox toggles safely
        assert dlg._task_sandbox._completed is False
        dlg._task_sandbox.toggle_demo()
        assert dlg._task_sandbox._completed is True

        # Live Try-It action drives the real MainWindow
        dlg.action_requested.emit("switch_month")
        assert win._view_mode == "month"
        dlg.action_requested.emit("switch_day")
        assert win._view_mode == "day"

        # Interactive Spotlight Guided Tour launches and steps cleanly
        win.start_guided_tour()
        assert win._tour_overlay is not None
        assert win._tour_overlay.step_count == 6
        assert win._tour_overlay.current_index == 0
        win._tour_overlay.next_step()
        assert win._tour_overlay.current_index == 1
        win._tour_overlay.previous_step()
        assert win._tour_overlay.current_index == 0
        win._tour_overlay.finish_tour()
        assert win._tour_overlay is None

        dlg.close()
        win.close()


def test_docs_workspace_rich_formatting_checklists_tables_and_persistence(qapp: QApplication) -> None:
    from PySide6.QtGui import QTextBlockFormat, QTextListFormat

    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        win = MainWindow(repository=repo, clock=clock)
        win.show()
        win.set_view_mode("docs")
        qapp.processEvents()

        assert win._view_mode == "docs"
        assert win._view_stack.currentWidget() is win._doc_view

        # Author rich content: H1, colored text, circular checklist, divider, table
        ed = win._doc_view.editor
        ed.apply_block_style("h1")
        ed.insertPlainText("Exam Prep Plan")
        ed.textCursor().insertBlock()

        ed.apply_block_style("normal")
        ed.set_text_color("#12F3F3")
        ed.insertPlainText("Highlighted cyan focus")
        ed.textCursor().insertBlock()

        ed.toggle_checklist()
        ed.insertPlainText("Finish all 26 sections")
        checklist_block_num = ed.textCursor().block().blockNumber()
        assert ed.document().findBlockByNumber(checklist_block_num).blockFormat().marker() == (
            QTextBlockFormat.MarkerType.Unchecked
        )

        # Toggle interactive circular checkbox -> Checked
        assert ed.toggle_checkbox_at_block(checklist_block_num) is True
        assert ed.document().findBlockByNumber(checklist_block_num).blockFormat().marker() == (
            QTextBlockFormat.MarkerType.Checked
        )

        # Insert dashed divider and 2x2 table
        ed.insert_divider()
        table = ed.insert_styled_table(2, 2)
        assert table.rows() == 2
        assert table.columns() == 2
        table.cellAt(0, 0).firstCursorPosition().insertText("Date")
        table.cellAt(0, 1).firstCursorPosition().insertText("Task")

        # Flush save -> creates Inbox document automatically and persists cleanly
        win._doc_view.flush_pending_save()
        inbox_docs = repo.list_inbox_documents()
        assert len(inbox_docs) == 1
        saved = inbox_docs[0]
        assert "Exam Prep Plan" in saved.plain_text
        assert "Finish all 26 sections" in saved.plain_text
        assert "checked" in saved.content_html

        # Switch to Day Focus (original pure 1-day agenda) and back to Docs -> content persists
        win.set_view_mode("day")
        qapp.processEvents()
        assert win._view_stack.currentWidget() is win._day_view

        win.set_view_mode("docs")
        qapp.processEvents()
        assert "Exam Prep Plan" in ed.toPlainText()
        assert ed.has_rich_structure() is True

        # Verify dark/light theme switch does not crash or lose content
        win.set_theme("dark")
        win.set_theme("light")
        assert "Exam Prep Plan" in ed.toPlainText()

        # Verify numbered & bullet lists toggle cleanly
        ed.textCursor().insertBlock()
        ed.toggle_list(QTextListFormat.Style.ListDecimal)
        assert ed.textCursor().currentList() is not None

        win.close()


def test_inbox_documents_stay_in_inbox_when_referenced_on_days_until_completed_or_deleted(
    qapp: QApplication,
) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        doc = repo.create_document(
            title="Security+ Exam",
            content_html="<h1>Security+ Exam</h1><p>Finish all 26 sections</p>",
            plain_text="Security+ Exam\nFinish all 26 sections",
        )
        assert doc.id is not None

        win = MainWindow(repository=repo, clock=clock)
        win.resize(1200, 760)
        win.show()
        qapp.processEvents()

        # Default week runs Saturday -> Friday (May 30 -> Jun 5 for Wed Jun 3, 2026)
        assert win._first_weekday == 5
        assert win._displayed_week_start == date(2026, 5, 30)
        assert win._displayed_week_start.weekday() == 5  # Saturday
        assert (win._displayed_week_start + timedelta(days=6)) == date(2026, 6, 5)
        assert (win._displayed_week_start + timedelta(days=6)).weekday() == 4  # Friday

        # Switching week start day updates displayed week & persists cleanly
        win.set_first_weekday(0)
        assert win._displayed_week_start == date(2026, 6, 1)
        win.set_first_weekday(6)
        assert win._displayed_week_start == date(2026, 5, 31)
        win.set_first_weekday(5)
        assert win._displayed_week_start == date(2026, 5, 30)
        assert repo.get_setting("first_weekday") == "5"

        # Document starts in Inbox (not yet linked to any day)
        assert len(win._sidebar._documents) == 1
        assert win._sidebar._documents[0].id == doc.id

        # Drag/drop Document from Inbox onto June 4 AND June 5 (both inside Sat May 30 - Fri Jun 5 & June 2026)
        win.handle_document_dropped_on_date(doc.id, date(2026, 6, 4))
        win.handle_document_dropped_on_date(doc.id, date(2026, 6, 5))
        qapp.processEvents()

        assert len(repo.list_inbox_documents()) == 1
        assert repo.get_document(doc.id).ref_dates == (date(2026, 6, 4), date(2026, 6, 5))
        assert date(2026, 6, 4) in win._sidebar.mini_calendar._grid._active_dates
        assert date(2026, 6, 5) in win._sidebar.mini_calendar._grid._active_dates

        # Week View shows both Document references and clicking one opens its Docs tab
        win.set_view_mode("week")
        qapp.processEvents()
        win._week_view._agenda_canvas.repaint()
        assert len(win._week_view._agenda_canvas._doc_hits) == 2
        assert win._week_view._agenda_canvas._doc_hits[0].doc.display_title == "Security+ Exam"

        win._week_view.document_activated.emit(doc.id, date(2026, 6, 5))
        qapp.processEvents()
        assert win._view_mode == "docs"
        assert win._view_stack.currentWidget() is win._doc_view
        assert win._doc_view._back_btn.text() == "Back to Week"
        assert "Security+ Exam" in win._doc_view.editor.toPlainText()

        # Closing document returns straight back to Week view
        win._doc_view._on_close_clicked()
        qapp.processEvents()
        assert win._view_mode == "week"

        # Month View shows the Document references and clicking jumps straight to its Docs tab
        win.set_view_mode("month")
        qapp.processEvents()
        win._month_view._grid.repaint()
        assert len(win._month_view._grid._doc_hits) == 2

        win._month_view.document_activated.emit(doc.id, date(2026, 6, 4))
        qapp.processEvents()
        assert win._view_mode == "docs"
        assert win._doc_view._back_btn.text() == "Back to Month"
        assert win._view_stack.currentWidget() is win._doc_view

        # Esc closes document back to Month view
        win._handle_escape_shortcut()
        qapp.processEvents()
        assert win._view_mode == "month"

        # Day Focus (original 1-day agenda) also lists the referenced Document and clicking opens Docs
        win.focus_day(date(2026, 6, 5))
        qapp.processEvents()
        win._day_view._canvas.repaint()
        assert win._view_mode == "day"
        assert len(win._day_view._canvas._doc_hits) == 1
        win._day_view.document_activated.emit(doc.id, date(2026, 6, 5))
        qapp.processEvents()
        assert win._view_mode == "docs"

        # Removing one day reference leaves the Document safely in Inbox and on the other day
        win.handle_document_ref_dropped_on_inbox(doc.id, date(2026, 6, 4))
        assert repo.get_document(doc.id).ref_dates == (date(2026, 6, 5),)
        assert len(repo.list_inbox_documents()) == 1

        # Marking Document completed removes it from active Inbox and reveals collapsible Completed Docs (1)
        assert win._sidebar._completed_toggle_btn is None
        win._toggle_document_completed(doc.id, True)
        qapp.processEvents()
        assert repo.list_inbox_documents() == []
        assert len(repo.list_completed_documents()) == 1
        assert repo.get_document(doc.id).completed is True
        assert win._sidebar._completed_toggle_btn is not None
        assert "Completed Docs (1)" in win._sidebar._completed_toggle_btn.text()
        assert win._sidebar._completed_expanded is False

        # Expand Completed Docs section -> shows completed row; clicking opens Docs with Export button
        win._sidebar.toggle_completed_documents_expanded()
        qapp.processEvents()
        assert win._sidebar._completed_expanded is True
        assert "▾" in win._sidebar._completed_toggle_btn.text()
        completed_rows = [
            win._sidebar._list_layout.itemAt(i).widget()
            for i in range(win._sidebar._list_layout.count())
            if getattr(win._sidebar._list_layout.itemAt(i).widget(), "_doc", None) is not None
        ]
        assert len(completed_rows) == 1
        assert completed_rows[0]._doc.id == doc.id

        # Clicking Completed Docs row opens it in Docs with Export button visible
        win.open_inbox_document(repo.list_completed_documents()[0])
        qapp.processEvents()
        assert win._view_mode == "docs"
        assert win._doc_view._export_btn.isVisible() is True

        # Reopen from Completed Docs back to active Inbox
        win._sidebar.document_toggled.emit(doc.id, False)
        qapp.processEvents()
        assert len(repo.list_inbox_documents()) == 1
        assert repo.list_completed_documents() == []
        assert win._sidebar._completed_toggle_btn is None

        # Undo restores completed state, then Undo again restores active state cleanly
        assert win.undo_last_action() is True
        assert len(repo.list_completed_documents()) == 1
        assert win.undo_last_action() is True
        assert len(repo.list_inbox_documents()) == 1

        # Deleting Document removes it & references (Undo restores both!)
        win.delete_document(doc.id)
        assert repo.list_inbox_documents() == []
        assert repo.list_documents_for_day(date(2026, 6, 5)) == []
        assert win.undo_last_action() is True
        assert len(repo.list_inbox_documents()) == 1
        assert len(repo.list_documents_for_day(date(2026, 6, 5))) == 1

        # Quick Search finds the Document
        search = SearchDialog(repo)
        search._query_input.setText("26 sections")
        assert search._results_list.count() == 1
        search._accept_current()
        assert search.selected_document is not None
        assert search.selected_document.display_title == "Security+ Exam"

        # Delete All Documents removes both active and completed docs + refs, and Ctrl+Z restores all!
        extra_done = repo.create_document(title="Finished Spec", content_html="<p>Done</p>", plain_text="Done")
        repo.set_document_completed(extra_done.id, True)
        assert len(repo.list_all_documents()) == 2
        assert win.delete_all_documents(confirm=False) == 2
        assert repo.list_all_documents() == []
        assert repo.list_documents_for_day(date(2026, 6, 5)) == []
        assert win.undo_last_action() is True
        assert len(repo.list_all_documents()) == 2
        assert len(repo.list_inbox_documents()) == 1
        assert len(repo.list_completed_documents()) == 1
        assert len(repo.list_documents_for_day(date(2026, 6, 5))) == 1

        # Pin / Star and Reorder Document Tabs persist cleanly across refreshes
        doc_a = repo.create_document(title="Alpha Notes", content_html="<p>A</p>", plain_text="Alpha Notes")
        doc_b = repo.create_document(title="Beta Notes", content_html="<p>B</p>", plain_text="Beta Notes")
        win.refresh_view()
        # Pinning doc_a puts it first in Inbox and left-most in Docs tabs
        win._toggle_document_pinned(doc_a.id, True)
        qapp.processEvents()
        inbox_after_pin = repo.list_inbox_documents()
        assert inbox_after_pin[0].id == doc_a.id
        assert inbox_after_pin[0].pinned is True

        # Reorder unpinned tabs (swap doc_b and original active doc) -> persists custom order
        win.open_inbox_document(doc_a)
        qapp.processEvents()
        unpinned_ids = [d.id for d in repo.list_inbox_documents() if not d.pinned]
        assert len(unpinned_ids) >= 2
        win._doc_view._handle_tab_reordered(unpinned_ids[1], unpinned_ids[0])
        qapp.processEvents()
        reordered = repo.list_inbox_documents()
        assert reordered[0].id == doc_a.id  # pinned doc stays first
        assert reordered[1].id == unpinned_ids[1]
        assert reordered[2].id == unpinned_ids[0]

        win.close()


def test_import_ics_file_into_main_window_with_batch_undo(qapp: QApplication, tmp_path) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    ics_file = tmp_path / "classes.ics"
    ics_file.write_text(
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "BEGIN:VEVENT\r\n"
        "SUMMARY:Physics Lab\r\n"
        "DTSTART:20260604T130000\r\n"
        "DTEND:20260604T150000\r\n"
        "END:VEVENT\r\n"
        "BEGIN:VTODO\r\n"
        "SUMMARY:Read Chapter 4\r\n"
        "END:VTODO\r\n"
        "END:VCALENDAR\r\n",
        encoding="utf-8",
    )
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        count = win.import_ics_file(str(ics_file))
        assert count == 2
        assert len(repo.list_all()) == 2

        # Batch Undo removes all imported items cleanly
        assert win.undo_last_action() is True
        assert repo.list_all() == []
        win.close()


def test_reorder_inbox_tasks_and_documents_persists(qapp: QApplication) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        t1 = repo.create(Item(id=None, kind=ItemKind.TASK, title="Task 1", schedule_kind=ScheduleKind.NONE))
        t2 = repo.create(Item(id=None, kind=ItemKind.TASK, title="Task 2", schedule_kind=ScheduleKind.NONE))
        t3 = repo.create(Item(id=None, kind=ItemKind.TASK, title="Task 3", schedule_kind=ScheduleKind.NONE))
        sched = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Scheduled task",
                schedule_kind=ScheduleKind.TIMED,
                local_start=datetime(2026, 6, 4, 9, 0),
                local_end=datetime(2026, 6, 4, 10, 0),
            )
        )
        d1 = repo.create_document(title="Doc 1", content_html="<p>1</p>", plain_text="Doc 1")
        d2 = repo.create_document(title="Doc 2", content_html="<p>2</p>", plain_text="Doc 2")
        d3 = repo.create_document(title="Doc 3", content_html="<p>3</p>", plain_text="Doc 3")

        win = MainWindow(repository=repo, clock=clock)
        win.show()
        qapp.processEvents()

        # Initial task order: t1, t2, t3
        assert [t.id for t in repo.list_unscheduled_tasks()] == [t1.id, t2.id, t3.id]

        # Drag Task 3 above Task 1 -> t3, t1, t2
        win._sidebar._handle_task_row_dropped(t3.id, t1.id, False)
        qapp.processEvents()
        assert [t.id for t in repo.list_unscheduled_tasks()] == [t3.id, t1.id, t2.id]

        # Drag Task 3 below Task 2 -> t1, t2, t3
        win._sidebar._handle_task_row_dropped(t3.id, t2.id, True)
        qapp.processEvents()
        assert [t.id for t in repo.list_unscheduled_tasks()] == [t1.id, t2.id, t3.id]

        # Dropping a scheduled calendar task onto an Inbox task row unschedules it cleanly
        win._sidebar._handle_task_row_dropped(sched.id, t1.id, False)
        qapp.processEvents()
        assert repo.get(sched.id).schedule_kind == ScheduleKind.NONE

        # Reorder Inbox Documents via Inbox row drag -> persists across refresh
        initial_docs = [d.id for d in repo.list_inbox_documents()]
        assert len(initial_docs) == 3
        win._sidebar._handle_doc_row_dropped(initial_docs[2], initial_docs[0], False)
        qapp.processEvents()
        after_docs = [d.id for d in repo.list_inbox_documents()]
        assert after_docs == [initial_docs[2], initial_docs[0], initial_docs[1]]

        win.close()


def test_recurrence_categories_focus_timer_outline_and_md_import(qapp: QApplication, tmp_path) -> None:
    clock = FixedClock(datetime(2026, 6, 3, 10, 0))
    with Database(":memory:") as db:
        repo = ItemRepository(db, clock=clock)
        # 1) ItemEditorDialog saves category + weekly recurrence + until date
        dlg = ItemEditorDialog(
            default_kind=ItemKind.TASK,
            default_schedule=ScheduleKind.TIMED,
            default_date=date(2026, 6, 1),
            default_hour=9,
        )
        dlg._title_edit.setText("Daily Standup Prep")
        dlg._category_buttons["work"].setChecked(True)
        w_idx = dlg._repeat_combo.findData("WEEKLY")
        dlg._repeat_combo.setCurrentIndex(w_idx)
        for idx, wb in enumerate(dlg._weekday_btns):
            wb.setChecked(idx in {0, 2, 4})  # Mon, Wed, Fri
        dlg._handle_save()
        assert dlg.result_item is not None
        assert dlg.result_item.category == "work"
        assert dlg.result_item.recurrence_rule == "WEEKLY:MO,WE,FR"
        created_rec = repo.create(dlg.result_item)
        other_study = repo.create(
            Item(
                id=None,
                kind=ItemKind.TASK,
                title="Flashcards",
                schedule_kind=ScheduleKind.NONE,
                category="study",
            )
        )

        win = MainWindow(repository=repo, clock=clock)
        win.resize(1240, 780)
        win.show()
        qapp.processEvents()

        # 2) Toggle single occurrence of recurring task + Undo restores only that occurrence
        win._toggle_task_completion(created_rec.id, True, date(2026, 6, 3))
        timed_w, _ = repo.list_for_week(date(2026, 6, 1))
        by_occ = {i.occurrence_date: i.completed for i in timed_w if i.id == created_rec.id}
        assert by_occ[date(2026, 6, 1)] is False
        assert by_occ[date(2026, 6, 3)] is True
        assert by_occ[date(2026, 6, 5)] is False
        assert win.undo_last_action() is True
        timed_w2, _ = repo.list_for_week(date(2026, 6, 1))
        assert all(not i.completed for i in timed_w2 if i.id == created_rec.id)

        # 3) Category filter filters Inbox & calendar live
        win.set_category_filter("study")
        assert [t.id for t in win._sidebar._tasks] == [other_study.id]
        win.set_category_filter("work")
        assert win._sidebar._tasks == []
        win.set_category_filter("")
        assert [t.id for t in win._sidebar._tasks] == [other_study.id]

        # 4) Quiet Focus / Pomodoro timer ticks and fires completion signal
        finished: list[str] = []
        win._focus_timer.session_completed.connect(finished.append)
        win._focus_timer.start_preset(1, "1m Sprint")
        assert win._focus_timer.is_running is True
        win._focus_timer._remaining_seconds = 1
        win._focus_timer._on_tick()
        assert win._focus_timer.is_running is False
        assert finished == ["1m Sprint"]

        # 5) Import .md file -> creates formatted Document, opens Outline, jumps to H2 heading
        md_file = tmp_path / "study_guide.md"
        md_file.write_text(
            "# Security+ Master Guide\n"
            "Intro paragraph.\n"
            "## Domain 1: Threats\n"
            "- [x] Phishing\n"
            "### Social Engineering\n"
            "Notes here.\n",
            encoding="utf-8",
        )
        imported_doc = win.import_markdown_file(str(md_file))
        qapp.processEvents()
        assert imported_doc.display_title == "Security+ Master Guide"
        assert win._view_mode == "docs"

        win._doc_view.set_outline_visible(True)
        qapp.processEvents()
        assert win._doc_view._outline_panel.isVisible() is True
        assert win._doc_view._outline_list.count() == 3
        h2_item = win._doc_view._outline_list.item(1)
        win._doc_view._on_outline_item_clicked(h2_item)
        assert "Domain 1: Threats" in win._doc_view.editor.textCursor().block().text()

        # 6) Optional Event Countdown: checkbox visible for Events only, Left Rail strip & click-to-jump
        assert win._sidebar._countdown_section.isVisible() is False
        ev_dlg = ItemEditorDialog(
            default_kind=ItemKind.EVENT,
            default_schedule=ScheduleKind.ALL_DAY,
            default_date=date(2026, 6, 18),
        )
        assert ev_dlg._countdown_check.isHidden() is False
        ev_dlg._title_edit.setText("Security+ Exam Day")
        ev_dlg._category_buttons["deadline"].setChecked(True)
        ev_dlg._countdown_check.setChecked(True)
        ev_dlg._handle_save()
        assert ev_dlg.result_item is not None and ev_dlg.result_item.show_countdown is True
        cd_event = repo.create(ev_dlg.result_item)

        win.refresh_view()
        qapp.processEvents()
        assert win._sidebar._countdown_section.isVisible() is True
        assert win._sidebar._countdown_rows_layout.count() == 1
        win._sidebar.countdown_activated.emit(cd_event)
        qapp.processEvents()
        assert win._focused_date == date(2026, 6, 18)

        win.close()



