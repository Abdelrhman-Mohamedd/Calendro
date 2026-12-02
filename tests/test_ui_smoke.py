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

        # Reopen window -> persists Day Focus mode
        win2 = MainWindow(repository=repo, clock=clock)
        assert win2._view_mode == "day"
        assert win2._view_stack.currentWidget() is win2._day_view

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

