"""Borderless editorial weekly calendar view (Layout B): clean hairline rows, ribbons, and circular checks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, Qt, Signal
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
from PySide6.QtWidgets import QApplication, QFrame, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from core.calendar_logic import (
    AllDaySpan,
    TimedSegment,
    current_time_position,
    layout_week_all_day_items,
    split_timed_item_for_week,
    week_dates,
)
from core.models import Item
from ui.styles import LIGHT_THEME, ThemePalette
from ui.task_sidebar import MIME_ITEM_ID

HEADER_HEIGHT = 60
ALL_DAY_ROW_HEIGHT = 23
ALL_DAY_PADDING = 7
ALL_DAY_MAX_VISIBLE_HEIGHT = 104
CHECKBOX_SIZE = 12.0
NOTES_ICON_SIZE = 10.0

COL_PAD_X = 11.0
COL_TOP_PAD = 8.0
COL_BOTTOM_PAD = 20.0
ROW_BASE_HEIGHT = 50.0
ROW_NOTES_HEIGHT = 66.0
ROW_GAP = 6.0
NOW_BAND_HEIGHT = 22.0
ADD_BTN_HEIGHT = 28.0


@dataclass(slots=True)
class _PaintedCard:
    item: Item
    rect: QRectF
    checkbox_rect: QRectF | None


def _format_minutes(minutes: int, use_24h: bool) -> str:
    if minutes >= 24 * 60:
        return "24:00" if use_24h else "12:00 AM"
    hour, minute = divmod(minutes, 60)
    if use_24h:
        return f"{hour:02d}:{minute:02d}"
    display_h = hour % 12 or 12
    suffix = "AM" if hour < 12 else "PM"
    return f"{display_h}:{minute:02d} {suffix}"


def _format_time_short(value: datetime, use_24h: bool) -> str:
    return _format_minutes(value.hour * 60 + value.minute, use_24h)


def _format_segment_time(seg: TimedSegment, use_24h: bool) -> str:
    start_str = _format_minutes(seg.start_minute, use_24h)
    end_str = _format_minutes(seg.end_minute, use_24h)
    prefix = "↑ " if seg.continues_before else ""
    suffix = " ↓" if seg.continues_after else ""
    return f"{prefix}{start_str} – {end_str}{suffix}"


def _build_item_tooltip(item: Item, use_24h: bool) -> str:
    kind_label = "Event" if item.is_event else ("Task (Completed)" if item.completed else "Task")
    lines = [item.title, kind_label]
    if item.local_start and item.local_end:
        if item.local_start.date() == item.local_end.date():
            lines.append(
                f"{item.local_start.strftime('%a, %b %d')} • "
                f"{_format_time_short(item.local_start, use_24h)} – "
                f"{_format_time_short(item.local_end, use_24h)}"
            )
        else:
            lines.append(
                f"{item.local_start.strftime('%b %d')} {_format_time_short(item.local_start, use_24h)} – "
                f"{item.local_end.strftime('%b %d')} {_format_time_short(item.local_end, use_24h)}"
            )
    elif item.start_date and item.end_date:
        inclusive_end = item.end_date - timedelta(days=1)
        if inclusive_end == item.start_date:
            lines.append(f"All day • {item.start_date.strftime('%a, %b %d, %Y')}")
        else:
            lines.append(
                f"All day • {item.start_date.strftime('%b %d')} – {inclusive_end.strftime('%b %d, %Y')}"
            )
    if item.notes:
        preview = item.notes if len(item.notes) <= 160 else item.notes[:157] + "..."
        lines.append(preview)
    return "\n".join(lines)


def _draw_task_checkbox(
    painter: QPainter,
    rect: QRectF,
    checked: bool,
    palette: ThemePalette,
) -> None:
    """Draw a crisp circular checkbox consistent across Calendar and Inbox."""
    painter.save()
    center = rect.center()
    radius = min(rect.width(), rect.height()) / 2.0
    if checked:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.task_stripe))
        painter.drawEllipse(center, radius, radius)
        tick_color = "#0F1012" if palette.name == "dark" else "#FFFFFF"
        check_pen = QPen(QColor(tick_color), 1.55)
        check_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        check_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(check_pen)
        painter.drawLine(
            QPointF(center.x() - radius * 0.42, center.y() + radius * 0.04),
            QPointF(center.x() - radius * 0.10, center.y() + radius * 0.36),
        )
        painter.drawLine(
            QPointF(center.x() - radius * 0.10, center.y() + radius * 0.36),
            QPointF(center.x() + radius * 0.46, center.y() - radius * 0.34),
        )
    else:
        painter.setPen(QPen(QColor(palette.task_stripe), 1.35))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, radius, radius)
    painter.restore()


def _draw_notes_icon(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.save()
    c = QColor(color)
    c.setAlpha(155)
    pen = QPen(c, 1.2)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    y1 = rect.top() + rect.height() * 0.22
    y2 = rect.top() + rect.height() * 0.52
    y3 = rect.top() + rect.height() * 0.82
    painter.drawLine(QPointF(rect.left(), y1), QPointF(rect.right(), y1))
    painter.drawLine(QPointF(rect.left(), y2), QPointF(rect.right(), y2))
    painter.drawLine(QPointF(rect.left(), y3), QPointF(rect.left() + rect.width() * 0.65, y3))
    painter.restore()


class DayHeaderWidget(QWidget):
    """Paints left-aligned editorial day column headers with coral Today underline."""

    day_clicked = Signal(object)  # (date,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dates: list[date] = []
        self._today: date = date.today()
        self._palette: ThemePalette = LIGHT_THEME
        self._task_counts: dict[int, tuple[int, int]] = {}
        self._right_pad: int = 0
        self._hovered_col: int = -1
        self.setMouseTracking(True)
        self.setFixedHeight(HEADER_HEIGHT)

    def _col_at(self, x: float) -> int:
        grid_width = max(1, self.width() - self._right_pad)
        if x < 0 or x >= grid_width or not self._dates:
            return -1
        return max(0, min(6, int(x / (grid_width / 7.0))))

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            col = self._col_at(ev.pos().x())
            if 0 <= col < len(self._dates):
                QToolTip.showText(
                    ev.globalPos(),
                    f"Click to focus {self._dates[col].strftime('%A, %b %d')}",
                    self,
                )
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)

    def leaveEvent(self, event) -> None:
        if self._hovered_col != -1:
            self._hovered_col = -1
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        col = self._col_at(event.position().x())
        if col != self._hovered_col:
            self._hovered_col = col
            self.update()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if col != -1 else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            col = self._col_at(event.position().x())
            if 0 <= col < len(self._dates):
                self.day_clicked.emit(self._dates[col])
                return
        super().mousePressEvent(event)

    def set_state(
        self,
        dates: list[date],
        today: date,
        palette: ThemePalette,
        task_counts: dict[int, tuple[int, int]] | None = None,
    ) -> None:
        self._dates = dates
        self._today = today
        self._palette = palette
        self._task_counts = task_counts or {}
        self.update()

    def set_right_padding(self, pixels: int) -> None:
        if pixels != self._right_pad:
            self._right_pad = pixels
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        grid_width = max(1, self.width() - self._right_pad)
        col_width = grid_width / 7.0

        hair_pen = QPen(QColor(p.grid_hour_line), 1)
        painter.setPen(hair_pen)
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

        if not self._dates:
            return

        weekday_font = QFont(self.font())
        weekday_font.setPointSize(8)
        weekday_font.setWeight(QFont.Weight.DemiBold)

        day_num_font = QFont(self.font())
        day_num_font.setPointSize(14)

        count_font = QFont(self.font())
        count_font.setPointSize(8)
        count_font.setWeight(QFont.Weight.Medium)

        for idx, day in enumerate(self._dates):
            x = idx * col_width
            is_today = day == self._today

            if idx == self._hovered_col:
                hover_c = QColor(p.hover_tint)
                hover_c.setAlpha(140)
                painter.fillRect(QRectF(x, 0, col_width, self.height() - 1), hover_c)

            if idx > 0:
                painter.setPen(hair_pen)
                painter.drawLine(int(x), 0, int(x), self.height())

            painter.setFont(weekday_font)
            painter.setPen(QColor(p.now_line if is_today else p.text_muted))
            painter.drawText(
                QRectF(x + COL_PAD_X, 9.0, col_width - COL_PAD_X * 2, 14.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                day.strftime("%a").upper(),
            )

            num_font = QFont(day_num_font)
            num_font.setWeight(QFont.Weight.Bold if is_today else QFont.Weight.Medium)
            painter.setFont(num_font)
            painter.setPen(QColor(p.now_line if is_today else p.text_primary))
            painter.drawText(
                QRectF(x + COL_PAD_X, 25.0, col_width - COL_PAD_X * 2, 26.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                str(day.day),
            )

            if is_today:
                painter.setPen(QPen(QColor(p.now_line), 2.0))
                painter.drawLine(
                    QPointF(x + COL_PAD_X, self.height() - 1.5),
                    QPointF(x + col_width - COL_PAD_X, self.height() - 1.5),
                )

            done, total = self._task_counts.get(idx, (0, 0))
            if total > 0 and col_width >= 72.0:
                all_done = done == total
                painter.setFont(count_font)
                painter.setPen(QColor(p.task_stripe if all_done else p.text_muted))
                painter.drawText(
                    QRectF(x, 9.0, col_width - COL_PAD_X, 14.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    f"{done}/{total}",
                )


class AllDayCanvasWidget(QWidget):
    """Paints sleek translucent continuous ribbons for all-day events and tasks."""

    item_activated = Signal(object)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    task_toggled = Signal(int, bool)
    day_double_clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._week_start: date = date.today()
        self._today: date = date.today()
        self._spans: list[AllDaySpan] = []
        self._cards: list[_PaintedCard] = []
        self._hovered_id: int | None = None
        self._palette: ThemePalette = LIGHT_THEME
        self._use_24h: bool = True
        self._right_pad: int = 0
        self.setMouseTracking(True)
        self.setMinimumHeight(ALL_DAY_ROW_HEIGHT + ALL_DAY_PADDING * 2)

    def set_state(
        self,
        week_start: date,
        today: date,
        spans: list[AllDaySpan],
        palette: ThemePalette,
        use_24h: bool,
    ) -> None:
        self._week_start = week_start
        self._today = today
        self._spans = spans
        self._palette = palette
        self._use_24h = use_24h

        max_rows = max((span.row + 1 for span in spans), default=1)
        needed_height = max_rows * ALL_DAY_ROW_HEIGHT + ALL_DAY_PADDING * 2
        self.setFixedHeight(max(needed_height, ALL_DAY_ROW_HEIGHT + ALL_DAY_PADDING * 2))
        self.update()

    def set_right_padding(self, pixels: int) -> None:
        if pixels != self._right_pad:
            self._right_pad = pixels
            self.update()

    def _card_at(self, pos: QPointF) -> _PaintedCard | None:
        for card in reversed(self._cards):
            if card.rect.contains(pos):
                return card
        return None

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            card = self._card_at(QPointF(ev.pos()))
            if card is not None:
                QToolTip.showText(ev.globalPos(), _build_item_tooltip(card.item, self._use_24h), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        card = self._card_at(QPointF(event.pos()))
        if card is not None:
            self.item_context_menu_requested.emit(card.item, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_id is not None:
            self._hovered_id = None
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        card = self._card_at(event.position())
        new_id = card.item.id if card is not None else None
        if new_id != self._hovered_id:
            self._hovered_id = new_id
            self.update()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if card is not None else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            card = self._card_at(pos)
            if card is not None:
                if (
                    card.checkbox_rect is not None
                    and card.checkbox_rect.adjusted(-3, -3, 3, 3).contains(pos)
                    and card.item.id is not None
                ):
                    self.task_toggled.emit(card.item.id, not card.item.completed)
                else:
                    self.item_activated.emit(card.item)
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._card_at(pos) is None:
                grid_width = max(1, self.width() - self._right_pad)
                col = max(0, min(6, int(pos.x() / (grid_width / 7.0))))
                self.day_double_clicked.emit(self._week_start + timedelta(days=col))
                return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        grid_width = max(1, self.width() - self._right_pad)
        col_width = grid_width / 7.0

        divider_pen = QPen(QColor(p.grid_hour_line), 1)
        for col in range(1, 7):
            x = int(col * col_width)
            painter.setPen(divider_pen)
            painter.drawLine(x, 0, x, self.height())

        self._cards = []
        text_font = QFont(self.font())
        text_font.setPointSize(8)
        text_font.setWeight(QFont.Weight.Medium)

        for span in self._spans:
            item = span.item
            left = span.start_col * col_width + (0.0 if span.continues_before else 8.0)
            right = span.end_col * col_width - (0.0 if span.continues_after else 8.0)
            top = ALL_DAY_PADDING + span.row * ALL_DAY_ROW_HEIGHT + 1.0
            height = ALL_DAY_ROW_HEIGHT - 4.0
            rect = QRectF(left, top, max(18.0, right - left), height)

            is_hovered = item.id is not None and item.id == self._hovered_id
            if item.is_event:
                stripe = QColor(p.event_stripe)
                fg = QColor(p.text_primary)
            elif item.completed:
                stripe = QColor(p.text_muted)
                fg = QColor(p.completed_text)
            else:
                stripe = QColor(p.task_stripe)
                fg = QColor(p.text_primary)

            ribbon_bg = QColor(stripe)
            ribbon_bg.setAlpha(44 if is_hovered else (22 if item.completed else 32))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ribbon_bg)
            painter.drawRoundedRect(rect, 4.0, 4.0)

            if not span.continues_before:
                painter.setBrush(stripe)
                painter.drawRoundedRect(QRectF(rect.left(), rect.top(), 2.5, rect.height()), 1.0, 1.0)

            checkbox_rect: QRectF | None = None
            text_left = rect.left() + 8.0
            text_right = rect.right() - 6.0

            if item.is_task:
                cb_y = rect.top() + (rect.height() - CHECKBOX_SIZE) / 2.0
                checkbox_rect = QRectF(rect.left() + 6.0, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                _draw_task_checkbox(painter, checkbox_rect, item.completed, p)
                text_left = checkbox_rect.right() + 5.0

            if item.notes and rect.width() >= 64.0:
                icon_rect = QRectF(
                    text_right - NOTES_ICON_SIZE,
                    rect.top() + (rect.height() - NOTES_ICON_SIZE) / 2.0,
                    NOTES_ICON_SIZE,
                    NOTES_ICON_SIZE,
                )
                _draw_notes_icon(painter, icon_rect, fg)
                text_right = icon_rect.left() - 5.0

            label = item.title
            if span.continues_before:
                label = f"← {label}"
            if span.continues_after:
                label = f"{label} →"

            draw_font = QFont(text_font)
            draw_font.setStrikeOut(item.is_task and item.completed)
            painter.setFont(draw_font)
            painter.setPen(fg)
            text_rect = QRectF(text_left, rect.top(), max(4.0, text_right - text_left), rect.height())
            elided = QFontMetrics(draw_font).elidedText(
                label, Qt.TextElideMode.ElideRight, int(text_rect.width())
            )
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

            self._cards.append(_PaintedCard(item=item, rect=rect, checkbox_rect=checkbox_rect))


class DailyAgendaCanvasWidget(QWidget):
    """Paints 7 borderless editorial daily columns with whisper hairlines, dots, circular checks, and DnD."""

    item_activated = Signal(object)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    item_dropped_on_date = Signal(int, object)  # (item_id, date)
    task_toggled = Signal(int, bool)
    slot_double_clicked = Signal(object, int)  # (date, default_hour)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._week_start: date = date.today()
        self._now: datetime = datetime.now()
        self._segments_by_day: dict[int, list[TimedSegment]] = {d: [] for d in range(7)}
        self._cards: list[_PaintedCard] = []
        self._palette: ThemePalette = LIGHT_THEME
        self._use_24h: bool = True
        self._hovered_col: int = -1
        self._hovered_add_col: int = -1
        self._hovered_card_idx: int = -1
        self._drop_col: int = -1
        self._drag_start_pos: QPointF | None = None
        self._pressed_item: Item | None = None
        self._add_btn_rects: dict[int, QRectF] = {}
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

    def set_state(
        self,
        week_start: date,
        now: datetime,
        segments_by_day: dict[int, list[TimedSegment]],
        palette: ThemePalette,
        use_24h: bool,
    ) -> None:
        self._week_start = week_start
        self._now = now
        self._segments_by_day = segments_by_day
        self._palette = palette
        self._use_24h = use_24h
        self._hovered_card_idx = -1
        self._recompute_min_height()
        self.update()

    def update_clock(self, now: datetime) -> None:
        self._now = now
        self._recompute_min_height()
        self.update()

    def _row_height(self, item: Item) -> float:
        return ROW_NOTES_HEIGHT if item.notes else ROW_BASE_HEIGHT

    def _recompute_min_height(self) -> None:
        now_pos = current_time_position(self._now, self._week_start)
        today_col = now_pos[0] if now_pos is not None else -1

        tallest = 0.0
        for day_idx in range(7):
            segs = self._segments_by_day.get(day_idx, ())
            h = COL_TOP_PAD + ADD_BTN_HEIGHT + COL_BOTTOM_PAD
            for seg in segs:
                h += self._row_height(seg.item) + ROW_GAP
            if day_idx == today_col:
                h += NOW_BAND_HEIGHT + ROW_GAP
            tallest = max(tallest, h)

        self.setMinimumHeight(int(max(240.0, tallest)))

    def _default_hour_for_day(self, clicked_day: date) -> int:
        if clicked_day == self._now.date():
            return min(23, (self._now.hour + 1) % 24)
        return 9

    def _card_index_at(self, pos: QPointF) -> int:
        for idx in range(len(self._cards) - 1, -1, -1):
            if self._cards[idx].rect.contains(pos):
                return idx
        return -1

    def _card_at(self, pos: QPointF) -> _PaintedCard | None:
        idx = self._card_index_at(pos)
        return self._cards[idx] if idx >= 0 else None

    def _add_button_at(self, pos: QPointF) -> int | None:
        for col, rect in self._add_btn_rects.items():
            if rect.contains(pos):
                return col
        return None

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            card = self._card_at(QPointF(ev.pos()))
            if card is not None:
                QToolTip.showText(ev.globalPos(), _build_item_tooltip(card.item, self._use_24h), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        card = self._card_at(QPointF(event.pos()))
        if card is not None:
            self.item_context_menu_requested.emit(card.item, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_col != -1 or self._hovered_add_col != -1 or self._hovered_card_idx != -1:
            self._hovered_col = -1
            self._hovered_add_col = -1
            self._hovered_card_idx = -1
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()

        if (
            self._drag_start_pos is not None
            and self._pressed_item is not None
            and self._pressed_item.id is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            if (pos - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                item = self._pressed_item
                self._pressed_item = None
                self._drag_start_pos = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(MIME_ITEM_ID, str(item.id).encode("utf-8"))
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.MoveAction)
                return

        col_width = max(1.0, self.width() / 7.0)
        col = max(0, min(6, int(pos.x() / col_width)))
        card_idx = self._card_index_at(pos)
        add_col = self._add_button_at(pos) if card_idx == -1 else None
        new_add_col = add_col if add_col is not None else -1

        if (
            col != self._hovered_col
            or new_add_col != self._hovered_add_col
            or card_idx != self._hovered_card_idx
        ):
            self._hovered_col = col
            self._hovered_add_col = new_add_col
            self._hovered_card_idx = card_idx
            self.update()

        is_interactive = card_idx != -1 or new_add_col != -1
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if is_interactive else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            card = self._card_at(pos)
            if card is not None:
                if (
                    card.checkbox_rect is not None
                    and card.checkbox_rect.adjusted(-4, -4, 4, 4).contains(pos)
                    and card.item.id is not None
                ):
                    self.task_toggled.emit(card.item.id, not card.item.completed)
                    self._pressed_item = None
                    self._drag_start_pos = None
                    return
                self._pressed_item = card.item
                self._drag_start_pos = pos
                return

            add_col = self._add_button_at(pos)
            if add_col is not None:
                clicked_day = self._week_start + timedelta(days=add_col)
                self.slot_double_clicked.emit(clicked_day, self._default_hour_for_day(clicked_day))
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pressed_item is not None:
                item = self._pressed_item
                self._pressed_item = None
                self._drag_start_pos = None
                self.item_activated.emit(item)
                return
            self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            col_width = max(1.0, self.width() / 7.0)
            col = max(0, min(6, int(event.position().x() / col_width)))
            if col != self._drop_col:
                self._drop_col = col
                self.update()
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._drop_col != -1:
            self._drop_col = -1
            self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_col = -1
        self.update()
        if event.mimeData().hasFormat(MIME_ITEM_ID):
            raw = bytes(event.mimeData().data(MIME_ITEM_ID)).decode("utf-8", errors="ignore")
            try:
                item_id = int(raw)
            except ValueError:
                return
            col_width = max(1.0, self.width() / 7.0)
            col = max(0, min(6, int(event.position().x() / col_width)))
            target_date = self._week_start + timedelta(days=col)
            event.acceptProposedAction()
            self.item_dropped_on_date.emit(item_id, target_date)
            return
        super().dropEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if self._card_at(pos) is None and self._add_button_at(pos) is None:
                col_width = max(1.0, self.width() / 7.0)
                col = max(0, min(6, int(pos.x() / col_width)))
                clicked_day = self._week_start + timedelta(days=col)
                self.slot_double_clicked.emit(clicked_day, self._default_hour_for_day(clicked_day))
                return
        super().mouseDoubleClickEvent(event)

    def _draw_now_indicator(
        self,
        painter: QPainter,
        col_left: float,
        col_width: float,
        y: float,
        now_minute: int,
    ) -> None:
        p = self._palette
        now_color = QColor(p.now_line)
        mid_y = y + NOW_BAND_HEIGHT / 2.0

        time_font = QFont(self.font())
        time_font.setPointSize(8)
        time_font.setWeight(QFont.Weight.Bold)
        label = _format_minutes(now_minute, self._use_24h)
        label_w = QFontMetrics(time_font).horizontalAdvance(label)

        text_x = col_left + COL_PAD_X
        painter.setFont(time_font)
        painter.setPen(now_color)
        painter.drawText(
            QRectF(text_x, y, label_w + 4.0, NOW_BAND_HEIGHT),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label,
        )

        line_start = text_x + label_w + 7.0
        line_end = col_left + col_width - COL_PAD_X
        if line_end > line_start:
            painter.setPen(QPen(now_color, 1.35))
            painter.drawLine(QPointF(line_start, mid_y), QPointF(line_end, mid_y))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        col_width = max(1.0, self.width() / 7.0)
        now_pos = current_time_position(self._now, self._week_start)

        if 0 <= self._drop_col < 7:
            drop_tint = QColor(p.now_line)
            drop_tint.setAlpha(24)
            painter.fillRect(
                QRectF(self._drop_col * col_width, 0, col_width, self.height()),
                drop_tint,
            )

        hair_pen = QPen(QColor(p.grid_hour_line), 1)
        for col in range(1, 7):
            x = int(col * col_width)
            painter.setPen(hair_pen)
            painter.drawLine(x, 0, x, self.height())

        time_font = QFont(self.font())
        time_font.setPointSize(8)
        time_font.setWeight(QFont.Weight.Medium)

        title_font = QFont(self.font())
        title_font.setPointSize(9)
        title_font.setWeight(QFont.Weight.Medium)

        notes_font = QFont(self.font())
        notes_font.setPointSize(8)

        self._cards = []
        self._add_btn_rects = {}

        for day_idx in range(7):
            col_left = day_idx * col_width
            row_left = col_left + COL_PAD_X
            row_width = max(24.0, col_width - COL_PAD_X * 2)
            y = COL_TOP_PAD

            segments = self._segments_by_day.get(day_idx, ())
            is_today_col = now_pos is not None and now_pos[0] == day_idx
            now_minute = now_pos[1] if is_today_col else -1
            now_drawn = False

            for seg in segments:
                if is_today_col and not now_drawn and seg.start_minute > now_minute:
                    self._draw_now_indicator(painter, col_left, col_width, y, now_minute)
                    y += NOW_BAND_HEIGHT + ROW_GAP
                    now_drawn = True

                item = seg.item
                rh = self._row_height(item)
                hit_rect = QRectF(col_left + 5.0, y, max(24.0, col_width - 10.0), rh)
                card_idx = len(self._cards)

                # Subtle hover highlight only — zero heavy card borders
                if card_idx == self._hovered_card_idx:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(p.hover_tint))
                    painter.drawRoundedRect(hit_rect, 6.0, 6.0)

                checkbox_rect: QRectF | None = None
                time_left = row_left

                if item.is_task:
                    checkbox_rect = QRectF(row_left, y + 7.0, CHECKBOX_SIZE, CHECKBOX_SIZE)
                    _draw_task_checkbox(painter, checkbox_rect, item.completed, p)
                    time_left = checkbox_rect.right() + 6.0
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(p.event_stripe))
                    painter.drawEllipse(QPointF(row_left + 3.5, y + 13.0), 3.0, 3.0)
                    time_left = row_left + 12.0

                # Row 1: Tabular time range
                time_text = _format_segment_time(seg, self._use_24h)
                painter.setFont(time_font)
                painter.setPen(QColor(p.completed_text if item.completed else p.text_secondary))
                t_rect = QRectF(time_left, y + 5.0, max(10.0, row_left + row_width - time_left), 16.0)
                elided_time = QFontMetrics(time_font).elidedText(
                    time_text, Qt.TextElideMode.ElideRight, int(t_rect.width())
                )
                painter.drawText(t_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_time)

                # Row 2: Crisp title
                draw_title_font = QFont(title_font)
                draw_title_font.setStrikeOut(item.is_task and item.completed)
                painter.setFont(draw_title_font)
                painter.setPen(QColor(p.completed_text if item.completed else p.text_primary))
                title_rect = QRectF(row_left, y + 23.0, row_width, 20.0)
                elided_title = QFontMetrics(draw_title_font).elidedText(
                    item.title, Qt.TextElideMode.ElideRight, int(row_width)
                )
                painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided_title)

                # Row 3: Inline 1-line notes preview when present
                if item.notes:
                    painter.setFont(notes_font)
                    painter.setPen(QColor(p.text_muted))
                    single_notes = item.notes.replace("\n", " ")
                    elided_notes = QFontMetrics(notes_font).elidedText(
                        single_notes, Qt.TextElideMode.ElideRight, int(row_width)
                    )
                    painter.drawText(
                        QRectF(row_left, y + 43.0, row_width, 16.0),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_notes,
                    )

                # Quiet hairline separator beneath the row
                painter.setPen(hair_pen)
                painter.drawLine(QPointF(row_left, y + rh + 2.0), QPointF(row_left + row_width, y + rh + 2.0))

                self._cards.append(_PaintedCard(item=item, rect=hit_rect, checkbox_rect=checkbox_rect))
                y += rh + ROW_GAP

            if is_today_col and not now_drawn:
                self._draw_now_indicator(painter, col_left, col_width, y, now_minute)
                y += NOW_BAND_HEIGHT + ROW_GAP

            # Subtle ghost "+ Add" on column hover
            add_rect = QRectF(row_left, y + 2.0, row_width, ADD_BTN_HEIGHT)
            self._add_btn_rects[day_idx] = add_rect
            if day_idx == self._hovered_col:
                hovered_btn = day_idx == self._hovered_add_col
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(p.hover_tint if hovered_btn else p.surface_alt_bg))
                painter.drawRoundedRect(add_rect, 6.0, 6.0)
                painter.setFont(time_font)
                painter.setPen(QColor(p.text_primary if hovered_btn else p.text_muted))
                painter.drawText(add_rect, Qt.AlignmentFlag.AlignCenter, "+ Add")


class WeekView(QFrame):
    """Composite weekly calendar widget: clickable day headers, all-day ribbons, and hairline columns."""

    day_focus_requested = Signal(object)  # (date,)
    item_activated = Signal(object)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    item_dropped_on_date = Signal(int, object)  # (item_id, date)
    task_toggled = Signal(int, bool)
    timed_slot_requested = Signal(object, int)  # (date, hour)
    all_day_slot_requested = Signal(object)  # (date,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("weekContainer")

        self._header = DayHeaderWidget(self)

        self._all_day_canvas = AllDayCanvasWidget(self)
        self._all_day_scroll = QScrollArea(self)
        self._all_day_scroll.setWidget(self._all_day_canvas)
        self._all_day_scroll.setWidgetResizable(True)
        self._all_day_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._all_day_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._all_day_scroll.setMaximumHeight(ALL_DAY_MAX_VISIBLE_HEIGHT)

        self._all_day_divider = QFrame(self)
        self._all_day_divider.setFrameShape(QFrame.Shape.HLine)
        self._all_day_divider.setFixedHeight(1)

        self._agenda_canvas = DailyAgendaCanvasWidget(self)
        self._agenda_scroll = QScrollArea(self)
        self._agenda_scroll.setWidget(self._agenda_canvas)
        self._agenda_scroll.setWidgetResizable(True)
        self._agenda_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._agenda_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header)
        layout.addWidget(self._all_day_scroll)
        layout.addWidget(self._all_day_divider)
        layout.addWidget(self._agenda_scroll, 1)

        self._header.day_clicked.connect(self.day_focus_requested.emit)

        self._all_day_canvas.item_activated.connect(self.item_activated.emit)
        self._all_day_canvas.item_context_menu_requested.connect(self.item_context_menu_requested.emit)
        self._all_day_canvas.task_toggled.connect(self.task_toggled.emit)
        self._all_day_canvas.day_double_clicked.connect(self.all_day_slot_requested.emit)

        self._agenda_canvas.item_activated.connect(self.item_activated.emit)
        self._agenda_canvas.item_context_menu_requested.connect(self.item_context_menu_requested.emit)
        self._agenda_canvas.item_dropped_on_date.connect(self.item_dropped_on_date.emit)
        self._agenda_canvas.task_toggled.connect(self.task_toggled.emit)
        self._agenda_canvas.slot_double_clicked.connect(self.timed_slot_requested.emit)

    def _sync_scrollbar_padding(self) -> None:
        sb = self._agenda_scroll.verticalScrollBar()
        pad = sb.width() if sb.isVisible() else 0
        self._header.set_right_padding(pad)
        all_day_sb = self._all_day_scroll.verticalScrollBar()
        all_day_pad = 0 if all_day_sb.isVisible() else pad
        self._all_day_canvas.set_right_padding(all_day_pad)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_scrollbar_padding()

    def set_week_data(
        self,
        week_start: date,
        now: datetime,
        timed_items: list[Item],
        all_day_items: list[Item],
        palette: ThemePalette,
        use_24h: bool,
    ) -> None:
        dates = week_dates(week_start)
        spans = layout_week_all_day_items(all_day_items, week_start)

        by_day: dict[int, list[TimedSegment]] = {d: [] for d in range(7)}
        for item in timed_items:
            for seg in split_timed_item_for_week(item, week_start):
                by_day[seg.day_index].append(seg)
        for day_idx in range(7):
            by_day[day_idx].sort(
                key=lambda s: (
                    s.start_minute,
                    s.end_minute,
                    s.item.id if s.item.id is not None else 0,
                    s.item.title.lower(),
                )
            )

        task_counts: dict[int, tuple[int, int]] = {}
        for day_idx in range(7):
            seen_ids: set[int] = set()
            done = 0
            total = 0
            for seg in by_day[day_idx]:
                if seg.item.is_task:
                    key = seg.item.id if seg.item.id is not None else id(seg.item)
                    if key not in seen_ids:
                        seen_ids.add(key)
                        total += 1
                        if seg.item.completed:
                            done += 1
            for span in spans:
                if span.item.is_task and span.start_col <= day_idx < span.end_col:
                    key = span.item.id if span.item.id is not None else id(span.item)
                    if key not in seen_ids:
                        seen_ids.add(key)
                        total += 1
                        if span.item.completed:
                            done += 1
            task_counts[day_idx] = (done, total)

        self._header.set_state(dates, now.date(), palette, task_counts=task_counts)

        has_all_day = len(spans) > 0
        self._all_day_scroll.setVisible(has_all_day)
        self._all_day_divider.setVisible(has_all_day)
        if has_all_day:
            self._all_day_canvas.set_state(week_start, now.date(), spans, palette, use_24h)
            target_h = min(ALL_DAY_MAX_VISIBLE_HEIGHT, self._all_day_canvas.height() + 2)
            self._all_day_scroll.setFixedHeight(target_h)
            self._all_day_divider.setStyleSheet(f"background-color: {palette.grid_hour_line}; border: none;")

        self._agenda_canvas.set_state(week_start, now, by_day, palette, use_24h)
        self._sync_scrollbar_padding()

    def update_clock(self, now: datetime) -> None:
        self._agenda_canvas.update_clock(now)
