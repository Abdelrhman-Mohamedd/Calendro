"""Main desktop window implementing Layout B: permanent Left Rail + quiet borderless editorial calendar."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Literal

from PySide6.QtCore import QDate, QEvent, QLocale, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCalendarWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from core.calendar_logic import month_grid_dates, shift_month, week_start_for
from core.clock import Clock, SystemClock
from core.models import CATEGORY_KEYS, CATEGORY_LABELS, Document, Item, ItemKind, ScheduleKind
from core.validation import ValidationError
from storage.doc_export import (
    export_document_to_markdown,
    export_document_to_pdf,
    sanitize_export_filename,
)
from storage.export import export_items_to_ics, import_items_from_ics
from storage.repository import ItemRepository
from ui.day_view import DayFocusView
from ui.editor import ItemEditorDialog, _color_dot_icon
from ui.focus_timer import FocusTimerWidget
from ui.icons import chevron_left_icon, chevron_right_icon, search_icon, sidebar_icon
from ui.manual_dialog import ManualDialog
from ui.month_view import MonthView
from ui.rich_day_editor import RichDayDocumentWidget, RichTextEdit
from ui.search_dialog import SearchDialog
from ui.styles import build_qt_palette, build_stylesheet, category_color, get_theme, resolve_theme_name
from ui.task_sidebar import TaskSidebar
from ui.toast import UndoToast
from ui.tour_overlay import TourOverlay, TourStep
from ui.week_view import WeekView

CLOCK_REFRESH_MS = 30_000
MAX_UNDO_HISTORY = 50
DEFAULT_FIRST_WEEKDAY = 5  # Saturday (week runs Saturday -> Friday)


def _qt_day_of_week(first_weekday: int) -> Qt.DayOfWeek:
    """Convert Python weekday (0=Monday .. 5=Saturday, 6=Sunday) to Qt.DayOfWeek."""
    return Qt.DayOfWeek((first_weekday % 7) + 1)


@dataclass(slots=True)
class _UndoEntry:
    label: str
    kind: Literal[
        "restore_deleted",
        "restore_updated",
        "delete_created",
        "delete_created_batch",
        "restore_batch",
        "restore_occ_completed",
        "restore_doc_completed",
        "restore_doc_deleted",
        "restore_docs_deleted_batch",
        "remove_doc_ref",
        "add_doc_ref",
        "move_doc_ref",
    ]
    snapshot: Item | None = None
    created_id: int | None = None
    created_ids: list[int] | None = None
    snapshots: list[Item] | None = None
    doc_snapshot: Document | None = None
    doc_snapshots: list[Document] | None = None
    doc_id: int | None = None
    doc_completed_before: bool = False
    ref_date: date | None = None
    ref_date_to: date | None = None


def _detect_locale_first_weekday() -> int:
    qt_day = QLocale.system().firstDayOfWeek().value
    return (qt_day - 1) % 7


def _format_week_range(week_start: date) -> str:
    week_end = week_start + timedelta(days=6)
    if week_start.year != week_end.year:
        return f"{week_start.strftime('%b %d, %Y')} – {week_end.strftime('%b %d, %Y')}"
    if week_start.month != week_end.month:
        return f"{week_start.strftime('%b %d')} – {week_end.strftime('%b %d')}".replace(" 0", " ")
    return f"{week_start.strftime('%b %d')} – {week_end.day}".replace(" 0", " ")


def _short_title(title: str, max_len: int = 34) -> str:
    return title if len(title) <= max_len else title[: max_len - 3] + "..."


class MainWindow(QMainWindow):
    """Calendro main window (Layout B: Left Rail + Borderless Editorial Calendar)."""

    def __init__(
        self,
        repository: ItemRepository,
        clock: Clock | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = repository
        self._clock: Clock = clock if clock is not None else SystemClock()

        stored_theme = self._repo.get_setting("theme", "system")
        self._theme_pref = stored_theme if stored_theme in {"system", "light", "dark"} else "system"
        self._theme_name = resolve_theme_name(self._theme_pref)
        self._applying_theme = False
        self._use_24h = self._repo.get_setting("use_24h", "1") == "1"
        self._sidebar_visible = self._repo.get_setting("sidebar_visible", "1") == "1"
        self._view_mode: Literal["month", "week", "day", "docs"] = "week"
        self._return_view_mode: Literal["month", "week", "day"] = "week"

        stored_first_day = self._repo.get_setting("first_weekday", "")
        self._first_weekday = (
            int(stored_first_day)
            if stored_first_day in {"0", "5", "6"}
            else DEFAULT_FIRST_WEEKDAY
        )
        self._palette = get_theme(self._theme_name)
        self._undo_stack: list[_UndoEntry] = []
        self._active_document_id: int | None = None
        self._active_category: str = ""
        self._manual_dialog: ManualDialog | None = None
        self._tour_overlay: TourOverlay | None = None

        now = self._clock.now()
        self._last_known_today = now.date()
        self._focused_date = now.date()
        self._displayed_week_start = week_start_for(now.date(), self._first_weekday)

        self.setWindowTitle("Calendro")
        self.setMinimumSize(860, 560)

        self._build_ui()
        self._restore_layout_settings()
        self._setup_shortcuts()
        self._apply_theme()
        self._sidebar.mini_calendar.sync_month(self._focused_date.year, self._focused_date.month)
        self.refresh_view()

        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(CLOCK_REFRESH_MS)
        self._clock_timer.timeout.connect(self.refresh_clock)
        self._clock_timer.start()

        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            hints = QGuiApplication.styleHints()
            if hints is not None and hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(self._handle_system_color_scheme_changed)

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Horizontal workspace splitter: Left Rail | Right Main Calendar Pane
        self._splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self._splitter.setHandleWidth(1)

        # --- LEFT RAIL ---
        self._sidebar = TaskSidebar(self._splitter)
        self._build_view_menu()

        # --- RIGHT MAIN PANE ---
        main_pane = QWidget(self._splitter)
        main_layout = QVBoxLayout(main_pane)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Quiet borderless main header (56px)
        header = QFrame(main_pane)
        header.setObjectName("headerBar")
        header.setFixedHeight(56)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 0, 18, 0)
        header_layout.setSpacing(4)

        self._sidebar_btn = QPushButton()
        self._sidebar_btn.setObjectName("ghostIconButton")
        self._sidebar_btn.setFixedSize(30, 30)
        self._sidebar_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_btn.setToolTip("Toggle Left Rail (Ctrl+B)")
        self._sidebar_btn.clicked.connect(self.toggle_sidebar)
        header_layout.addWidget(self._sidebar_btn)

        self._week_range_btn = QPushButton()
        self._week_range_btn.setObjectName("weekRangeButton")
        self._week_range_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._week_range_btn.setToolTip("Click to jump to any date")
        self._week_range_btn.clicked.connect(self.open_date_jumper)
        header_layout.addWidget(self._week_range_btn)

        header_layout.addSpacing(4)

        self._prev_btn = QPushButton()
        self._prev_btn.setObjectName("ghostIconButton")
        self._prev_btn.setFixedSize(26, 26)
        self._prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._prev_btn.clicked.connect(self.go_previous)
        header_layout.addWidget(self._prev_btn)

        self._today_btn = QPushButton("Today")
        self._today_btn.setObjectName("ghostButton")
        self._today_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._today_btn.setToolTip("Jump to today (Ctrl+T)")
        self._today_btn.clicked.connect(self.go_today)
        header_layout.addWidget(self._today_btn)

        self._next_btn = QPushButton()
        self._next_btn.setObjectName("ghostIconButton")
        self._next_btn.setFixedSize(26, 26)
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self.go_next)
        header_layout.addWidget(self._next_btn)

        header_layout.addStretch(1)

        self._focus_timer = FocusTimerWidget(header)
        self._focus_timer.session_completed.connect(self._on_focus_session_completed)
        header_layout.addWidget(self._focus_timer)

        header_layout.addSpacing(4)

        self._category_filter_btn = QPushButton("All", header)
        self._category_filter_btn.setObjectName("docActionPill")
        self._category_filter_btn.setCheckable(True)
        self._category_filter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._category_filter_btn.setToolTip("Filter calendar & Inbox by category")
        self._category_filter_btn.clicked.connect(self._open_category_filter_menu)
        header_layout.addWidget(self._category_filter_btn)

        header_layout.addSpacing(4)

        self._search_btn = QPushButton()
        self._search_btn.setObjectName("ghostIconButton")
        self._search_btn.setFixedSize(30, 30)
        self._search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._search_btn.setToolTip("Quick search (Ctrl+K)")
        self._search_btn.clicked.connect(self.open_search_dialog)
        header_layout.addWidget(self._search_btn)

        header_layout.addSpacing(8)

        # Recessed pill track for [ Month | Week | Day ]
        self._seg_track = QFrame(header)
        self._seg_track.setObjectName("segmentTrack")
        self._seg_track.setFixedHeight(32)
        seg_layout = QHBoxLayout(self._seg_track)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(2)

        self._month_mode_btn = QPushButton("Month")
        self._month_mode_btn.setObjectName("segmentItem")
        self._month_mode_btn.setCheckable(True)
        self._month_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._month_mode_btn.setToolTip("Monthly calendar view (Ctrl+1)")
        self._month_mode_btn.clicked.connect(lambda: self.set_view_mode("month"))

        self._week_mode_btn = QPushButton("Week")
        self._week_mode_btn.setObjectName("segmentItem")
        self._week_mode_btn.setCheckable(True)
        self._week_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._week_mode_btn.setToolTip("7-day weekly view (Ctrl+2 / Ctrl+W)")
        self._week_mode_btn.clicked.connect(lambda: self.set_view_mode("week"))

        self._day_mode_btn = QPushButton("Day")
        self._day_mode_btn.setObjectName("segmentItem")
        self._day_mode_btn.setCheckable(True)
        self._day_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._day_mode_btn.setToolTip("1-day Focus view for any day (Ctrl+3)")
        self._day_mode_btn.clicked.connect(lambda: self.set_view_mode("day"))

        self._docs_mode_btn = QPushButton("Docs")
        self._docs_mode_btn.setObjectName("segmentItem")
        self._docs_mode_btn.setCheckable(True)
        self._docs_mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._docs_mode_btn.setToolTip("Rich Inbox Documents workspace (Ctrl+4)")
        self._docs_mode_btn.clicked.connect(lambda: self.set_view_mode("docs"))

        mode_group = QButtonGroup(self)
        mode_group.setExclusive(True)
        mode_group.addButton(self._month_mode_btn)
        mode_group.addButton(self._week_mode_btn)
        mode_group.addButton(self._day_mode_btn)
        mode_group.addButton(self._docs_mode_btn)

        seg_layout.addWidget(self._month_mode_btn)
        seg_layout.addWidget(self._week_mode_btn)
        seg_layout.addWidget(self._day_mode_btn)
        seg_layout.addWidget(self._docs_mode_btn)
        header_layout.addWidget(self._seg_track)

        main_layout.addWidget(header)

        # Stacked workspace views: Month | Week | Day | Docs
        self._view_stack = QStackedWidget(main_pane)
        self._month_view = MonthView(self._view_stack)
        self._week_view = WeekView(self._view_stack)
        self._day_view = DayFocusView(self._view_stack)
        self._doc_view = RichDayDocumentWidget(self._view_stack)
        self._doc_view.set_center_page(True)
        self._view_stack.addWidget(self._month_view)
        self._view_stack.addWidget(self._week_view)
        self._view_stack.addWidget(self._day_view)
        self._view_stack.addWidget(self._doc_view)
        main_layout.addWidget(self._view_stack, 1)

        # Left Rail first, Main Calendar Pane second!
        self._splitter.addWidget(self._sidebar)
        self._splitter.addWidget(main_pane)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([254, 966])

        root.addWidget(self._splitter, 1)

        # Floating non-blocking Undo toast
        self._toast = UndoToast(central)
        self._toast.undo_clicked.connect(self.undo_last_action)

        # Wire Calendar view signals
        self._month_view.day_focus_requested.connect(self.focus_day)
        self._month_view.item_activated.connect(self.open_edit_dialog)
        self._month_view.item_context_menu_requested.connect(self._show_item_context_menu)
        self._month_view.item_dropped_on_date.connect(self.handle_item_dropped_on_date)
        self._month_view.task_toggled.connect(self._toggle_task_completion)
        self._month_view.task_occurrence_toggled.connect(self._toggle_task_completion)
        self._month_view.add_event_on_day_requested.connect(
            lambda d: self._run_editor(
                default_kind=ItemKind.EVENT,
                default_schedule=ScheduleKind.TIMED,
                default_date=d,
                default_hour=9,
            )
        )
        self._month_view.add_task_on_day_requested.connect(
            lambda d: self._run_editor(
                default_kind=ItemKind.TASK,
                default_schedule=ScheduleKind.TIMED,
                default_date=d,
                default_hour=9,
            )
        )
        self._month_view.document_activated.connect(self.open_day_document)
        self._month_view.document_context_menu_requested.connect(self._show_calendar_doc_context_menu)
        self._month_view.document_toggled.connect(self._toggle_document_completed)
        self._month_view.document_dropped_on_date.connect(self.handle_document_dropped_on_date)
        self._month_view.document_ref_moved.connect(self.handle_document_ref_moved)

        self._week_view.day_focus_requested.connect(self.focus_day)
        self._week_view.item_activated.connect(self.open_edit_dialog)
        self._week_view.item_context_menu_requested.connect(self._show_item_context_menu)
        self._week_view.item_dropped_on_date.connect(self.handle_item_dropped_on_date)
        self._week_view.task_toggled.connect(self._toggle_task_completion)
        self._week_view.task_occurrence_toggled.connect(self._toggle_task_completion)
        self._week_view.timed_slot_requested.connect(self._open_new_at_slot)
        self._week_view.all_day_slot_requested.connect(self._open_new_all_day_at_date)
        self._week_view.document_activated.connect(self.open_day_document)
        self._week_view.document_context_menu_requested.connect(self._show_calendar_doc_context_menu)
        self._week_view.document_toggled.connect(self._toggle_document_completed)
        self._week_view.document_dropped_on_date.connect(self.handle_document_dropped_on_date)
        self._week_view.document_ref_moved.connect(self.handle_document_ref_moved)

        self._day_view.item_activated.connect(self.open_edit_dialog)
        self._day_view.item_context_menu_requested.connect(self._show_item_context_menu)
        self._day_view.task_toggled.connect(self._toggle_task_completion)
        self._day_view.task_occurrence_toggled.connect(self._toggle_task_completion)
        self._day_view.timed_slot_requested.connect(self._open_new_at_slot)
        self._day_view.document_activated.connect(self.open_day_document)
        self._day_view.document_context_menu_requested.connect(self._show_calendar_doc_context_menu)
        self._day_view.document_toggled.connect(self._toggle_document_completed)

        self._doc_view.document_saved.connect(self._save_document_content)
        self._doc_view.document_selected.connect(self._select_document_tab)
        self._doc_view.new_document_requested.connect(self.create_new_inbox_document)
        self._doc_view.toggle_pin_requested.connect(self._handle_document_pin_toggled)
        self._doc_view.toggle_star_requested.connect(self._toggle_document_pinned)
        self._doc_view.documents_reordered.connect(self._reorder_documents)
        self._doc_view.toggle_complete_requested.connect(self._toggle_document_completed)
        self._doc_view.export_pdf_requested.connect(self.export_document_pdf_dialog)
        self._doc_view.export_markdown_requested.connect(self.export_document_markdown_dialog)
        self._doc_view.import_markdown_requested.connect(self.import_markdown_dialog)
        self._doc_view.delete_document_requested.connect(self.delete_document)
        self._doc_view.delete_all_documents_requested.connect(self.delete_all_documents)
        self._doc_view.close_requested.connect(self.close_document_view)

        # Wire Left Rail signals
        self._sidebar.new_item_clicked.connect(self.open_new_event_dialog)
        self._sidebar.new_unscheduled_clicked.connect(self.open_new_unscheduled_task_dialog)
        self._sidebar.new_document_clicked.connect(self.create_new_inbox_document)
        self._sidebar.quick_add_submitted.connect(self._create_quick_unscheduled_task)
        self._sidebar.task_activated.connect(self.open_edit_dialog)
        self._sidebar.task_context_menu_requested.connect(self._show_item_context_menu)
        self._sidebar.task_toggled.connect(self._toggle_task_completion)
        self._sidebar.document_activated.connect(self.open_inbox_document)
        self._sidebar.document_context_menu_requested.connect(self._show_inbox_doc_context_menu)
        self._sidebar.document_toggled.connect(self._toggle_document_completed)
        self._sidebar.date_selected.connect(self.jump_to_date)
        self._sidebar.date_focus_requested.connect(self.focus_day)
        self._sidebar.mini_month_browsed.connect(lambda _y, _m: self._refresh_mini_calendar())
        self._sidebar.theme_toggle_clicked.connect(self.toggle_theme)
        self._sidebar.manual_clicked.connect(self.open_manual_dialog)
        self._sidebar.overdue_move_requested.connect(self.move_overdue_tasks_to_today)
        self._sidebar.item_dropped_on_inbox.connect(self.handle_item_dropped_on_inbox)
        self._sidebar.doc_ref_dropped_on_inbox.connect(self.handle_document_ref_dropped_on_inbox)
        self._sidebar.tasks_reordered.connect(self._reorder_inbox_tasks)
        self._sidebar.documents_reordered.connect(self._reorder_documents)
        self._sidebar.countdown_activated.connect(self._jump_to_countdown_event)

    def _build_view_menu(self) -> None:
        menu = QMenu(self)

        theme_menu = menu.addMenu("Theme")
        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)

        self._theme_system_action = QAction("System (Auto)", self)
        self._theme_system_action.setCheckable(True)
        self._theme_system_action.triggered.connect(lambda: self.set_theme("system"))
        theme_group.addAction(self._theme_system_action)
        theme_menu.addAction(self._theme_system_action)

        self._theme_light_action = QAction("Light", self)
        self._theme_light_action.setCheckable(True)
        self._theme_light_action.triggered.connect(lambda: self.set_theme("light"))
        theme_group.addAction(self._theme_light_action)
        theme_menu.addAction(self._theme_light_action)

        self._theme_dark_action = QAction("Dark", self)
        self._theme_dark_action.setCheckable(True)
        self._theme_dark_action.triggered.connect(lambda: self.set_theme("dark"))
        theme_group.addAction(self._theme_dark_action)
        theme_menu.addAction(self._theme_dark_action)

        menu.addSeparator()

        mode_group = QActionGroup(self)
        mode_group.setExclusive(True)

        self._view_month_action = QAction("Month View", self)
        self._view_month_action.setCheckable(True)
        self._view_month_action.setShortcut(QKeySequence("Ctrl+1"))
        self._view_month_action.triggered.connect(lambda: self.set_view_mode("month"))
        mode_group.addAction(self._view_month_action)
        menu.addAction(self._view_month_action)

        self._view_week_action = QAction("Week View", self)
        self._view_week_action.setCheckable(True)
        self._view_week_action.setShortcut(QKeySequence("Ctrl+2"))
        self._view_week_action.triggered.connect(lambda: self.set_view_mode("week"))
        mode_group.addAction(self._view_week_action)
        menu.addAction(self._view_week_action)

        self._view_day_action = QAction("Day Focus View", self)
        self._view_day_action.setCheckable(True)
        self._view_day_action.setShortcut(QKeySequence("Ctrl+3"))
        self._view_day_action.triggered.connect(lambda: self.set_view_mode("day"))
        mode_group.addAction(self._view_day_action)
        menu.addAction(self._view_day_action)

        self._view_docs_action = QAction("Documents", self)
        self._view_docs_action.setCheckable(True)
        self._view_docs_action.setShortcut(QKeySequence("Ctrl+4"))
        self._view_docs_action.triggered.connect(lambda: self.set_view_mode("docs"))
        mode_group.addAction(self._view_docs_action)
        menu.addAction(self._view_docs_action)

        menu.addSeparator()

        self._sidebar_action = QAction("Show Left Rail", self)
        self._sidebar_action.setCheckable(True)
        self._sidebar_action.setChecked(self._sidebar_visible)
        self._sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        self._sidebar_action.triggered.connect(self.set_sidebar_visible)
        menu.addAction(self._sidebar_action)

        self._use_24h_action = QAction("24-Hour Clock", self)
        self._use_24h_action.setCheckable(True)
        self._use_24h_action.setChecked(self._use_24h)
        self._use_24h_action.triggered.connect(self._toggle_24h_clock)
        menu.addAction(self._use_24h_action)

        week_start_menu = menu.addMenu("Start Week On")
        week_start_group = QActionGroup(self)
        week_start_group.setExclusive(True)
        self._week_start_actions: dict[int, QAction] = {}
        for wd, label in (
            (5, "Saturday (Sat – Fri)"),
            (6, "Sunday (Sun – Sat)"),
            (0, "Monday (Mon – Sun)"),
        ):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(self._first_weekday == wd)
            act.triggered.connect(lambda _checked=False, d=wd: self.set_first_weekday(d))
            week_start_group.addAction(act)
            week_start_menu.addAction(act)
            self._week_start_actions[wd] = act
        self._monday_start_action = self._week_start_actions[0]

        menu.addSeparator()

        data_menu = menu.addMenu("Data")
        import_ics_act = QAction("Import Calendar (.ics)…", self)
        import_ics_act.triggered.connect(self.import_ics_dialog)
        data_menu.addAction(import_ics_act)

        import_md_act = QAction("Import Markdown Document (.md)…", self)
        import_md_act.triggered.connect(self.import_markdown_dialog)
        data_menu.addAction(import_md_act)

        export_ics_act = QAction("Export Calendar (.ics)…", self)
        export_ics_act.triggered.connect(self.export_ics_dialog)
        data_menu.addAction(export_ics_act)

        backup_act = QAction("Backup Database (.db)…", self)
        backup_act.triggered.connect(self.backup_database_dialog)
        data_menu.addAction(backup_act)

        restore_act = QAction("Restore Backup (.db)…", self)
        restore_act.triggered.connect(self.restore_database_dialog)
        data_menu.addAction(restore_act)

        data_menu.addSeparator()
        del_all_docs_act = QAction("Delete All Documents…", self)
        del_all_docs_act.triggered.connect(self.delete_all_documents)
        data_menu.addAction(del_all_docs_act)

        menu.addSeparator()
        manual_act = QAction("User Manual", self)
        manual_act.setShortcut(QKeySequence("F1"))
        manual_act.triggered.connect(self.open_manual_dialog)
        menu.addAction(manual_act)

        self._sidebar.set_settings_menu(menu)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.open_new_event_dialog)
        QShortcut(QKeySequence("Ctrl+Shift+N"), self, activated=self.open_new_task_dialog)
        QShortcut(QKeySequence("Ctrl+U"), self, activated=self._handle_ctrl_u_shortcut)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_search_dialog)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._handle_ctrl_f_shortcut)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self._handle_ctrl_h_shortcut)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self._handle_ctrl_b_shortcut)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.set_view_mode("month"))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.set_view_mode("week"))
        QShortcut(QKeySequence("Ctrl+W"), self, activated=lambda: self.set_view_mode("week"))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self.set_view_mode("day"))
        QShortcut(QKeySequence("Ctrl+4"), self, activated=lambda: self.set_view_mode("docs"))
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.go_previous)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.go_next)
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self.go_today)
        QShortcut(QKeySequence("Ctrl+D"), self, activated=self.toggle_theme)
        QShortcut(QKeySequence("Ctrl+Shift+D"), self, activated=self.create_new_inbox_document)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self._handle_undo_shortcut)
        QShortcut(QKeySequence("Escape"), self, activated=self._handle_escape_shortcut)
        QShortcut(QKeySequence("F1"), self, activated=self.open_manual_dialog)

    def _restore_layout_settings(self) -> None:
        try:
            w = int(self._repo.get_setting("window_width", "1240"))
            h = int(self._repo.get_setting("window_height", "760"))
        except ValueError:
            w, h = 1240, 760
        self.resize(max(860, min(3840, w)), max(560, min(2160, h)))

        raw_sizes = self._repo.get_setting("splitter_sizes", "")
        if raw_sizes:
            parts = raw_sizes.split(",")
            if len(parts) == 2:
                try:
                    rail_w, main_w = int(parts[0]), int(parts[1])
                    if 220 <= rail_w <= 340 and main_w >= 480:
                        self._splitter.setSizes([rail_w, main_w])
                except ValueError:
                    pass

        self.set_sidebar_visible(self._sidebar_visible, persist=False)

    def save_layout_settings(self) -> None:
        self._repo.set_setting("window_width", str(self.width()))
        self._repo.set_setting("window_height", str(self.height()))
        self._repo.set_setting("sidebar_visible", "1" if self._sidebar_visible else "0")
        sizes = self._splitter.sizes()
        if len(sizes) == 2 and 220 <= sizes[0] <= 340 and sizes[1] >= 480:
            self._repo.set_setting("splitter_sizes", f"{sizes[0]},{sizes[1]}")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_toast") and self._toast.isVisible():
            self._toast.reposition()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._doc_view.flush_pending_save()
        self.save_layout_settings()
        super().closeEvent(event)

    def _save_document_content(
        self,
        doc_id: int | None,
        target_date: date,
        content_html: str,
        plain_text: str,
        has_rich_blocks: bool,
    ) -> None:
        if doc_id is None:
            if not plain_text.strip() and not has_rich_blocks:
                return
            created = self._repo.create_document(
                content_html=content_html,
                plain_text=plain_text,
            )
            self._active_document_id = created.id
            self._doc_view.bind_created_document(created)
        else:
            existing = self._repo.get_document(doc_id)
            if existing is None:
                return
            updated = self._repo.update_document_content(
                doc_id,
                content_html,
                plain_text,
            )
            self._doc_view.bind_created_document(updated)

        self._refresh_inbox()
        self._refresh_mini_calendar()

    def create_new_inbox_document(self) -> Document:
        """Create a brand-new rich Document in Inbox and open it in the Docs tab."""
        self._doc_view.flush_pending_save()
        if self._view_mode in {"month", "week", "day"}:
            self._return_view_mode = self._view_mode
        created = self._repo.create_document(title="", content_html="", plain_text="")
        self._active_document_id = created.id
        self._view_mode = "docs"
        self._repo.set_setting("view_mode", "docs")
        self.refresh_view()
        self._doc_view.editor.setFocus()
        return created

    def open_inbox_document(self, doc: Document) -> None:
        """Open an Inbox Document directly in the Docs tab."""
        if doc.id is None:
            return
        self._doc_view.flush_pending_save()
        if self._view_mode in {"month", "week", "day"}:
            self._return_view_mode = self._view_mode
        self._active_document_id = doc.id
        self._view_mode = "docs"
        self._repo.set_setting("view_mode", "docs")
        self.refresh_view()
        self._doc_view.editor.setFocus()

    def close_document_view(self) -> None:
        """Save the active Document and return immediately to the previous calendar view (default Week)."""
        if self._view_mode != "docs":
            return
        self._doc_view.flush_pending_save()
        target = self._return_view_mode if self._return_view_mode in {"month", "week", "day"} else "week"
        self.set_view_mode(target)

    def _handle_escape_shortcut(self) -> None:
        if self._view_mode == "docs":
            if self._doc_view.is_find_bar_open:
                self._doc_view.close_find_bar()
                return
            self.close_document_view()

    def _handle_ctrl_f_shortcut(self) -> None:
        if self._view_mode == "docs":
            self._doc_view.open_find_bar(show_replace=False)
            return
        self.open_search_dialog()

    def _handle_ctrl_h_shortcut(self) -> None:
        if self._view_mode == "docs":
            self._doc_view.open_find_bar(show_replace=True)

    def _toggle_document_pinned(self, doc_id: int, pinned: bool) -> None:
        self._doc_view.flush_pending_save()
        try:
            updated = self._repo.set_document_pinned(doc_id, pinned)
        except LookupError:
            return
        self.refresh_view()
        verb = "Pinned" if pinned else "Unpinned"
        self._toast.show_message(
            f'{verb} "{_short_title(updated.display_title)}"',
            show_undo=False,
            duration_ms=2200,
        )

    def _reorder_documents(self, ordered_doc_ids: list[int]) -> None:
        self._repo.reorder_documents(ordered_doc_ids)
        self.refresh_view()

    def _reorder_inbox_tasks(self, ordered_item_ids: list[int]) -> None:
        self._repo.reorder_unscheduled_tasks(ordered_item_ids)
        self.refresh_view()

    def _select_document_tab(self, doc_id: int) -> None:
        self._active_document_id = doc_id
        self.refresh_view()
        self._doc_view.editor.setFocus()

    def _handle_document_pin_toggled(self, doc_id: int, target_date: date, should_pin: bool) -> None:
        if should_pin:
            self.handle_document_dropped_on_date(doc_id, target_date)
        else:
            self.handle_document_ref_dropped_on_inbox(doc_id, target_date)

    def _toggle_document_completed(self, doc_id: int, completed: bool) -> None:
        before = self._repo.get_document(doc_id)
        if before is None:
            return
        self._doc_view.flush_pending_save()
        self._repo.set_document_completed(doc_id, completed)
        self.refresh_view()
        verb = "Completed" if completed else "Reopened"
        suffix = " (removed from Inbox)" if completed else " (back in Inbox)"
        self._push_undo(
            _UndoEntry(
                label=f'{verb} "{_short_title(before.display_title)}"{suffix}',
                kind="restore_doc_completed",
                doc_id=doc_id,
                doc_completed_before=before.completed,
            )
        )

    def handle_document_dropped_on_date(self, doc_id: int, target_date: date) -> None:
        """Pin an Inbox Document onto `target_date` as a reference (keeps Document in Inbox)."""
        doc = self._repo.get_document(doc_id)
        if doc is None:
            return
        added = self._repo.add_document_reference(doc_id, target_date)
        if not added:
            self._toast.show_message(
                f'"{_short_title(doc.display_title)}" is already linked to {target_date.strftime("%b %d")}',
                show_undo=False,
                duration_ms=2500,
            )
            return
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Linked "{_short_title(doc.display_title)}" to {target_date.strftime("%b %d")}',
                kind="remove_doc_ref",
                doc_id=doc_id,
                ref_date=target_date,
            )
        )

    def handle_document_ref_moved(self, doc_id: int, from_date: date, to_date: date) -> None:
        """Move a day reference to another day (keeps Document in Inbox)."""
        if from_date == to_date:
            return
        doc = self._repo.get_document(doc_id)
        if doc is None:
            return
        if not self._repo.move_document_reference(doc_id, from_date, to_date):
            return
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Moved "{_short_title(doc.display_title)}" ref to {to_date.strftime("%b %d")}',
                kind="move_doc_ref",
                doc_id=doc_id,
                ref_date=from_date,
                ref_date_to=to_date,
            )
        )

    def handle_document_ref_dropped_on_inbox(self, doc_id: int, from_date: date) -> None:
        """Remove a single day reference (Document stays safely in Inbox)."""
        doc = self._repo.get_document(doc_id)
        if doc is None:
            return
        if not self._repo.remove_document_reference(doc_id, from_date):
            return
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Unlinked "{_short_title(doc.display_title)}" from {from_date.strftime("%b %d")}',
                kind="add_doc_ref",
                doc_id=doc_id,
                ref_date=from_date,
            )
        )

    def delete_document(self, doc_id: int) -> None:
        snapshot = self._repo.get_document(doc_id)
        if snapshot is None:
            return
        self._doc_view.flush_pending_save()
        if self._repo.delete_document(doc_id):
            if self._active_document_id == doc_id:
                self._active_document_id = None
            self.refresh_view()
            self._push_undo(
                _UndoEntry(
                    label=f'Deleted document "{_short_title(snapshot.display_title)}"',
                    kind="restore_doc_deleted",
                    doc_snapshot=snapshot,
                )
            )

    def delete_all_documents(self, *, confirm: bool = True) -> int:
        """Delete every Document (active & completed) with confirmation and full Ctrl+Z batch Undo."""
        self._doc_view.flush_pending_save()
        docs = self._repo.list_all_documents()
        if not docs:
            self._toast.show_message("No documents to delete", show_undo=False, duration_ms=2500)
            return 0
        count = len(docs)
        if confirm:
            noun = "document" if count == 1 else "documents"
            reply = QMessageBox.question(
                self,
                "Delete All Documents",
                f"Delete all {count} {noun} (including completed docs and calendar references)?\n\n"
                "You can immediately restore them with Ctrl+Z.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return 0
        deleted = self._repo.delete_all_documents()
        self._active_document_id = None
        self.refresh_view()
        noun = "document" if len(deleted) == 1 else "documents"
        self._push_undo(
            _UndoEntry(
                label=f"Deleted all {len(deleted)} {noun}",
                kind="restore_docs_deleted_batch",
                doc_snapshots=deleted,
            )
        )
        return len(deleted)

    def _handle_ctrl_b_shortcut(self) -> None:
        focus = QApplication.focusWidget()
        if isinstance(focus, RichTextEdit):
            focus.toggle_bold()
            return
        self.toggle_sidebar()

    def _handle_ctrl_u_shortcut(self) -> None:
        focus = QApplication.focusWidget()
        if isinstance(focus, RichTextEdit):
            focus.toggle_underline()
            return
        self._focus_unscheduled_quick_add()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ApplicationActivate:
            self.refresh_clock()
        return super().eventFilter(watched, event)

    def _focus_unscheduled_quick_add(self) -> None:
        if not self._sidebar_visible:
            self.set_sidebar_visible(True)
        self._sidebar.focus_quick_add()

    def set_sidebar_visible(self, visible: bool, *, persist: bool = True) -> None:
        self._sidebar_visible = bool(visible)
        self._sidebar.setVisible(self._sidebar_visible)
        self._sidebar_action.setChecked(self._sidebar_visible)
        if persist:
            self._repo.set_setting("sidebar_visible", "1" if self._sidebar_visible else "0")

    def toggle_sidebar(self) -> None:
        self.set_sidebar_visible(not self._sidebar_visible)

    def _handle_system_color_scheme_changed(self, _scheme) -> None:
        if self._theme_pref == "system" and not self._applying_theme:
            self._apply_theme()
            self.refresh_view()

    def _apply_theme(self) -> None:
        self._applying_theme = True
        try:
            app = QApplication.instance()
            if app is not None:
                hints = QGuiApplication.styleHints()
                if hints is not None and hasattr(hints, "setColorScheme"):
                    if self._theme_pref == "dark":
                        hints.setColorScheme(Qt.ColorScheme.Dark)
                    elif self._theme_pref == "light":
                        hints.setColorScheme(Qt.ColorScheme.Light)
                    else:
                        hints.setColorScheme(Qt.ColorScheme.Unknown)

            self._theme_name = resolve_theme_name(self._theme_pref)
            self._palette = get_theme(self._theme_name)

            if app is not None:
                app.setPalette(build_qt_palette(self._palette))
                app.setStyleSheet(build_stylesheet(self._palette))

            # Update crisp vector icons to match the active palette
            icon_color = self._palette.text_secondary
            self._sidebar_btn.setIcon(sidebar_icon(icon_color, 16))
            self._prev_btn.setIcon(chevron_left_icon(icon_color, 15))
            self._next_btn.setIcon(chevron_right_icon(icon_color, 15))
            self._search_btn.setIcon(search_icon(icon_color, 16))
            self._focus_timer.apply_palette(self._palette)
            self._sync_category_filter_button()
            self._sidebar.apply_palette(self._palette)
            if self._manual_dialog is not None:
                self._manual_dialog.apply_palette(self._palette)
            if self._tour_overlay is not None:
                self._tour_overlay.apply_palette(self._palette)

            self._theme_system_action.setChecked(self._theme_pref == "system")
            self._theme_light_action.setChecked(self._theme_pref == "light")
            self._theme_dark_action.setChecked(self._theme_pref == "dark")
        finally:
            self._applying_theme = False

    def set_theme(self, preference: str) -> None:
        if preference not in {"system", "light", "dark"}:
            return
        self._theme_pref = preference
        self._repo.set_setting("theme", preference)
        self._apply_theme()
        self.refresh_view()

    def toggle_theme(self) -> None:
        target = "light" if self._theme_name == "dark" else "dark"
        self.set_theme(target)

    def _toggle_24h_clock(self, checked: bool) -> None:
        self._use_24h = bool(checked)
        self._repo.set_setting("use_24h", "1" if self._use_24h else "0")
        self.refresh_view()

    def set_first_weekday(self, first_weekday: int) -> None:
        if first_weekday not in {0, 5, 6}:
            return
        self._first_weekday = first_weekday
        self._repo.set_setting("first_weekday", str(self._first_weekday))
        for wd, act in self._week_start_actions.items():
            act.setChecked(wd == self._first_weekday)
        if (
            self._displayed_week_start
            <= self._focused_date
            < self._displayed_week_start + timedelta(days=7)
        ):
            anchor = self._focused_date
        else:
            anchor = self._displayed_week_start + timedelta(days=3)
        self._displayed_week_start = week_start_for(anchor, self._first_weekday)
        self.refresh_view()

    def _toggle_week_start_day(self, start_monday: bool) -> None:
        self.set_first_weekday(0 if start_monday else DEFAULT_FIRST_WEEKDAY)

    def set_view_mode(self, mode: Literal["month", "week", "day", "docs"]) -> None:
        if mode not in {"month", "week", "day", "docs"}:
            return
        self._doc_view.flush_pending_save()
        previous = self._view_mode
        if mode == "docs" and previous in {"month", "week", "day"}:
            self._return_view_mode = previous
        self._view_mode = mode
        self._repo.set_setting("view_mode", mode)

        if mode == "day" and previous == "week":
            today = self._clock.today()
            if self._displayed_week_start <= today < self._displayed_week_start + timedelta(days=7):
                self._focused_date = today
            elif not (
                self._displayed_week_start
                <= self._focused_date
                < self._displayed_week_start + timedelta(days=7)
            ):
                self._focused_date = self._displayed_week_start
        elif mode == "week":
            self._displayed_week_start = week_start_for(self._focused_date, self._first_weekday)

        self._sidebar.mini_calendar.sync_month(self._focused_date.year, self._focused_date.month)
        self.refresh_view()

    def focus_day(self, target: date) -> None:
        """Jump straight into 1-day Focus view for any chosen date."""
        self._doc_view.flush_pending_save()
        self._focused_date = target
        self._displayed_week_start = week_start_for(target, self._first_weekday)
        self._view_mode = "day"
        self._repo.set_setting("view_mode", "day")
        self._sidebar.mini_calendar.sync_month(target.year, target.month)
        self.refresh_view()

    def open_day_document(self, doc_id: int, ref_date: date) -> None:
        """Jump straight to the clicked Document's tab inside the dedicated Docs workspace."""
        self._doc_view.flush_pending_save()
        if self._view_mode in {"month", "week", "day"}:
            self._return_view_mode = self._view_mode
        self._focused_date = ref_date
        self._active_document_id = doc_id
        self._displayed_week_start = week_start_for(ref_date, self._first_weekday)
        self._view_mode = "docs"
        self._repo.set_setting("view_mode", "docs")
        self._sidebar.mini_calendar.sync_month(ref_date.year, ref_date.month)
        self.refresh_view()
        self._doc_view.editor.setFocus()

    def _show_inbox_doc_context_menu(self, doc: Document, global_pos: QPoint) -> None:
        if doc.id is None:
            return
        doc_id = doc.id
        menu = QMenu(self)

        open_act = menu.addAction("Open Document")
        open_act.triggered.connect(lambda: self.open_inbox_document(doc))

        if not doc.completed:
            star_lbl = "Unpin from Top" if doc.pinned else "Pin / Star to Top"
            star_act = menu.addAction(star_lbl)
            star_act.triggered.connect(lambda: self._toggle_document_pinned(doc_id, not doc.pinned))

            same_group = [
                d.id for d in self._sidebar._documents if d.id is not None and d.pinned == doc.pinned
            ]
            if doc_id in same_group and len(same_group) > 1:
                g_idx = same_group.index(doc_id)
                if g_idx > 0:
                    up_act = menu.addAction("Move Up")
                    up_act.triggered.connect(
                        lambda: self._sidebar._handle_doc_row_dropped(doc_id, same_group[g_idx - 1], False)
                    )
                if g_idx < len(same_group) - 1:
                    down_act = menu.addAction("Move Down")
                    down_act.triggered.connect(
                        lambda: self._sidebar._handle_doc_row_dropped(doc_id, same_group[g_idx + 1], True)
                    )

        menu.addSeparator()
        today = self._clock.today()
        link_today = menu.addAction("Add Reference to Today")
        link_today.triggered.connect(lambda: self.handle_document_dropped_on_date(doc_id, today))

        link_tmrw = menu.addAction("Add Reference to Tomorrow")
        link_tmrw.triggered.connect(
            lambda: self.handle_document_dropped_on_date(doc_id, today + timedelta(days=1))
        )

        pick_menu = menu.addMenu("Add Reference to Date…")
        cal = QCalendarWidget(pick_menu)
        cal.setGridVisible(False)
        cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        cal.setFirstDayOfWeek(_qt_day_of_week(self._first_weekday))
        cal.setSelectedDate(QDate(today.year, today.month, today.day))

        def _on_pick(qd: QDate) -> None:
            self.handle_document_dropped_on_date(doc_id, date(qd.year(), qd.month(), qd.day()))
            menu.close()

        cal.clicked.connect(_on_pick)
        wact = QWidgetAction(pick_menu)
        wact.setDefaultWidget(cal)
        pick_menu.addAction(wact)

        menu.addSeparator()
        export_menu = menu.addMenu("Export")
        exp_pdf = export_menu.addAction("Export as PDF (.pdf)…")
        exp_pdf.triggered.connect(lambda: self.export_document_pdf_dialog(doc_id))
        exp_md = export_menu.addAction("Export as Markdown (.md)…")
        exp_md.triggered.connect(lambda: self.export_document_markdown_dialog(doc_id))

        menu.addSeparator()
        toggle_lbl = "Mark Incomplete (Return to Inbox)" if doc.completed else "Mark Completed"
        done_act = menu.addAction(toggle_lbl)
        done_act.triggered.connect(lambda: self._toggle_document_completed(doc_id, not doc.completed))

        del_act = menu.addAction("Delete Document")
        del_act.triggered.connect(lambda: self.delete_document(doc_id))

        del_all_act = menu.addAction("Delete All Documents…")
        del_all_act.triggered.connect(self.delete_all_documents)
        menu.exec(global_pos)

    def _show_calendar_doc_context_menu(
        self,
        doc: Document,
        ref_date: date,
        global_pos: QPoint,
    ) -> None:
        if doc.id is None:
            return
        doc_id = doc.id
        menu = QMenu(self)

        open_doc = menu.addAction("Open Document")
        open_doc.triggered.connect(lambda: self.open_day_document(doc_id, ref_date))

        if not doc.completed:
            star_lbl = "Unpin from Top" if doc.pinned else "Pin / Star to Top"
            star_act = menu.addAction(star_lbl)
            star_act.triggered.connect(lambda: self._toggle_document_pinned(doc_id, not doc.pinned))

            same_group = [
                d.id for d in self._sidebar._documents if d.id is not None and d.pinned == doc.pinned
            ]
            if doc_id in same_group and len(same_group) > 1:
                g_idx = same_group.index(doc_id)
                if g_idx > 0:
                    up_act = menu.addAction("Move Up")
                    up_act.triggered.connect(
                        lambda: self._sidebar._handle_doc_row_dropped(doc_id, same_group[g_idx - 1], False)
                    )
                if g_idx < len(same_group) - 1:
                    down_act = menu.addAction("Move Down")
                    down_act.triggered.connect(
                        lambda: self._sidebar._handle_doc_row_dropped(doc_id, same_group[g_idx + 1], True)
                    )

        menu.addSeparator()
        export_menu = menu.addMenu("Export")
        exp_pdf = export_menu.addAction("Export as PDF (.pdf)…")
        exp_pdf.triggered.connect(lambda: self.export_document_pdf_dialog(doc_id))
        exp_md = export_menu.addAction("Export as Markdown (.md)…")
        exp_md.triggered.connect(lambda: self.export_document_markdown_dialog(doc_id))

        menu.addSeparator()
        toggle_lbl = "Mark Incomplete (Return to Inbox)" if doc.completed else "Mark Completed"
        toggle_act = menu.addAction(toggle_lbl)
        toggle_act.triggered.connect(lambda: self._toggle_document_completed(doc_id, not doc.completed))

        unlink_act = menu.addAction(f"Remove Reference from {ref_date.strftime('%b %d')}")
        unlink_act.triggered.connect(lambda: self.handle_document_ref_dropped_on_inbox(doc_id, ref_date))

        menu.addSeparator()
        del_act = menu.addAction("Delete Document")
        del_act.triggered.connect(lambda: self.delete_document(doc_id))

        del_all_act = menu.addAction("Delete All Documents…")
        del_all_act.triggered.connect(self.delete_all_documents)
        menu.exec(global_pos)

    def go_previous(self) -> None:
        if self._view_mode == "month":
            self.jump_to_date(shift_month(self._focused_date, -1))
        elif self._view_mode == "day":
            self.jump_to_date(self._focused_date - timedelta(days=1))
        else:
            self.go_previous_week()

    def go_next(self) -> None:
        if self._view_mode == "month":
            self.jump_to_date(shift_month(self._focused_date, 1))
        elif self._view_mode == "day":
            self.jump_to_date(self._focused_date + timedelta(days=1))
        else:
            self.go_next_week()

    def go_previous_week(self) -> None:
        self._displayed_week_start -= timedelta(days=7)
        self._focused_date = self._displayed_week_start
        self._sidebar.mini_calendar.sync_month(self._focused_date.year, self._focused_date.month)
        self.refresh_view()

    def go_next_week(self) -> None:
        self._displayed_week_start += timedelta(days=7)
        self._focused_date = self._displayed_week_start
        self._sidebar.mini_calendar.sync_month(self._focused_date.year, self._focused_date.month)
        self.refresh_view()

    def go_today(self) -> None:
        self.jump_to_date(self._clock.today())

    def jump_to_date(self, target: date) -> None:
        self._doc_view.flush_pending_save()
        self._focused_date = target
        self._displayed_week_start = week_start_for(target, self._first_weekday)
        if self._view_mode == "docs":
            self._view_mode = "day"
            self._repo.set_setting("view_mode", "day")
        self._sidebar.mini_calendar.sync_month(target.year, target.month)
        self.refresh_view()

    def open_date_jumper(self) -> None:
        menu = QMenu(self)
        calendar = QCalendarWidget(menu)
        calendar.setGridVisible(False)
        calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        calendar.setFirstDayOfWeek(_qt_day_of_week(self._first_weekday))
        anchor = self._default_editor_date()
        calendar.setSelectedDate(QDate(anchor.year, anchor.month, anchor.day))

        def _on_pick(qd: QDate) -> None:
            self.jump_to_date(date(qd.year(), qd.month(), qd.day()))
            menu.close()

        calendar.clicked.connect(_on_pick)
        action = QWidgetAction(menu)
        action.setDefaultWidget(calendar)
        menu.addAction(action)
        menu.exec(self._week_range_btn.mapToGlobal(QPoint(0, self._week_range_btn.height() + 4)))

    def open_search_dialog(self) -> None:
        self._doc_view.flush_pending_save()
        dialog = SearchDialog(self._repo, use_24h=self._use_24h, parent=self)
        if dialog.exec() != SearchDialog.DialogCode.Accepted:
            return
        if dialog.selected_document is not None:
            doc = dialog.selected_document
            if doc.id is not None and doc.ref_dates:
                self.open_day_document(doc.id, doc.ref_dates[0])
            else:
                self.open_inbox_document(doc)
            return
        item = dialog.selected_item
        if item is None:
            return
        if item.local_start is not None:
            self.jump_to_date(item.local_start.date())
        elif item.start_date is not None:
            self.jump_to_date(item.start_date)
        elif not self._sidebar_visible:
            self.set_sidebar_visible(True)
        self.open_edit_dialog(item)

    def open_manual_dialog(self) -> None:
        if self._manual_dialog is None:
            self._manual_dialog = ManualDialog(palette=self._palette, parent=self)
            self._manual_dialog.action_requested.connect(self._handle_manual_action)
            self._manual_dialog.start_tour_requested.connect(self.start_guided_tour)
        else:
            self._manual_dialog.apply_palette(self._palette)
        self._manual_dialog.show()
        self._manual_dialog.raise_()
        self._manual_dialog.activateWindow()

    def _handle_manual_action(self, action_id: str) -> None:
        actions = {
            "switch_month": lambda: self.set_view_mode("month"),
            "switch_week": lambda: self.set_view_mode("week"),
            "switch_day": lambda: self.set_view_mode("day"),
            "go_today": self.go_today,
            "new_event": self.open_new_event_dialog,
            "new_task": self.open_new_task_dialog,
            "new_unscheduled": self.open_new_unscheduled_task_dialog,
            "focus_inbox": self._focus_unscheduled_quick_add,
            "toggle_sidebar": self.toggle_sidebar,
            "open_search": self.open_search_dialog,
            "open_jumper": self.open_date_jumper,
            "undo": self.undo_last_action,
            "toggle_theme": self.toggle_theme,
            "export_ics": self.export_ics_dialog,
            "backup_db": self.backup_database_dialog,
        }
        fn = actions.get(action_id)
        if fn is not None:
            fn()

    def start_guided_tour(self) -> None:
        if self._manual_dialog is not None and self._manual_dialog.isVisible():
            self._manual_dialog.hide()
        if not self._sidebar_visible:
            self.set_sidebar_visible(True)
        if self._tour_overlay is not None:
            self._tour_overlay.finish_tour()

        steps = [
            TourStep(
                title="Create Events & Tasks",
                description="Click + anytime to add a timed event, all-day span, or task with 30m/1h/2h duration chips.",
                target_widget=self._sidebar._add_btn,
                hint="Shortcuts: Ctrl+N (Event) • Ctrl+Shift+N (Task)",
            ),
            TourStep(
                title="Always-Visible Mini Calendar",
                description="Browse any month independently. Activity dots mark busy days; single-click to jump or double-click any date to focus it in Day view.",
                target_widget=self._sidebar.mini_calendar,
                hint="Tip: The subtle band highlights your active week.",
            ),
            TourStep(
                title="Unscheduled Inbox & Drag-and-Drop",
                description="Capture tasks without a date here. Drag any task straight onto a day in Week or Month view to schedule it, or drop a scheduled task back here to unschedule.",
                target_widget=self._sidebar._quick_input,
                hint="Shortcut: Ctrl+U to focus capture • Unfinished past tasks show a 1-click Move to Today bar.",
            ),
            TourStep(
                title="Date Jumper & Offline Search",
                description="Click the date heading to jump months ahead, step with < Today >, or use the search icon to find anything across titles and notes.",
                target_widget=self._week_range_btn,
                hint="Shortcuts: Ctrl+K (Search) • Ctrl+T (Today) • Alt+Left / Alt+Right",
            ),
            TourStep(
                title="Month, Week & Day Focus Views",
                description="Switch between the full monthly calendar, clean daily-list Week view (no empty hours), and spacious 1-day Focus view for any day.",
                target_widget=self._seg_track,
                hint="Shortcuts: Ctrl+1 (Month) • Ctrl+2 (Week) • Ctrl+3 (Day)",
            ),
            TourStep(
                title="Your Calendar Workspace",
                description="Click circular checkboxes to complete tasks (past tasks never auto-complete), hover any day for + Add, drag items across days, or right-click for quick actions.",
                target_widget=self._view_stack,
                hint="Shortcut: Ctrl+Z undoes edits, drags, moves, and deletes.",
            ),
        ]

        central = self.centralWidget()
        if central is None:
            return
        self._tour_overlay = TourOverlay(central, steps, palette=self._palette)
        self._tour_overlay.finished.connect(self._clear_tour_overlay)

    def _clear_tour_overlay(self) -> None:
        self._tour_overlay = None

    def refresh_clock(self) -> None:
        now = self._clock.now()
        current_today = now.date()
        if current_today != self._last_known_today:
            was_viewing_today_week = (
                self._displayed_week_start
                <= self._last_known_today
                < self._displayed_week_start + timedelta(days=7)
            )
            was_focused_on_today = self._focused_date == self._last_known_today
            self._last_known_today = current_today
            if was_focused_on_today:
                self._focused_date = current_today
            if was_viewing_today_week:
                self._displayed_week_start = week_start_for(current_today, self._first_weekday)
            self._sidebar.mini_calendar.sync_month(self._focused_date.year, self._focused_date.month)
            self.refresh_view()
        else:
            self._week_view.update_clock(now)
            self._day_view.update_clock(now)
            self._refresh_countdowns(now)

    def _jump_to_countdown_event(self, item: Item) -> None:
        if item.local_start is not None:
            self.jump_to_date(item.local_start.date())
        elif item.start_date is not None:
            self.jump_to_date(item.start_date)

    def _refresh_countdowns(self, now: datetime | None = None) -> None:
        cur_now = now or self._clock.now()
        events = self._repo.list_countdown_events(
            cur_now, category=self._active_category or None
        )
        self._sidebar.set_countdown_events(events, cur_now)

    def _refresh_mini_calendar(self) -> None:
        mini_year, mini_month = self._sidebar.mini_calendar.visible_year_month
        grid_dates = month_grid_dates(mini_year, mini_month, self._first_weekday)
        grid_start = grid_dates[0]
        grid_end_excl = grid_dates[-1] + timedelta(days=1)

        timed, all_day = self._repo.list_for_range(
            grid_start, grid_end_excl, category=self._active_category or None
        )
        active_dates: set[date] = set(self._repo.list_document_ref_dates_in_range(grid_start, grid_end_excl))
        for item in all_day:
            if item.start_date and item.end_date:
                cur = max(item.start_date, grid_start)
                stop = min(item.end_date, grid_end_excl)
                while cur < stop:
                    active_dates.add(cur)
                    cur += timedelta(days=1)
        for item in timed:
            if item.local_start and item.local_end:
                c_start = max(item.local_start, datetime.combine(grid_start, time.min))
                c_end = min(item.local_end, datetime.combine(grid_end_excl, time.min))
                if c_end > c_start:
                    cur_d = c_start.date()
                    last_d = (c_end - timedelta(minutes=1)).date()
                    while cur_d <= last_d:
                        active_dates.add(cur_d)
                        cur_d += timedelta(days=1)

        self._sidebar.set_mini_calendar_state(
            first_weekday=self._first_weekday,
            today=self._clock.today(),
            focused_date=self._focused_date,
            highlight_week_start=self._displayed_week_start if self._view_mode == "week" else None,
            active_dates=active_dates,
            palette=self._palette,
        )

    def _refresh_inbox(self) -> None:
        unscheduled_tasks = self._repo.list_unscheduled_tasks(category=self._active_category or None)
        inbox_docs = self._repo.list_inbox_documents()
        completed_docs = self._repo.list_completed_documents()
        self._sidebar.set_inbox_items(unscheduled_tasks, inbox_docs, completed_docs)

    def _on_focus_session_completed(self, label: str) -> None:
        self._toast.show_message(f"Focus session complete — {label}!", show_undo=False, duration_ms=5000)

    def set_category_filter(self, category: str) -> None:
        clean = (category or "").strip().lower()
        if clean not in CATEGORY_LABELS:
            clean = ""
        self._active_category = clean
        self._sync_category_filter_button()
        self.refresh_view()

    def _sync_category_filter_button(self) -> None:
        if self._active_category:
            lbl = CATEGORY_LABELS.get(self._active_category, self._active_category.title())
            self._category_filter_btn.setChecked(True)
            self._category_filter_btn.setText(f"{lbl} ▾")
            hex_c = category_color(self._active_category, self._palette)
            if hex_c:
                self._category_filter_btn.setIcon(_color_dot_icon(hex_c, 9))
        else:
            from PySide6.QtGui import QIcon

            self._category_filter_btn.setChecked(False)
            self._category_filter_btn.setText("All ▾")
            self._category_filter_btn.setIcon(QIcon())

    def _open_category_filter_menu(self) -> None:
        self._sync_category_filter_button()
        menu = QMenu(self)
        for key in CATEGORY_KEYS:
            label = "All Categories" if key == "" else CATEGORY_LABELS[key]
            act = menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(self._active_category == key)
            hex_c = category_color(key, self._palette)
            if hex_c:
                act.setIcon(_color_dot_icon(hex_c, 9))
            act.triggered.connect(lambda _=False, k=key: self.set_category_filter(k))
        menu.exec(self._category_filter_btn.mapToGlobal(self._category_filter_btn.rect().bottomLeft()))

    def refresh_view(self) -> None:
        now = self._clock.now()
        mode = self._view_mode

        self._month_mode_btn.setChecked(mode == "month")
        self._week_mode_btn.setChecked(mode == "week")
        self._day_mode_btn.setChecked(mode == "day")
        self._docs_mode_btn.setChecked(mode == "docs")
        self._view_month_action.setChecked(mode == "month")
        self._view_week_action.setChecked(mode == "week")
        self._view_day_action.setChecked(mode == "day")
        self._view_docs_action.setChecked(mode == "docs")

        is_calendar_mode = mode != "docs"
        self._prev_btn.setVisible(is_calendar_mode)
        self._today_btn.setVisible(is_calendar_mode)
        self._next_btn.setVisible(is_calendar_mode)
        self._week_range_btn.setEnabled(is_calendar_mode)

        if mode == "month":
            self._view_stack.setCurrentWidget(self._month_view)
            self._prev_btn.setToolTip("Previous month (Alt+Left)")
            self._next_btn.setToolTip("Next month (Alt+Right)")
            self._week_range_btn.setText(self._focused_date.strftime("%B %Y"))
            grid_dates = month_grid_dates(
                self._focused_date.year, self._focused_date.month, self._first_weekday
            )
            grid_end_excl = grid_dates[-1] + timedelta(days=1)
            timed_items, all_day_items = self._repo.list_for_range(
                grid_dates[0], grid_end_excl, category=self._active_category or None
            )
            month_docs = self._repo.list_documents_by_date_in_range(grid_dates[0], grid_end_excl)
            self._month_view.set_month_data(
                year=self._focused_date.year,
                month=self._focused_date.month,
                first_weekday=self._first_weekday,
                today=now.date(),
                focused_date=self._focused_date,
                timed_items=timed_items,
                all_day_items=all_day_items,
                palette=self._palette,
                use_24h=self._use_24h,
                docs_by_date=month_docs,
            )
        elif mode == "day":
            self._view_stack.setCurrentWidget(self._day_view)
            self._prev_btn.setToolTip("Previous day (Alt+Left)")
            self._next_btn.setToolTip("Next day (Alt+Right)")
            day_label = self._focused_date.strftime("%a, %b %d, %Y").replace(" 0", " ")
            self._week_range_btn.setText(day_label)
            timed_items, all_day_items = self._repo.list_for_day(
                self._focused_date, category=self._active_category or None
            )
            day_docs = self._repo.list_documents_for_day(self._focused_date)
            self._day_view.set_day_data(
                target_date=self._focused_date,
                now=now,
                timed_items=timed_items,
                all_day_items=all_day_items,
                palette=self._palette,
                use_24h=self._use_24h,
                documents=day_docs,
            )
        elif mode == "docs":
            self._view_stack.setCurrentWidget(self._doc_view)
            self._prev_btn.setToolTip("Previous day (Alt+Left)")
            self._next_btn.setToolTip("Next day (Alt+Right)")
            self._week_range_btn.setText("Documents")
            inbox_docs = self._repo.list_inbox_documents()
            tab_docs: list[Document] = list(inbox_docs)
            active_doc: Document | None = None
            if self._active_document_id is not None:
                found = self._repo.get_document(self._active_document_id)
                if found is not None:
                    active_doc = found
                    if all(d.id != found.id for d in tab_docs):
                        tab_docs.insert(0, found)
                else:
                    self._active_document_id = None
            if active_doc is None and tab_docs:
                active_doc = tab_docs[0]
                self._active_document_id = active_doc.id
            self._doc_view.set_return_label(self._return_view_mode.capitalize())
            self._doc_view.apply_palette(self._palette)
            self._doc_view.load_documents(self._focused_date, tab_docs, active_doc)
        else:
            self._view_stack.setCurrentWidget(self._week_view)
            self._prev_btn.setToolTip("Previous week (Alt+Left)")
            self._next_btn.setToolTip("Next week (Alt+Right)")
            self._week_range_btn.setText(_format_week_range(self._displayed_week_start))
            timed_items, all_day_items = self._repo.list_for_week(
                self._displayed_week_start, category=self._active_category or None
            )
            week_docs = self._repo.list_documents_by_date_in_range(
                self._displayed_week_start,
                self._displayed_week_start + timedelta(days=7),
            )
            self._week_view.set_week_data(
                week_start=self._displayed_week_start,
                now=now,
                timed_items=timed_items,
                all_day_items=all_day_items,
                palette=self._palette,
                use_24h=self._use_24h,
                docs_by_date=week_docs,
            )

        self._refresh_mini_calendar()
        self._refresh_countdowns(now)
        self._refresh_inbox()
        overdue_tasks = self._repo.list_overdue_tasks(now.date())
        self._sidebar.set_overdue_count(len(overdue_tasks))

    def _default_editor_date(self) -> date:
        if self._view_mode in {"day", "month"}:
            return self._focused_date
        today = self._clock.today()
        if self._displayed_week_start <= today < self._displayed_week_start + timedelta(days=7):
            return today
        return self._displayed_week_start

    # --- Undo Stack ---

    def _push_undo(self, entry: _UndoEntry, *, show_toast: bool = True) -> None:
        self._undo_stack.append(entry)
        if len(self._undo_stack) > MAX_UNDO_HISTORY:
            self._undo_stack.pop(0)
        if show_toast:
            self._toast.show_message(entry.label, show_undo=True)

    def _handle_undo_shortcut(self) -> None:
        focus = QApplication.focusWidget()
        if isinstance(focus, (QLineEdit, QPlainTextEdit, RichTextEdit)):
            focus.undo()
            return
        self.undo_last_action()

    def undo_last_action(self) -> bool:
        if not self._undo_stack:
            return False
        entry = self._undo_stack.pop()
        try:
            if entry.kind == "restore_deleted" and entry.snapshot is not None:
                restored = replace(entry.snapshot, id=None)
                self._repo.create(restored)
            elif entry.kind == "restore_updated" and entry.snapshot is not None:
                self._repo.update(entry.snapshot)
            elif entry.kind == "delete_created" and entry.created_id is not None:
                self._repo.delete(entry.created_id)
            elif entry.kind == "delete_created_batch" and entry.created_ids:
                for cid in entry.created_ids:
                    self._repo.delete(cid)
            elif entry.kind == "restore_batch" and entry.snapshots:
                for snap in entry.snapshots:
                    self._repo.update(snap)
            elif entry.kind == "restore_occ_completed" and entry.created_id is not None and entry.ref_date is not None:
                self._repo.set_task_completed(
                    entry.created_id,
                    entry.doc_completed_before,
                    occurrence_date=entry.ref_date,
                )
            elif entry.kind == "restore_doc_completed" and entry.doc_id is not None:
                self._repo.set_document_completed(entry.doc_id, entry.doc_completed_before)
            elif entry.kind == "restore_doc_deleted" and entry.doc_snapshot is not None:
                restored_doc = self._repo.restore_document(entry.doc_snapshot)
                self._active_document_id = restored_doc.id
            elif entry.kind == "restore_docs_deleted_batch" and entry.doc_snapshots:
                first_restored_id: int | None = None
                for snap in entry.doc_snapshots:
                    restored_doc = self._repo.restore_document(snap)
                    if first_restored_id is None:
                        first_restored_id = restored_doc.id
                self._active_document_id = first_restored_id
            elif entry.kind == "remove_doc_ref" and entry.doc_id is not None and entry.ref_date is not None:
                self._repo.remove_document_reference(entry.doc_id, entry.ref_date)
            elif entry.kind == "add_doc_ref" and entry.doc_id is not None and entry.ref_date is not None:
                self._repo.add_document_reference(entry.doc_id, entry.ref_date)
            elif (
                entry.kind == "move_doc_ref"
                and entry.doc_id is not None
                and entry.ref_date is not None
                and entry.ref_date_to is not None
            ):
                self._repo.move_document_reference(entry.doc_id, entry.ref_date_to, entry.ref_date)
        except (ValidationError, LookupError) as exc:
            QMessageBox.warning(self, "Could Not Undo", str(exc))
            return False

        self.refresh_view()
        self._toast.show_message(f"Undid: {entry.label}", show_undo=False, duration_ms=2500)
        return True

    # --- Context Menu & Quick Item Actions ---

    def _show_item_context_menu(self, item: Item, global_pos: QPoint) -> None:
        menu = QMenu(self)

        edit_action = menu.addAction("Edit…")
        edit_action.triggered.connect(lambda: self.open_edit_dialog(item))

        if item.is_task and item.id is not None:
            toggle_label = "Mark Incomplete" if item.completed else "Mark Completed"
            toggle_action = menu.addAction(toggle_label)
            toggle_action.triggered.connect(
                lambda: self._toggle_task_completion(
                    item.id, not item.completed, item.occurrence_date
                )
            )

        if item.is_scheduled:
            move_action = menu.addAction("Move to Tomorrow")
            move_action.triggered.connect(lambda: self.move_item_by_days(item, 1))
            if item.is_task:
                unsched_action = menu.addAction("Unschedule")
                unsched_action.triggered.connect(lambda: self.unschedule_task(item))
        elif item.is_task:
            if item.id is not None:
                task_ids = [t.id for t in self._sidebar._tasks if t.id is not None]
                if item.id in task_ids and len(task_ids) > 1:
                    t_idx = task_ids.index(item.id)
                    if t_idx > 0:
                        up_act = menu.addAction("Move Up")
                        up_act.triggered.connect(
                            lambda: self._sidebar._handle_task_row_dropped(item.id, task_ids[t_idx - 1], False)
                        )
                    if t_idx < len(task_ids) - 1:
                        down_act = menu.addAction("Move Down")
                        down_act.triggered.connect(
                            lambda: self._sidebar._handle_task_row_dropped(item.id, task_ids[t_idx + 1], True)
                        )
            sched_today = menu.addAction("Schedule for Today")
            sched_today.triggered.connect(lambda: self.schedule_task_on_date(item, self._clock.today()))
            sched_tomorrow = menu.addAction("Schedule for Tomorrow")
            sched_tomorrow.triggered.connect(
                lambda: self.schedule_task_on_date(item, self._clock.today() + timedelta(days=1))
            )

        dup_action = menu.addAction("Duplicate")
        dup_action.triggered.connect(lambda: self.duplicate_item(item))

        menu.addSeparator()

        del_action = menu.addAction("Delete")
        del_action.triggered.connect(lambda: self.delete_item(item))

        menu.exec(global_pos)

    def move_item_by_days(self, item: Item, days: int) -> None:
        if item.id is None or not item.is_scheduled:
            return
        before = self._repo.get(item.id)
        if before is None:
            return
        delta = timedelta(days=days)
        if before.schedule_kind == ScheduleKind.TIMED and before.local_start and before.local_end:
            updated = replace(
                before,
                local_start=before.local_start + delta,
                local_end=before.local_end + delta,
            )
        elif before.schedule_kind == ScheduleKind.ALL_DAY and before.start_date and before.end_date:
            updated = replace(
                before,
                start_date=before.start_date + delta,
                end_date=before.end_date + delta,
            )
        else:
            return

        self._repo.update(updated)
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Moved "{_short_title(before.title)}" to next day',
                kind="restore_updated",
                snapshot=before,
            )
        )

    def handle_item_dropped_on_date(self, item_id: int, target_date: date) -> None:
        """Schedule an Inbox task or move a scheduled event/task onto `target_date`."""
        before = self._repo.get(item_id)
        if before is None:
            return
        if not before.is_scheduled:
            self.schedule_task_on_date(before, target_date)
            return

        if before.schedule_kind == ScheduleKind.TIMED and before.local_start and before.local_end:
            delta_days = (target_date - before.local_start.date()).days
            if delta_days == 0:
                return
            delta = timedelta(days=delta_days)
            updated = replace(
                before,
                local_start=before.local_start + delta,
                local_end=before.local_end + delta,
            )
        elif before.schedule_kind == ScheduleKind.ALL_DAY and before.start_date and before.end_date:
            delta_days = (target_date - before.start_date).days
            if delta_days == 0:
                return
            delta = timedelta(days=delta_days)
            updated = replace(
                before,
                start_date=before.start_date + delta,
                end_date=before.end_date + delta,
            )
        else:
            return

        self._repo.update(updated)
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Moved "{_short_title(before.title)}" to {target_date.strftime("%b %d")}',
                kind="restore_updated",
                snapshot=before,
            )
        )

    def handle_item_dropped_on_inbox(self, item_id: int) -> None:
        """Unschedule a scheduled task when dropped onto the Left Rail Inbox."""
        item = self._repo.get(item_id)
        if item is not None and item.is_task and item.is_scheduled:
            self.unschedule_task(item)

    def move_overdue_tasks_to_today(self) -> int:
        """Shift all incomplete past-day tasks onto today (preserving durations) with batch Undo."""
        today = self._clock.today()
        overdue = self._repo.list_overdue_tasks(today)
        if not overdue:
            return 0

        snapshots: list[Item] = []
        for task in overdue:
            snapshots.append(task)
            if task.schedule_kind == ScheduleKind.TIMED and task.local_start and task.local_end:
                duration = task.local_end - task.local_start
                new_start = datetime.combine(today, task.local_start.time())
                updated = replace(task, local_start=new_start, local_end=new_start + duration)
            elif task.schedule_kind == ScheduleKind.ALL_DAY and task.start_date and task.end_date:
                span = task.end_date - task.start_date
                updated = replace(task, start_date=today, end_date=today + span)
            else:
                continue
            self._repo.update(updated)

        self.refresh_view()
        count = len(snapshots)
        self._push_undo(
            _UndoEntry(
                label=f"Moved {count} overdue task{'s' if count != 1 else ''} to Today",
                kind="restore_batch",
                snapshots=snapshots,
            )
        )
        return count

    def export_document_pdf_dialog(self, doc_id: int) -> None:
        self._doc_view.flush_pending_save()
        doc = self._repo.get_document(doc_id)
        if doc is None:
            return
        default_name = sanitize_export_filename(doc.display_title, ".pdf")
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Document as PDF",
            default_name,
            "PDF Documents (*.pdf);;All Files (*)",
        )
        if not path_str:
            return
        if not path_str.lower().endswith(".pdf"):
            path_str += ".pdf"
        try:
            export_document_to_pdf(doc.content_html, doc.display_title, path_str)
        except OSError as exc:
            QMessageBox.warning(self, "PDF Export Failed", str(exc))
            return
        self._toast.show_message(
            f'Exported "{_short_title(doc.display_title)}" to PDF',
            show_undo=False,
            duration_ms=3500,
        )

    def export_document_markdown_dialog(self, doc_id: int) -> None:
        self._doc_view.flush_pending_save()
        doc = self._repo.get_document(doc_id)
        if doc is None:
            return
        default_name = sanitize_export_filename(doc.display_title, ".md")
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Document as Markdown",
            default_name,
            "Markdown Files (*.md);;All Files (*)",
        )
        if not path_str:
            return
        if not path_str.lower().endswith(".md"):
            path_str += ".md"
        try:
            export_document_to_markdown(doc.content_html, path_str)
        except OSError as exc:
            QMessageBox.warning(self, "Markdown Export Failed", str(exc))
            return
        self._toast.show_message(
            f'Exported "{_short_title(doc.display_title)}" to Markdown',
            show_undo=False,
            duration_ms=3500,
        )

    def import_markdown_file(self, path_str: str) -> Document:
        """Import a local .md file as a formatted Calendro rich Document in Inbox and open it."""
        from pathlib import Path

        src = Path(path_str)
        md_text = src.read_text(encoding="utf-8-sig", errors="replace")
        self._doc_view.flush_pending_save()
        if self._view_mode in {"month", "week", "day"}:
            self._return_view_mode = self._view_mode

        created = self._repo.create_document(title=src.stem, content_html="", plain_text="")
        self._active_document_id = created.id
        self._view_mode = "docs"
        self._repo.set_setting("view_mode", "docs")
        self.refresh_view()

        self._doc_view.editor.insert_markdown(md_text)
        self._doc_view.flush_pending_save()
        saved = self._repo.get_document(created.id) if created.id is not None else created
        assert saved is not None
        self._toast.show_message(
            f'Imported "{_short_title(saved.display_title)}" from Markdown',
            show_undo=False,
            duration_ms=3500,
        )
        return saved

    def import_markdown_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import Markdown Document (.md)",
            "",
            "Markdown Files (*.md *.markdown);;All Files (*)",
        )
        if not path_str:
            return
        try:
            self.import_markdown_file(path_str)
        except OSError as exc:
            QMessageBox.warning(self, "Markdown Import Failed", str(exc))

    def import_ics_file(self, path_str: str) -> int:
        """Parse and import all valid VEVENT/VTODO items from an .ics file with batch Undo."""
        parsed = import_items_from_ics(path_str)
        if not parsed:
            self._toast.show_message("No events or tasks found in .ics file", show_undo=False, duration_ms=3000)
            return 0
        created_ids: list[int] = []
        for item in parsed:
            try:
                created = self._repo.create(item)
                if created.id is not None:
                    created_ids.append(created.id)
            except ValidationError:
                continue
        if not created_ids:
            self._toast.show_message("No valid events or tasks could be imported", show_undo=False, duration_ms=3000)
            return 0
        self.refresh_view()
        noun = "item" if len(created_ids) == 1 else "items"
        self._push_undo(
            _UndoEntry(
                label=f"Imported {len(created_ids)} {noun} from .ics",
                kind="delete_created_batch",
                created_ids=created_ids,
            )
        )
        return len(created_ids)

    def import_ics_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import Calendar (.ics)",
            "",
            "iCalendar Files (*.ics);;All Files (*)",
        )
        if not path_str:
            return
        try:
            self.import_ics_file(path_str)
        except OSError as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def export_ics_dialog(self) -> None:
        default_name = f"calendro-{self._clock.today().isoformat()}.ics"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Calendar (.ics)",
            default_name,
            "iCalendar Files (*.ics);;All Files (*)",
        )
        if not path_str:
            return
        try:
            count = export_items_to_ics(self._repo.list_all(), path_str)
        except OSError as exc:
            QMessageBox.warning(self, "Export Failed", str(exc))
            return
        self._toast.show_message(f"Exported {count} items to .ics", show_undo=False, duration_ms=3500)

    def backup_database_dialog(self) -> None:
        self._doc_view.flush_pending_save()
        default_name = f"calendro-backup-{self._clock.today().isoformat()}.db"
        path_str, _ = QFileDialog.getSaveFileName(
            self,
            "Backup Calendro Database",
            default_name,
            "SQLite Database (*.db);;All Files (*)",
        )
        if not path_str:
            return
        try:
            self._repo.backup_to(path_str)
        except Exception as exc:
            QMessageBox.warning(self, "Backup Failed", str(exc))
            return
        self._toast.show_message("Saved database backup", show_undo=False, duration_ms=3500)

    def restore_database_dialog(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Restore Calendro Backup",
            "",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not path_str:
            return
        reply = QMessageBox.question(
            self,
            "Restore Backup",
            "Replace all current local Calendro data with this backup?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._doc_view.flush_pending_save()
            self._repo.restore_from(path_str)
        except Exception as exc:
            QMessageBox.warning(self, "Restore Failed", str(exc))
            return
        self._undo_stack.clear()
        self.refresh_view()
        self._toast.show_message("Restored database backup", show_undo=False, duration_ms=3500)

    def schedule_task_on_date(self, item: Item, target_date: date) -> None:
        if item.id is None or not item.is_task:
            return
        before = self._repo.get(item.id)
        if before is None:
            return
        now = self._clock.now()
        start_hour = min(22, (now.hour + 1) % 24) if target_date == now.date() else 9
        start_dt = datetime.combine(target_date, time(start_hour, 0))
        end_dt = start_dt + timedelta(hours=1)
        updated = replace(
            before,
            schedule_kind=ScheduleKind.TIMED,
            local_start=start_dt,
            local_end=end_dt,
            start_date=None,
            end_date=None,
        )
        self._repo.update(updated)
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Scheduled "{_short_title(before.title)}" on {target_date.strftime("%b %d")}',
                kind="restore_updated",
                snapshot=before,
            )
        )

    def unschedule_task(self, item: Item) -> None:
        if item.id is None or not item.is_task or not item.is_scheduled:
            return
        before = self._repo.get(item.id)
        if before is None:
            return
        updated = replace(
            before,
            schedule_kind=ScheduleKind.NONE,
            local_start=None,
            local_end=None,
            start_date=None,
            end_date=None,
        )
        self._repo.update(updated)
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Unscheduled "{_short_title(before.title)}"',
                kind="restore_updated",
                snapshot=before,
            )
        )

    def duplicate_item(self, item: Item) -> None:
        copy = replace(item, id=None, created_at="", updated_at="")
        created = self._repo.create(copy)
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Duplicated "{_short_title(item.title)}"',
                kind="delete_created",
                created_id=created.id,
            )
        )

    def delete_item(self, item: Item) -> None:
        if item.id is None:
            return
        snapshot = self._repo.get(item.id)
        if snapshot is None:
            return
        if self._repo.delete(item.id):
            self.refresh_view()
            self._push_undo(
                _UndoEntry(
                    label=f'Deleted "{_short_title(snapshot.title)}"',
                    kind="restore_deleted",
                    snapshot=snapshot,
                )
            )

    # --- Dialogs & Direct Mutations ---

    def open_new_event_dialog(self) -> None:
        now = self._clock.now()
        default_hour = min(23, (now.hour + 1) % 24)
        self._run_editor(
            default_kind=ItemKind.EVENT,
            default_schedule=ScheduleKind.TIMED,
            default_date=self._default_editor_date(),
            default_hour=default_hour,
        )

    def open_new_task_dialog(self) -> None:
        now = self._clock.now()
        default_hour = min(23, (now.hour + 1) % 24)
        self._run_editor(
            default_kind=ItemKind.TASK,
            default_schedule=ScheduleKind.TIMED,
            default_date=self._default_editor_date(),
            default_hour=default_hour,
        )

    def open_new_unscheduled_task_dialog(self) -> None:
        self._run_editor(
            default_kind=ItemKind.TASK,
            default_schedule=ScheduleKind.NONE,
            default_date=self._default_editor_date(),
            default_hour=9,
        )

    def _open_new_at_slot(self, slot_date: date, hour: int) -> None:
        self._run_editor(
            default_kind=ItemKind.EVENT,
            default_schedule=ScheduleKind.TIMED,
            default_date=slot_date,
            default_hour=hour,
        )

    def _open_new_all_day_at_date(self, slot_date: date) -> None:
        self._run_editor(
            default_kind=ItemKind.EVENT,
            default_schedule=ScheduleKind.ALL_DAY,
            default_date=slot_date,
            default_hour=9,
        )

    def open_edit_dialog(self, item: Item) -> None:
        target = item
        if item.is_recurring and item.id is not None:
            canonical = self._repo.get(item.id)
            if canonical is not None:
                target = canonical
        self._run_editor(existing_item=target)

    def _run_editor(
        self,
        *,
        existing_item: Item | None = None,
        default_kind: ItemKind = ItemKind.EVENT,
        default_schedule: ScheduleKind = ScheduleKind.TIMED,
        default_date: date | None = None,
        default_hour: int = 9,
    ) -> None:
        dialog = ItemEditorDialog(
            existing_item=existing_item,
            default_kind=default_kind,
            default_schedule=default_schedule,
            default_date=default_date,
            default_hour=default_hour,
            use_24h=self._use_24h,
            first_weekday=self._first_weekday,
            parent=self,
        )
        if dialog.exec() != ItemEditorDialog.DialogCode.Accepted:
            return

        try:
            if dialog.delete_requested and existing_item is not None and existing_item.id is not None:
                self.delete_item(existing_item)
                return
            if dialog.result_item is not None:
                if existing_item is None:
                    created = self._repo.create(dialog.result_item)
                    self.refresh_view()
                    self._push_undo(
                        _UndoEntry(
                            label=f'Added "{_short_title(created.title)}"',
                            kind="delete_created",
                            created_id=created.id,
                        ),
                        show_toast=False,
                    )
                else:
                    before = self._repo.get(existing_item.id) if existing_item.id is not None else None
                    updated = self._repo.update(dialog.result_item)
                    self.refresh_view()
                    if before is not None:
                        self._push_undo(
                            _UndoEntry(
                                label=f'Updated "{_short_title(updated.title)}"',
                                kind="restore_updated",
                                snapshot=before,
                            )
                        )
        except (ValidationError, LookupError) as exc:
            QMessageBox.warning(self, "Could Not Save Item", str(exc))

    def _create_quick_unscheduled_task(self, title: str) -> None:
        try:
            created = self._repo.create(
                Item(
                    id=None,
                    kind=ItemKind.TASK,
                    title=title,
                    schedule_kind=ScheduleKind.NONE,
                )
            )
        except ValidationError as exc:
            QMessageBox.warning(self, "Invalid Task", str(exc))
            return
        self.refresh_view()
        self._push_undo(
            _UndoEntry(
                label=f'Added "{_short_title(created.title)}"',
                kind="delete_created",
                created_id=created.id,
            ),
            show_toast=False,
        )

    def _toggle_task_completion(
        self,
        item_id: int,
        completed: bool,
        occurrence_date: date | None = None,
    ) -> None:
        before = self._repo.get(item_id)
        try:
            updated = self._repo.set_task_completed(
                item_id, completed, occurrence_date=occurrence_date
            )
        except (ValidationError, LookupError) as exc:
            QMessageBox.warning(self, "Could Not Update Task", str(exc))
            return
        self.refresh_view()
        if before is not None:
            verb = "Completed" if completed else "Reopened"
            if before.is_recurring and occurrence_date is not None:
                self._push_undo(
                    _UndoEntry(
                        label=f'{verb} "{_short_title(updated.title)}" ({occurrence_date.strftime("%b %d")})',
                        kind="restore_occ_completed",
                        created_id=item_id,
                        ref_date=occurrence_date,
                        doc_completed_before=not completed,
                    )
                )
            else:
                self._push_undo(
                    _UndoEntry(
                        label=f'{verb} "{_short_title(updated.title)}"',
                        kind="restore_updated",
                        snapshot=before,
                    )
                )
