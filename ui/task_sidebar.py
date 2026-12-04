"""Left navigation rail combining brand header, mini month calendar, circular-check Inbox, and footer controls."""

from __future__ import annotations

from datetime import date, datetime

from PySide6.QtCore import QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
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

from core.calendar_logic import format_event_countdown
from core.models import Document, Item
from ui.icons import document_icon, help_icon, plus_icon, settings_icon, star_icon, theme_icon
from ui.mini_calendar import MiniMonthWidget
from ui.styles import LIGHT_THEME, ThemePalette, category_color

MIME_ITEM_ID = "application/x-calendro-item-id"
MIME_DOC_ID = "application/x-calendro-doc-id"
MIME_DOC_REF = "application/x-calendro-doc-ref"


def _draw_circle_checkbox(
    painter: QPainter,
    cx: float,
    cy: float,
    radius: float,
    checked: bool,
    palette: ThemePalette,
    *,
    accent_color: str | None = None,
) -> None:
    painter.save()
    ring = accent_color or (palette.task_stripe if checked else palette.text_muted)
    if checked:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ring))
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
        tick_color = "#0F1012" if palette.name == "dark" else "#FFFFFF"
        pen = QPen(QColor(tick_color), 1.6)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx - radius * 0.42, cy + radius * 0.04), QPointF(cx - radius * 0.10, cy + radius * 0.36))
        painter.drawLine(QPointF(cx - radius * 0.10, cy + radius * 0.36), QPointF(cx + radius * 0.46, cy - radius * 0.34))
    else:
        painter.setPen(QPen(QColor(ring), 1.35))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)
    painter.restore()


class _InboxTaskRow(QWidget):
    """Custom-painted Inbox task row with circular checkbox, drag-to-reorder, and drag-to-schedule."""

    toggled = Signal(int, bool)
    activated = Signal(object)
    context_menu_requested = Signal(object, object)
    row_dropped = Signal(int, int, bool)  # (dragged_item_id, target_item_id, insert_after)

    def __init__(self, task: Item, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._task = task
        self._palette = palette
        self._hovered = False
        self._cb_rect = QRectF(4, 6, 18, 18)
        self._drag_start_pos: QPointF | None = None
        self._drag_started = False
        self._drop_pos: str | None = None  # "above" | "below"
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44 if task.notes else 30)

        tip = "Click to edit • Drag up/down to reorder • Drag onto any day to schedule"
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

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            self._drop_pos = "below" if event.position().y() >= self.height() / 2.0 else "above"
            self.update()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            new_pos = "below" if event.position().y() >= self.height() / 2.0 else "above"
            if new_pos != self._drop_pos:
                self._drop_pos = new_pos
                self.update()
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_pos = None
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        drop_pos = self._drop_pos or ("below" if event.position().y() >= self.height() / 2.0 else "above")
        self._drop_pos = None
        self.update()
        if event.mimeData().hasFormat(MIME_ITEM_ID) and self._task.id is not None:
            raw = bytes(event.mimeData().data(MIME_ITEM_ID)).decode("utf-8", errors="ignore")
            try:
                dragged_id = int(raw)
            except ValueError:
                return
            event.acceptProposedAction()
            if dragged_id != self._task.id:
                self.row_dropped.emit(dragged_id, self._task.id, drop_pos == "below")
            return
        super().dropEvent(event)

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
        cat_hex = category_color(self._task.category, pal)
        _draw_circle_checkbox(p, 13.0, cy, 5.6, self._task.completed, pal, accent_color=cat_hex)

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

        if self._drop_pos is not None:
            y = 1.0 if self._drop_pos == "above" else float(self.height()) - 2.5
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.now_line))
            p.drawRoundedRect(QRectF(2.0, y, float(self.width()) - 4.0, 2.0), 1.0, 1.0)


def _draw_mini_doc_icon(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.save()
    pen = QPen(color, 1.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    l, t, r, b = rect.left(), rect.top(), rect.right(), rect.bottom()
    fold = 2.6
    painter.drawLine(QPointF(l, t), QPointF(r - fold, t))
    painter.drawLine(QPointF(r - fold, t), QPointF(r, t + fold))
    painter.drawLine(QPointF(r, t + fold), QPointF(r, b))
    painter.drawLine(QPointF(r, b), QPointF(l, b))
    painter.drawLine(QPointF(l, b), QPointF(l, t))
    painter.drawLine(QPointF(l + 2.0, t + rect.height() * 0.58), QPointF(r - 2.0, t + rect.height() * 0.58))
    painter.drawLine(QPointF(l + 2.0, t + rect.height() * 0.78), QPointF(r - 3.2, t + rect.height() * 0.78))
    painter.restore()


def _format_ref_dates_subtitle(ref_dates: tuple[date, ...]) -> str:
    if not ref_dates:
        return ""
    labels = [d.strftime("%b %d").replace(" 0", " ") for d in ref_dates[:3]]
    suffix = f" +{len(ref_dates) - 3}" if len(ref_dates) > 3 else ""
    return "Linked: " + ", ".join(labels) + suffix


class _InboxDocumentRow(QWidget):
    """Custom-painted Inbox Document row: circular completion checkbox, drag-to-reorder, drag-to-day ref."""

    toggled = Signal(int, bool)  # (doc_id, completed)
    activated = Signal(object)  # (Document,)
    context_menu_requested = Signal(object, object)  # (Document, QPoint)
    row_dropped = Signal(int, int, bool)  # (dragged_doc_id, target_doc_id, insert_after)

    def __init__(self, doc: Document, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._doc = doc
        self._palette = palette
        self._hovered = False
        self._cb_rect = QRectF(4, 6, 18, 18)
        self._drag_start_pos: QPointF | None = None
        self._drag_started = False
        self._drop_pos: str | None = None  # "above" | "below"
        self.setMouseTracking(True)
        self.setAcceptDrops(not doc.completed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._subtitle = _format_ref_dates_subtitle(doc.ref_dates) or doc.preview_snippet
        self.setFixedHeight(44 if self._subtitle else 32)

        tip_parts = [doc.display_title]
        if doc.ref_dates:
            tip_parts.append(_format_ref_dates_subtitle(doc.ref_dates))
        elif doc.preview_snippet:
            tip_parts.append(doc.preview_snippet[:120])
        tip_parts.append("Click to open • Drag up/down to reorder • Drag onto any day to link")
        self.setToolTip("\n".join(tip_parts))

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
            if self._cb_rect.adjusted(-2, -2, 4, 4).contains(pos) and self._doc.id is not None:
                self.toggled.emit(self._doc.id, not self._doc.completed)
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
            and self._doc.id is not None
        ):
            dist = (event.position() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                self._drag_started = True
                self._drag_start_pos = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(MIME_DOC_ID, str(self._doc.id).encode("utf-8"))
                drag.setMimeData(mime)
                drag.setPixmap(self.grab())
                drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._drag_start_pos is not None and not self._drag_started:
                self._drag_start_pos = None
                self.activated.emit(self._doc)
                return
            self._drag_start_pos = None
            self._drag_started = False
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self._doc.completed and event.mimeData().hasFormat(MIME_DOC_ID):
            self._drop_pos = "below" if event.position().y() >= self.height() / 2.0 else "above"
            self.update()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if not self._doc.completed and event.mimeData().hasFormat(MIME_DOC_ID):
            new_pos = "below" if event.position().y() >= self.height() / 2.0 else "above"
            if new_pos != self._drop_pos:
                self._drop_pos = new_pos
                self.update()
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_pos = None
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        drop_pos = self._drop_pos or ("below" if event.position().y() >= self.height() / 2.0 else "above")
        self._drop_pos = None
        self.update()
        if not self._doc.completed and event.mimeData().hasFormat(MIME_DOC_ID) and self._doc.id is not None:
            raw = bytes(event.mimeData().data(MIME_DOC_ID)).decode("utf-8", errors="ignore")
            try:
                dragged_id = int(raw)
            except ValueError:
                return
            event.acceptProposedAction()
            if dragged_id != self._doc.id:
                self.row_dropped.emit(dragged_id, self._doc.id, drop_pos == "below")
            return
        super().dropEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(self._doc, event.globalPos())
        event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette
        accent = QColor(pal.text_muted if self._doc.completed else pal.now_line)

        bg = QColor(accent)
        bg.setAlpha((28 if self._hovered else 12) if self._doc.completed else (34 if self._hovered else 16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 6.0, 6.0)
        p.setBrush(accent)
        p.drawRoundedRect(QRectF(0, 3, 2.4, self.height() - 6), 1.2, 1.2)

        cy = 15.5
        _draw_circle_checkbox(p, 13.5, cy, 5.4, self._doc.completed, pal)

        icon_rect = QRectF(25.5, cy - 5.2, 8.8, 10.4)
        _draw_mini_doc_icon(p, icon_rect, accent)

        title_font = QFont(self.font())
        title_font.setPointSize(9)
        title_font.setWeight(QFont.Weight.DemiBold)
        title_font.setStrikeOut(self._doc.completed)
        p.setFont(title_font)
        p.setPen(QColor(pal.completed_text if self._doc.completed else pal.text_primary))

        text_x = icon_rect.right() + 6.0
        show_star = self._doc.pinned and not self._doc.completed
        right_pad = 22.0 if show_star else 6.0
        avail_w = max(20.0, self.width() - text_x - right_pad)
        elided_title = QFontMetrics(title_font).elidedText(
            self._doc.display_title, Qt.TextElideMode.ElideRight, int(avail_w)
        )
        p.drawText(
            QRectF(text_x, 5.0, avail_w, 20.0),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_title,
        )

        if show_star:
            s_icon = star_icon(pal.now_line, filled=True, size=13)
            s_icon.paint(p, int(self.width() - 18), 8, 13, 13)

        if self._subtitle:
            sub_font = QFont(self.font())
            sub_font.setPointSize(8)
            p.setFont(sub_font)
            p.setPen(accent if self._doc.ref_dates else QColor(pal.text_muted))
            sub_w = max(20.0, self.width() - text_x - 6.0)
            elided_sub = QFontMetrics(sub_font).elidedText(
                self._subtitle, Qt.TextElideMode.ElideRight, int(sub_w)
            )
            p.drawText(
                QRectF(text_x, 24.0, sub_w, 16.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                elided_sub,
            )

        if self._drop_pos is not None:
            y = 1.0 if self._drop_pos == "above" else float(self.height()) - 2.5
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.now_line))
            p.drawRoundedRect(QRectF(2.0, y, float(self.width()) - 4.0, 2.0), 1.0, 1.0)


class _CountdownRow(QWidget):
    """Compact Left Rail countdown pill for an upcoming Event with `show_countdown=True`."""

    activated = Signal(object)  # (Item,)
    context_menu_requested = Signal(object, object)  # (Item, QPoint)

    def __init__(
        self,
        item: Item,
        countdown_text: str,
        palette: ThemePalette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._item = item
        self._countdown_text = countdown_text
        self._palette = palette
        self._hovered = False
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(28)

        date_lbl = ""
        if item.local_start is not None:
            date_lbl = item.local_start.strftime("%a, %b %d • %H:%M")
        elif item.start_date is not None:
            date_lbl = item.start_date.strftime("%a, %b %d (All day)")
        self.setToolTip(f"{item.title}\n{date_lbl}\nCountdown: {countdown_text}\nClick to jump to event")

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
            self.activated.emit(self._item)
            return
        super().mousePressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(self._item, event.globalPos())
        event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette
        accent = QColor(category_color(self._item.category, pal) or pal.now_line)

        bg = QColor(accent)
        bg.setAlpha(34 if self._hovered else 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 6.0, 6.0)

        # Colored dot
        p.setBrush(accent)
        p.drawEllipse(QPointF(10.0, self.height() / 2.0), 3.0, 3.0)

        # Right-aligned bold tabular countdown pill text
        badge_font = QFont(self.font())
        badge_font.setPointSize(8)
        badge_font.setWeight(QFont.Weight.Bold)
        badge_w = QFontMetrics(badge_font).horizontalAdvance(self._countdown_text) + 4.0
        p.setFont(badge_font)
        p.setPen(accent)
        p.drawText(
            QRectF(self.width() - badge_w - 7.0, 0.0, badge_w, float(self.height())),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            self._countdown_text,
        )

        # Left-aligned event title
        title_font = QFont(self.font())
        title_font.setPointSize(9)
        title_font.setWeight(QFont.Weight.Medium)
        p.setFont(title_font)
        p.setPen(QColor(pal.text_primary))
        text_x = 20.0
        avail_w = max(16.0, self.width() - text_x - badge_w - 14.0)
        elided = QFontMetrics(title_font).elidedText(
            self._item.title, Qt.TextElideMode.ElideRight, int(avail_w)
        )
        p.drawText(
            QRectF(text_x, 0.0, avail_w, float(self.height())),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided,
        )


class TaskSidebar(QFrame):
    """Left navigation rail: Calendro brand + '+' CTA, Mini Month Calendar, Inbox, and footer controls."""

    new_item_clicked = Signal()
    new_unscheduled_clicked = Signal()
    new_document_clicked = Signal()
    quick_add_submitted = Signal(str)
    task_activated = Signal(object)
    task_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    task_toggled = Signal(int, bool)
    document_activated = Signal(object)  # (Document,)
    document_context_menu_requested = Signal(object, object)  # (Document, QPoint)
    document_toggled = Signal(int, bool)  # (doc_id, completed)
    date_selected = Signal(object)  # (date,)
    date_focus_requested = Signal(object)  # (date,)
    mini_month_browsed = Signal(int, int)  # (year, month)
    theme_toggle_clicked = Signal()
    manual_clicked = Signal()
    overdue_move_requested = Signal()
    item_dropped_on_inbox = Signal(int)  # (item_id,)
    doc_ref_dropped_on_inbox = Signal(int, object)  # (doc_id, from_date)
    tasks_reordered = Signal(list)  # (ordered_item_ids,)
    documents_reordered = Signal(list)  # (ordered_doc_ids,)
    countdown_activated = Signal(object)  # (Item,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("leftRail")
        self.setMinimumWidth(236)
        self.setMaximumWidth(320)
        self.setAcceptDrops(True)
        self._palette: ThemePalette = LIGHT_THEME
        self._tasks: list[Item] = []
        self._documents: list[Document] = []
        self._completed_documents: list[Document] = []
        self._completed_expanded: bool = False
        self._completed_toggle_btn: QPushButton | None = None
        self._countdown_items: list[Item] = []
        self._countdown_now: datetime = datetime.now()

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

        # Quiet optional Event Countdowns strip (hidden when 0 countdown events exist)
        self._countdown_section = QWidget(self)
        cd_vbox = QVBoxLayout(self._countdown_section)
        cd_vbox.setContentsMargins(0, 0, 0, 0)
        cd_vbox.setSpacing(4)

        self._countdown_header = QLabel("COUNTDOWNS", self._countdown_section)
        self._countdown_header.setObjectName("sectionLabel")
        self._countdown_header.setContentsMargins(2, 0, 0, 2)
        cd_vbox.addWidget(self._countdown_header)

        self._countdown_rows_layout = QVBoxLayout()
        self._countdown_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._countdown_rows_layout.setSpacing(3)
        cd_vbox.addLayout(self._countdown_rows_layout)

        cd_div = QFrame(self._countdown_section)
        cd_div.setObjectName("railDivider")
        cd_div.setFixedHeight(1)
        cd_vbox.addSpacing(4)
        cd_vbox.addWidget(cd_div)

        self._countdown_section.hide()
        root.addWidget(self._countdown_section)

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

        self._new_doc_btn = QPushButton()
        self._new_doc_btn.setObjectName("ghostIconButton")
        self._new_doc_btn.setFixedSize(22, 22)
        self._new_doc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_doc_btn.setToolTip("New Inbox Document (Ctrl+Shift+D)")
        self._new_doc_btn.clicked.connect(self.new_document_clicked.emit)
        inbox_row.addWidget(self._new_doc_btn)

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
        self._new_doc_btn.setIcon(document_icon(palette.now_line, 14))
        self._new_inbox_btn.setIcon(plus_icon(palette.text_muted, 13))
        self._theme_btn.setIcon(theme_icon(palette.text_secondary, is_dark, 16))
        self._theme_btn.setToolTip(
            "Switch to Light mode (Ctrl+D)" if is_dark else "Switch to Dark mode (Ctrl+D)"
        )
        self._settings_btn.setIcon(settings_icon(palette.text_secondary, 16))
        self._manual_btn.setIcon(help_icon(palette.text_secondary, 16))
        self.set_countdown_events(self._countdown_items, self._countdown_now)
        self.set_inbox_items(self._tasks, self._documents, self._completed_documents)

    def set_countdown_events(self, events: list[Item], now: datetime) -> None:
        self._countdown_items = list(events)
        self._countdown_now = now

        while self._countdown_rows_layout.count() > 0:
            child = self._countdown_rows_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        visible_rows = 0
        for ev in self._countdown_items[:4]:
            cd_txt = format_event_countdown(ev, now)
            if not cd_txt:
                continue
            row = _CountdownRow(ev, cd_txt, self._palette, self._countdown_section)
            row.activated.connect(self.countdown_activated.emit)
            row.context_menu_requested.connect(self.task_context_menu_requested.emit)
            self._countdown_rows_layout.addWidget(row)
            row.show()
            visible_rows += 1

        self._countdown_section.setVisible(visible_rows > 0)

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
        if event.mimeData().hasFormat(MIME_ITEM_ID) or event.mimeData().hasFormat(MIME_DOC_REF):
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
        if event.mimeData().hasFormat(MIME_DOC_REF):
            raw = bytes(event.mimeData().data(MIME_DOC_REF)).decode("utf-8", errors="ignore")
            parts = raw.split(":", 1)
            if len(parts) == 2:
                try:
                    doc_id = int(parts[0])
                    from_d = date.fromisoformat(parts[1])
                except ValueError:
                    return
                event.acceptProposedAction()
                self.doc_ref_dropped_on_inbox.emit(doc_id, from_d)
                return
        super().dropEvent(event)

    def set_tasks(self, tasks: list[Item]) -> None:
        self.set_inbox_items(tasks, self._documents, self._completed_documents)

    def toggle_completed_documents_expanded(self) -> None:
        self._completed_expanded = not self._completed_expanded
        self.set_inbox_items(self._tasks, self._documents, self._completed_documents)

    def _handle_task_row_dropped(self, dragged_id: int, target_id: int, insert_after: bool) -> None:
        ids = [t.id for t in self._tasks if t.id is not None]
        if dragged_id not in ids:
            # Dragged from the calendar onto an Inbox task row -> unschedule it!
            self.item_dropped_on_inbox.emit(dragged_id)
            return
        if target_id not in ids or dragged_id == target_id:
            return
        ids.remove(dragged_id)
        idx = ids.index(target_id)
        if insert_after:
            idx += 1
        ids.insert(idx, dragged_id)
        self.tasks_reordered.emit(ids)

    def _handle_doc_row_dropped(self, dragged_id: int, target_id: int, insert_after: bool) -> None:
        ids = [d.id for d in self._documents if d.id is not None]
        if dragged_id not in ids or target_id not in ids or dragged_id == target_id:
            return
        ids.remove(dragged_id)
        idx = ids.index(target_id)
        if insert_after:
            idx += 1
        ids.insert(idx, dragged_id)
        pinned_ids = [did for did in ids if any(d.id == did and d.pinned for d in self._documents)]
        unpinned_ids = [did for did in ids if did not in pinned_ids]
        self.documents_reordered.emit(pinned_ids + unpinned_ids)

    def set_inbox_items(
        self,
        tasks: list[Item],
        documents: list[Document],
        completed_documents: list[Document] | None = None,
    ) -> None:
        self._tasks = list(tasks)
        self._documents = list(documents)
        if completed_documents is not None:
            self._completed_documents = list(completed_documents)

        total = len(self._documents) + len(self._tasks)
        self._inbox_label.setText(f"INBOX  •  {total}")

        while self._list_layout.count() > 0:
            child = self._list_layout.takeAt(0)
            widget = child.widget()
            if widget is not None and widget is not self._empty_label:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        if total == 0:
            self._empty_label.show()
            self._list_layout.addWidget(self._empty_label)
        else:
            self._empty_label.hide()
            for doc in self._documents:
                row = _InboxDocumentRow(doc, self._palette, self._list_container)
                row.toggled.connect(self.document_toggled.emit)
                row.activated.connect(self.document_activated.emit)
                row.context_menu_requested.connect(self.document_context_menu_requested.emit)
                row.row_dropped.connect(self._handle_doc_row_dropped)
                self._list_layout.addWidget(row)

            if self._documents and self._tasks:
                sep = QFrame(self._list_container)
                sep.setObjectName("railDivider")
                sep.setFixedHeight(1)
                self._list_layout.addSpacing(4)
                self._list_layout.addWidget(sep)
                self._list_layout.addSpacing(4)

            for task in self._tasks:
                row = _InboxTaskRow(task, self._palette, self._list_container)
                row.toggled.connect(self.task_toggled.emit)
                row.activated.connect(self.task_activated.emit)
                row.context_menu_requested.connect(self.task_context_menu_requested.emit)
                row.row_dropped.connect(self._handle_task_row_dropped)
                self._list_layout.addWidget(row)

        if self._completed_documents:
            self._list_layout.addSpacing(8)
            sep_done = QFrame(self._list_container)
            sep_done.setObjectName("railDivider")
            sep_done.setFixedHeight(1)
            self._list_layout.addWidget(sep_done)
            self._list_layout.addSpacing(4)

            arrow = "▾" if self._completed_expanded else "▸"
            toggle_btn = QPushButton(
                f"{arrow}  Completed Docs ({len(self._completed_documents)})",
                self._list_container,
            )
            toggle_btn.setObjectName("ghostButton")
            toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle_btn.setStyleSheet(
                f"QPushButton {{ text-align: left; font-size: 11px; font-weight: 600; "
                f"color: {self._palette.text_muted}; padding: 4px 4px; }}"
                f"QPushButton:hover {{ color: {self._palette.text_primary}; }}"
            )
            toggle_btn.setToolTip("Show or hide completed documents")
            toggle_btn.clicked.connect(self.toggle_completed_documents_expanded)
            self._completed_toggle_btn = toggle_btn
            self._list_layout.addWidget(toggle_btn)

            if self._completed_expanded:
                for cdoc in self._completed_documents:
                    row = _InboxDocumentRow(cdoc, self._palette, self._list_container)
                    row.toggled.connect(self.document_toggled.emit)
                    row.activated.connect(self.document_activated.emit)
                    row.context_menu_requested.connect(self.document_context_menu_requested.emit)
                    self._list_layout.addWidget(row)
        else:
            self._completed_toggle_btn = None

        self._list_layout.addStretch(1)
