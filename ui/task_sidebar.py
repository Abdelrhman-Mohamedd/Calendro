"""Left navigation rail combining brand header, mini month calendar, circular-check Inbox, and footer controls."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.models import Item
from ui.icons import help_icon, plus_icon, settings_icon, theme_icon
from ui.mini_calendar import MiniMonthWidget
from ui.styles import LIGHT_THEME, ThemePalette

MIME_ITEM_ID = "application/x-calendro-item-id"


def _draw_circle_checkbox(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    checked: bool,
    palette: ThemePalette,
) -> None:
    painter.save()
    if checked:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.task_stripe))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        tick_color = "#0F1012" if palette.name == "dark" else "#FFFFFF"
        pen = QPen(QColor(tick_color), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - radius * 0.42, cy + radius * 0.04), QPointF(cx - radius * 0.10, cy + radius * 0.36))
        painter.drawLine(QPointF(cx - radius * 0.10, cy + radius * 0.36), QPointF(cx + radius * 0.46, cy - radius * 0.34))
    else:
        painter.setPen(QPen(QColor(palette.text_muted), 1.35))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
    painter.restore()


class _InboxTaskRow(QWidget):
    """Custom-painted Inbox task row with circular checkbox and optional inline note line."""

    toggled = Signal(int, bool)
    activated = Signal(object)
    context_menu_requested = Signal(object, object)

    def __init__(self, task: Item, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._task = task
        self._palette = palette
        self._hovered = False
        self._cb_rect = QRectF(4, 6, 18, 18)
        self._drag_start_pos: QPointF | None = None
        self._drag_started = False
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44 if task.notes else 30)

        tip = "Click to edit • Drag onto any day to schedule • Right-click for quick actions"
        if task.notes:
            preview = task.notes if len(task.notes) <= 120 else task.notes[:117] + "..."
            tip = f"{preview}\n\n{tip}"
        self.setToolTip(tip)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._cb_rect.adjusted(-2, -2, 4, 4).contains(pos) and self._task.id is not None:
                self.toggled.emit(self._task.id, not self._task.completed)
                self._drag_start_pos = None
                return
            self._drag_start_pos = pos
            self._drag_started = False
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._drag_start_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and self._task.id is not None
        ):
            dist = (event.position() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_started = True
                self._drag_start_pos = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(MIME_ITEM_ID, str(self._task.id).encode("utf-8"))
                drag.setMimeData(mime)
                drag.setPixmap(self.grab())
                drag.exec(Qt.DropAction.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._drag_start_pos is not None and not self._drag_started:
                self._drag_start_pos = None
                self.activated.emit(self._task)
                return
            self._drag_start_pos = None
            self._drag_started = False
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(self._task, event.globalPos())
        event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette

        if self._hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.hover_tint))
            p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 6.0, 6.0)

        cy = 15.0
        _draw_circle_checkbox(p, 13.0, cy, 5.6, self._task.completed, pal)

        title_font = QFont(self.font())
        title_font.setPointSize(9)
        title_font.setWeight(QFont.Weight.Medium)
        title_font.setStrikeOut(self._task.completed)
        p.setFont(title_font)
        p.setPen(QColor(pal.completed_text if self._task.completed else pal.text_primary))

        text_x = 28.0
        avail_w = max(20.0, self.width() - text_x - 6.0)
        elided_title = QFontMetrics(title_font).elidedText(
            self._task.title, Qt.TextElideMode.ElideRight, int(avail_w)
        )
        p.drawText(
            QRectF(text_x, 5.0, avail_w, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_title,
        )

        if self._task.notes:
            note_font = QFont(self.font())
            note_font.setPointSize(8)
            p.setFont(note_font)
            p.setPen(QColor(pal.text_muted))
            single = self._task.notes.replace("\n", " ")
            elided_note = QFontMetrics(note_font).elidedText(
                single, Qt.TextElideMode.ElideRight, int(avail_w)
            )
            p.drawText(
                QRectF(text_x, 24.0, avail_w, 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_note,
            )


class TaskSidebar(QFrame):
    """Left navigation rail: Calendro brand + '+' CTA, Mini Month Calendar, Inbox, and footer controls."""

    new_item_clicked = Signal()
    new_unscheduled_clicked = Signal()
    quick_add_submitted = Signal(str)
    task_activated = Signal(object)
    task_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    task_toggled = Signal(int, bool)
    date_selected = Signal(object)  # (date,)
    date_focus_requested = Signal(object)  # (date,)
    mini_month_browsed = Signal(int, int)  # (year, month)
    theme_toggle_clicked = Signal()
    manual_clicked = Signal()
    overdue_move_requested = Signal()
    item_dropped_on_inbox = Signal(int)  # (item_id,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("leftRail")
        self.setMinimumWidth(236)
        self.setMaximumWidth(320)
        self.setAcceptDrops(True)
        self._palette: ThemePalette = LIGHT_THEME
        self._tasks: list[Item] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(12)

        # Top brand row + high-contrast '+' button
        top_row = QHBoxLayout()
        top_row.setContentsMargins(2, 0, 0, 0)
        top_row.setSpacing(8)
        brand = QLabel("Calendro")
        brand.setObjectName("brandTitle")
        top_row.addWidget(brand)
        top_row.addStretch(1)

        self._add_btn = QPushButton()
        self._add_btn.setObjectName("railAddButton")
        self._add_btn.setFixedSize(28, 28)
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setToolTip("New event or task (Ctrl+N / Ctrl+Shift+N)")
        self._add_btn.clicked.connect(self.new_item_clicked.emit)
        top_row.addWidget(self._add_btn)
        root.addLayout(top_row)

        # Permanent interactive Mini Month Calendar
        self._mini_calendar = MiniMonthWidget(self)
        self._mini_calendar.date_selected.connect(self.date_selected.emit)
        self._mini_calendar.date_focus_requested.connect(self.date_focus_requested.emit)
        self._mini_calendar.month_browsed.connect(self.mini_month_browsed.emit)
        root.addWidget(self._mini_calendar)

        # Subtle hairline divider
        divider = QFrame(self)
        divider.setObjectName("railDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        # Quiet manual overdue-tasks rollover banner (only visible when past incomplete tasks exist)
        self._overdue_btn = QPushButton()
        self._overdue_btn.setObjectName("overdueBanner")
        self._overdue_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overdue_btn.setToolTip("Move unfinished tasks from past days to today (undoable with Ctrl+Z)")
        self._overdue_btn.clicked.connect(self.overdue_move_requested.emit)
        self._overdue_btn.hide()
        root.addWidget(self._overdue_btn)

        # Inbox header
        inbox_row = QHBoxLayout()
        inbox_row.setContentsMargins(2, 2, 0, 0)
        inbox_row.setSpacing(6)
        self._inbox_label = QLabel("INBOX  •  0")
        self._inbox_label.setObjectName("sectionLabel")
        inbox_row.addWidget(self._inbox_label)
        inbox_row.addStretch(1)

        self._new_inbox_btn = QPushButton()
        self._new_inbox_btn.setObjectName("ghostIconButton")
        self._new_inbox_btn.setFixedSize(22, 22)
        self._new_inbox_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_inbox_btn.setToolTip("Open editor for unscheduled task")
        self._new_inbox_btn.clicked.connect(self.new_unscheduled_clicked.emit)
        inbox_row.addWidget(self._new_inbox_btn)
        root.addLayout(inbox_row)

        # Inline quick capture
        self._quick_input = QLineEdit()
        self._quick_input.setPlaceholderText("Capture a task…")
        self._quick_input.setAccessibleName("Quick add unscheduled task")
        self._quick_input.returnPressed.connect(self._handle_quick_add)
        root.addWidget(self._quick_input)

        # Scrollable Inbox rows
        self._list_container = QWidget()
        self._list_container.setObjectName("sidebarListContainer")
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)

        self._empty_label = QLabel("Inbox is clear.\nCapture tasks above to schedule later.")
        self._empty_label.setObjectName("mutedLabel")
        self._empty_label.setWordWrap(True)
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._list_layout.addWidget(self._empty_label)
        self._list_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("sidebarScroll")
        scroll.setWidget(self._list_container)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll, 1)

        # Quiet bottom footer bar (Theme icon + Settings menu icon)
        footer_div = QFrame(self)
        footer_div.setObjectName("railDivider")
        footer_div.setFixedHeight(1)
        root.addWidget(footer_div)

        footer = QHBoxLayout()
        footer.setContentsMargins(0, 2, 0, 0)
        footer.setSpacing(4)

        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("ghostIconButton")
        self._theme_btn.setFixedSize(28, 28)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self.theme_toggle_clicked.emit)
        footer.addWidget(self._theme_btn)

        self._settings_btn = QPushButton()
        self._settings_btn.setObjectName("ghostIconButton")
        self._settings_btn.setFixedSize(28, 28)
        self._settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._settings_btn.setToolTip("Display & data preferences")
        footer.addWidget(self._settings_btn)

        self._manual_btn = QPushButton()
        self._manual_btn.setObjectName("ghostIconButton")
        self._manual_btn.setFixedSize(28, 28)
        self._manual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._manual_btn.setToolTip("User Manual & Shortcuts (F1)")
        self._manual_btn.clicked.connect(self.manual_clicked.emit)
        footer.addWidget(self._manual_btn)

        footer.addStretch(1)
        root.addLayout(footer)

    @property
    def mini_calendar(self) -> MiniMonthWidget:
        return self._mini_calendar

    def set_settings_menu(self, menu: QMenu) -> None:
        self._settings_btn.setMenu(menu)

    def focus_quick_add(self) -> None:
        self._quick_input.setFocus()
        self._quick_input.selectAll()

    def _handle_quick_add(self) -> None:
        text = self._quick_input.text().strip()
        if not text:
            return
        self._quick_input.clear()
        self.quick_add_submitted.emit(text)

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        is_dark = palette.name == "dark"
        self._add_btn.setIcon(plus_icon(palette.accent_text, 15))
        self._new_inbox_btn.setIcon(plus_icon(palette.text_muted, 13))
        self._theme_btn.setIcon(theme_icon(palette.text_secondary, is_dark, 16))
        self._theme_btn.setToolTip(
            "Switch to Light mode (Ctrl+D)" if is_dark else "Switch to Dark mode (Ctrl+D)"
        )
        self._settings_btn.setIcon(settings_icon(palette.text_secondary, 16))
        self._manual_btn.setIcon(help_icon(palette.text_secondary, 16))
        self.set_tasks(self._tasks)

    def set_mini_calendar_state(
        self,
        *,
        first_weekday: int,
        today: date,
        focused_date: date,
        highlight_week_start: date | None,
        active_dates: set[date],
        palette: ThemePalette,
    ) -> None:
        self._mini_calendar.set_state(
            first_weekday=first_weekday,
            today=today,
            focused_date=focused_date,
            highlight_week_start=highlight_week_start,
            active_dates=active_dates,
            palette=palette,
        )

    def set_overdue_count(self, count: int) -> None:
        if count > 0:
            self._overdue_btn.setText(f"{count} overdue  •  Move to Today")
            self._overdue_btn.show()
        else:
            self._overdue_btn.hide()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            raw = bytes(event.mimeData().data(MIME_ITEM_ID)).decode("utf-8", errors="ignore")
            try:
                item_id = int(raw)
            except ValueError:
                return
            event.acceptProposedAction()
            self.item_dropped_on_inbox.emit(item_id)
            return
        super().dropEvent(event)

    def set_tasks(self, tasks: list[Item]) -> None:
        self._tasks = list(tasks)
        self._inbox_label.setText(f"INBOX  •  {len(tasks)}")

        while self._list_layout.count() > 0:
            child = self._list_layout.takeAt(0)
            widget = child.widget()
            if widget is not None and widget is not self._empty_label:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if not tasks:
            self._empty_label.show()
            self._list_layout.addWidget(self._empty_label)
            self._list_layout.addStretch(1)
            return

        self._empty_label.hide()
        for task in tasks:
            row = _InboxTaskRow(task, self._palette, self._list_container)
            row.toggled.connect(self.task_toggled.emit)
            row.activated.connect(self.task_activated.emit)
            row.context_menu_requested.connect(self.task_context_menu_requested.emit)
            self._list_layout.addWidget(row)

        self._list_layout.addStretch(1)
