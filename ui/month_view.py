"""Editorial monthly calendar grid (Layout B) with continuous multi-day ribbons and dot/circle rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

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
from PySide6.QtWidgets import QApplication, QFrame, QMenu, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from core.calendar_logic import AllDaySpan, layout_week_all_day_items, month_grid_dates
from core.models import Document, Item, ScheduleKind
from ui.styles import LIGHT_THEME, ThemePalette, category_color
from ui.task_sidebar import MIME_DOC_ID, MIME_DOC_REF, MIME_ITEM_ID
from ui.week_view import (
    _build_document_tooltip,
    _build_item_tooltip,
    _draw_document_icon,
    _draw_task_checkbox,
    _format_minutes,
)

WEEKDAY_HEADER_HEIGHT = 30
CELL_HEADER_HEIGHT = 27.0
ITEM_ROW_HEIGHT = 18.0
ITEM_ROW_GAP = 3.0
CHECKBOX_SIZE = 10.5


@dataclass(slots=True)
class _MonthHit:
    item: Item
    rect: QRectF
    checkbox_rect: QRectF | None


@dataclass(slots=True)
class _MonthDocHit:
    doc: Document
    ref_date: date
    rect: QRectF
    checkbox_rect: QRectF


@dataclass(slots=True)
class _TimedEntry:
    item: Item
    start_minute: int
    is_continuation: bool = False


class MonthWeekdayHeader(QWidget):
    """Paints quiet uppercase weekday headers above the month grid."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._first_weekday: int = 0
        self._palette: ThemePalette = LIGHT_THEME
        self.setFixedHeight(WEEKDAY_HEADER_HEIGHT)

    def set_state(self, first_weekday: int, palette: ThemePalette) -> None:
        self._first_weekday = first_weekday
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        painter.setPen(QPen(QColor(p.grid_hour_line), 1))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

        col_width = max(1.0, self.width() / 7.0)
        base_monday = date(2026, 6, 1)

        font = QFont(self.font())
        font.setPointSize(8)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)

        for col in range(7):
            weekday_num = (self._first_weekday + col) % 7
            day_name = (base_monday + timedelta(days=weekday_num)).strftime("%a").upper()
            x = col * col_width
            if col > 0:
                painter.setPen(QPen(QColor(p.grid_hour_line), 1))
                painter.drawLine(int(x), 0, int(x), self.height())
            painter.setPen(QColor(p.text_muted))
            painter.drawText(
                QRectF(x + 10.0, 0, col_width - 14.0, self.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                day_name,
            )


class MonthGridCanvas(QWidget):
    """Paints a 5- or 6-row month grid with continuous multi-day ribbons, borderless timed lines, and DnD."""

    day_focus_requested = Signal(object)  # (date,)
    item_activated = Signal(object)  # (Item,)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    item_dropped_on_date = Signal(int, object)  # (item_id, date)
    task_toggled = Signal(int, bool)
    task_occurrence_toggled = Signal(int, bool, object)  # (item_id, completed, occurrence_date)
    add_event_on_day_requested = Signal(object)  # (date,)
    add_task_on_day_requested = Signal(object)  # (date,)
    document_activated = Signal(int, object)  # (doc_id, ref_date)
    document_context_menu_requested = Signal(object, object, object)  # (Document, ref_date, QPoint)
    document_toggled = Signal(int, bool)  # (doc_id, completed)
    document_dropped_on_date = Signal(int, object)  # (doc_id, target_date)
    document_ref_moved = Signal(int, object, object)  # (doc_id, from_date, to_date)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._year: int = date.today().year
        self._month: int = date.today().month
        self._dates: list[date] = []
        self._today: date = date.today()
        self._focused_date: date = date.today()
        self._all_day_spans_by_row: dict[int, list[AllDaySpan]] = {}
        self._timed_by_date: dict[date, list[_TimedEntry]] = {}
        self._docs_by_date: dict[date, list[Document]] = {}
        self._task_counts: dict[date, tuple[int, int]] = {}
        self._hits: list[_MonthHit] = []
        self._doc_hits: list[_MonthDocHit] = []
        self._hovered_date: date | None = None
        self._drop_date: date | None = None
        self._drag_start_pos: QPointF | None = None
        self._pressed_item: Item | None = None
        self._pressed_doc_hit: _MonthDocHit | None = None
        self._pressed_date: date | None = None
        self._palette: ThemePalette = LIGHT_THEME
        self._use_24h: bool = True
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_state(
        self,
        *,
        year: int,
        month: int,
        dates: list[date],
        today: date,
        focused_date: date,
        all_day_spans_by_row: dict[int, list[AllDaySpan]],
        timed_by_date: dict[date, list[_TimedEntry]],
        task_counts: dict[date, tuple[int, int]],
        palette: ThemePalette,
        use_24h: bool,
        docs_by_date: dict[date, list[Document]] | None = None,
    ) -> None:
        self._year = year
        self._month = month
        self._dates = dates
        self._today = today
        self._focused_date = focused_date
        self._all_day_spans_by_row = all_day_spans_by_row
        self._timed_by_date = timed_by_date
        self._docs_by_date = docs_by_date or {}
        self._task_counts = task_counts
        self._palette = palette
        self._use_24h = use_24h
        self.update()

    def _row_count(self) -> int:
        return max(1, len(self._dates) // 7)

    def _date_at(self, pos: QPointF) -> date | None:
        if not self._dates:
            return None
        rows = self._row_count()
        col_w = max(1.0, self.width() / 7.0)
        row_h = max(1.0, self.height() / rows)
        col = max(0, min(6, int(pos.x() / col_w)))
        row = max(0, min(rows - 1, int(pos.y() / row_h)))
        idx = row * 7 + col
        return self._dates[idx] if 0 <= idx < len(self._dates) else None

    def _hit_at(self, pos: QPointF) -> _MonthHit | None:
        for hit in reversed(self._hits):
            if hit.rect.contains(pos):
                return hit
        return None

    def _doc_hit_at(self, pos: QPointF) -> _MonthDocHit | None:
        for hit in reversed(self._doc_hits):
            if hit.rect.contains(pos):
                return hit
        return None

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            pos = QPointF(ev.pos())
            doc_hit = self._doc_hit_at(pos)
            if doc_hit is not None:
                QToolTip.showText(ev.globalPos(), _build_document_tooltip(doc_hit.doc, doc_hit.ref_date), self)
                return True
            hit = self._hit_at(pos)
            if hit is not None:
                QToolTip.showText(ev.globalPos(), _build_item_tooltip(hit.item, self._use_24h), self)
            else:
                cell_date = self._date_at(pos)
                if cell_date is not None:
                    QToolTip.showText(
                        ev.globalPos(),
                        f"{cell_date.strftime('%A, %b %d, %Y')} — Click to focus Day view",
                        self,
                    )
                else:
                    QToolTip.hideText()
            return True
        return super().event(ev)

    def leaveEvent(self, event) -> None:
        if self._hovered_date is not None:
            self._hovered_date = None
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if (
            self._drag_start_pos is not None
            and self._pressed_doc_hit is not None
            and self._pressed_doc_hit.doc.id is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            if (pos - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                dhit = self._pressed_doc_hit
                self._pressed_doc_hit = None
                self._pressed_date = None
                self._drag_start_pos = None
                drag = QDrag(self)
                mime = QMimeData()
                payload = f"{dhit.doc.id}:{dhit.ref_date.isoformat()}".encode("utf-8")
                mime.setData(MIME_DOC_REF, payload)
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.MoveAction)
                return

        if (
            self._drag_start_pos is not None
            and self._pressed_item is not None
            and self._pressed_item.id is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
        ):
            if (pos - self._drag_start_pos).manhattanLength() >= QApplication.startDragDistance():
                item = self._pressed_item
                self._pressed_item = None
                self._pressed_date = None
                self._drag_start_pos = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(MIME_ITEM_ID, str(item.id).encode("utf-8"))
                drag.setMimeData(mime)
                drag.exec(Qt.DropAction.MoveAction)
                return

        hovered = self._date_at(pos)
        if hovered != self._hovered_date:
            self._hovered_date = hovered
            self.update()
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if hovered is not None else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            doc_hit = self._doc_hit_at(pos)
            if doc_hit is not None:
                if (
                    doc_hit.checkbox_rect.adjusted(-3, -3, 3, 3).contains(pos)
                    and doc_hit.doc.id is not None
                ):
                    self.document_toggled.emit(doc_hit.doc.id, not doc_hit.doc.completed)
                    self._pressed_item = None
                    self._pressed_doc_hit = None
                    self._pressed_date = None
                    self._drag_start_pos = None
                    return
                self._pressed_item = None
                self._pressed_date = None
                self._pressed_doc_hit = doc_hit
                self._drag_start_pos = pos
                return

            hit = self._hit_at(pos)
            if hit is not None:
                if (
                    hit.checkbox_rect is not None
                    and hit.checkbox_rect.adjusted(-3, -3, 3, 3).contains(pos)
                    and hit.item.id is not None
                ):
                    if hit.item.occurrence_date is not None:
                        self.task_occurrence_toggled.emit(
                            hit.item.id, not hit.item.completed, hit.item.occurrence_date
                        )
                    else:
                        self.task_toggled.emit(hit.item.id, not hit.item.completed)
                    self._pressed_item = None
                    self._pressed_doc_hit = None
                    self._pressed_date = None
                    self._drag_start_pos = None
                    return
                self._pressed_item = hit.item
                self._pressed_doc_hit = None
                self._pressed_date = None
                self._drag_start_pos = pos
                return

            clicked_date = self._date_at(pos)
            if clicked_date is not None:
                self._pressed_item = None
                self._pressed_doc_hit = None
                self._pressed_date = clicked_date
                self._drag_start_pos = pos
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._pressed_doc_hit is not None:
                dhit = self._pressed_doc_hit
                self._pressed_doc_hit = None
                self._drag_start_pos = None
                if dhit.doc.id is not None:
                    self.document_activated.emit(dhit.doc.id, dhit.ref_date)
                return
            if self._pressed_item is not None:
                item = self._pressed_item
                self._pressed_item = None
                self._drag_start_pos = None
                self.item_activated.emit(item)
                return
            if self._pressed_date is not None:
                d = self._pressed_date
                self._pressed_date = None
                self._drag_start_pos = None
                self.day_focus_requested.emit(d)
                return
            self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def _accepts_mime(self, mime: QMimeData) -> bool:
        return (
            mime.hasFormat(MIME_ITEM_ID)
            or mime.hasFormat(MIME_DOC_ID)
            or mime.hasFormat(MIME_DOC_REF)
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._accepts_mime(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._accepts_mime(event.mimeData()):
            d = self._date_at(event.position())
            if d != self._drop_date:
                self._drop_date = d
                self.update()
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        if self._drop_date is not None:
            self._drop_date = None
            self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_date = None
        self.update()
        mime = event.mimeData()
        target_date = self._date_at(event.position())
        if target_date is None:
            return
        if mime.hasFormat(MIME_ITEM_ID):
            raw = bytes(mime.data(MIME_ITEM_ID)).decode("utf-8", errors="ignore")
            try:
                item_id = int(raw)
            except ValueError:
                return
            event.acceptProposedAction()
            self.item_dropped_on_date.emit(item_id, target_date)
            return
        if mime.hasFormat(MIME_DOC_ID):
            raw = bytes(mime.data(MIME_DOC_ID)).decode("utf-8", errors="ignore")
            try:
                doc_id = int(raw)
            except ValueError:
                return
            event.acceptProposedAction()
            self.document_dropped_on_date.emit(doc_id, target_date)
            return
        if mime.hasFormat(MIME_DOC_REF):
            raw = bytes(mime.data(MIME_DOC_REF)).decode("utf-8", errors="ignore")
            parts = raw.split(":", 1)
            if len(parts) == 2:
                try:
                    doc_id = int(parts[0])
                    from_date = date.fromisoformat(parts[1])
                except ValueError:
                    return
                event.acceptProposedAction()
                self.document_ref_moved.emit(doc_id, from_date, target_date)
                return
        super().dropEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        pos = QPointF(event.pos())
        doc_hit = self._doc_hit_at(pos)
        if doc_hit is not None:
            self.document_context_menu_requested.emit(doc_hit.doc, doc_hit.ref_date, event.globalPos())
            event.accept()
            return
        hit = self._hit_at(pos)
        if hit is not None:
            self.item_context_menu_requested.emit(hit.item, event.globalPos())
            event.accept()
            return

        cell_date = self._date_at(pos)
        if cell_date is not None:
            menu = QMenu(self)
            focus_act = menu.addAction(f"Focus {cell_date.strftime('%a, %b %d')}")
            focus_act.triggered.connect(lambda: self.day_focus_requested.emit(cell_date))
            menu.addSeparator()
            ev_act = menu.addAction("New Event on this day…")
            ev_act.triggered.connect(lambda: self.add_event_on_day_requested.emit(cell_date))
            task_act = menu.addAction("New Task on this day…")
            task_act.triggered.connect(lambda: self.add_task_on_day_requested.emit(cell_date))
            menu.exec(event.globalPos())
            event.accept()
            return

        super().contextMenuEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        if not self._dates:
            return

        rows = self._row_count()
        col_w = max(1.0, self.width() / 7.0)
        row_h = max(1.0, self.height() / rows)

        day_font = QFont(self.font())
        day_font.setPointSize(9)
        day_font.setWeight(QFont.Weight.DemiBold)

        count_font = QFont(self.font())
        count_font.setPointSize(7)
        count_font.setWeight(QFont.Weight.Medium)

        item_font = QFont(self.font())
        item_font.setPointSize(8)
        item_font.setWeight(QFont.Weight.Medium)

        more_font = QFont(self.font())
        more_font.setPointSize(8)
        more_font.setWeight(QFont.Weight.DemiBold)

        hair_pen = QPen(QColor(p.grid_hour_line), 1)
        self._hits = []
        self._doc_hits = []

        # 1. Paint cell backgrounds, borders, day numbers, and task counters
        for idx, cell_date in enumerate(self._dates):
            row, col = divmod(idx, 7)
            x = col * col_w
            y = row * row_h
            cell_rect = QRectF(x, y, col_w, row_h)

            in_month = cell_date.month == self._month and cell_date.year == self._year
            is_today = cell_date == self._today
            is_focused = cell_date == self._focused_date
            is_hovered = cell_date == self._hovered_date

            bg_color = QColor(p.surface_bg if in_month else p.sidebar_bg)
            painter.fillRect(cell_rect, bg_color)

            if is_hovered:
                tint = QColor(p.hover_tint)
                tint.setAlpha(135)
                painter.fillRect(cell_rect, tint)

            if cell_date == self._drop_date:
                drop_tint = QColor(p.now_line)
                drop_tint.setAlpha(32)
                painter.fillRect(cell_rect, drop_tint)

            painter.setPen(hair_pen)
            if col > 0:
                painter.drawLine(int(x), int(y), int(x), int(y + row_h))
            if row > 0:
                painter.drawLine(int(x), int(y), int(x + col_w), int(y))

            day_label = (
                cell_date.strftime("%b 1")
                if cell_date.day == 1 and not in_month
                else str(cell_date.day)
            )
            painter.setFont(day_font)
            badge_w = max(21.0, QFontMetrics(day_font).horizontalAdvance(day_label) + 9.0)
            badge_rect = QRectF(x + 7.0, y + 4.0, badge_w, 20.0)

            if is_today:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(p.today_badge_bg))
                painter.drawRoundedRect(badge_rect, 10.0, 10.0)
                painter.setPen(QColor(p.today_badge_text))
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, day_label)
            else:
                if is_focused:
                    painter.setPen(QPen(QColor(p.event_stripe), 1.3))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(badge_rect, 10.0, 10.0)
                painter.setPen(QColor(p.text_primary if in_month else p.text_muted))
                painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, day_label)

            done, total = self._task_counts.get(cell_date, (0, 0))
            if total > 0 and col_w >= 72.0:
                all_done = done == total
                painter.setFont(count_font)
                painter.setPen(QColor(p.task_stripe if all_done else p.text_muted))
                painter.drawText(
                    QRectF(x, y + 6.0, col_w - 8.0, 15.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    f"{done}/{total}",
                )

        # 2. Paint continuous multi-day all-day ribbons & borderless timed rows per week row
        avail_h = row_h - CELL_HEADER_HEIGHT - 5.0
        max_slots = max(0, int((avail_h + ITEM_ROW_GAP) // (ITEM_ROW_HEIGHT + ITEM_ROW_GAP)))
        if max_slots == 0:
            return

        for week_row in range(rows):
            row_top = week_row * row_h + CELL_HEADER_HEIGHT + 2.0
            spans = self._all_day_spans_by_row.get(week_row, ())

            # Track which vertical lanes are occupied per column by visible all-day ribbons
            col_occupied_lanes: list[set[int]] = [set() for _ in range(7)]
            col_hidden_all_day: list[int] = [0] * 7

            for span in spans:
                # Reserve last slot for "+N more" if there's overflow in any covered column
                if span.row >= max_slots:
                    for c in range(span.start_col, span.end_col):
                        col_hidden_all_day[c] += 1
                    continue

                for c in range(span.start_col, span.end_col):
                    col_occupied_lanes[c].add(span.row)

                item = span.item
                left = span.start_col * col_w + (0.0 if span.continues_before else 6.0)
                right = span.end_col * col_w - (0.0 if span.continues_after else 6.0)
                top = row_top + span.row * (ITEM_ROW_HEIGHT + ITEM_ROW_GAP)
                rect = QRectF(left, top, max(16.0, right - left), ITEM_ROW_HEIGHT)

                cat_hex = category_color(item.category, p)
                if item.is_event:
                    stripe = QColor(cat_hex or p.event_stripe)
                    fg = QColor(p.text_primary)
                elif item.completed:
                    stripe = QColor(p.text_muted)
                    fg = QColor(p.completed_text)
                else:
                    stripe = QColor(cat_hex or p.task_stripe)
                    fg = QColor(p.text_primary)

                bg = QColor(stripe)
                bg.setAlpha(20 if item.completed else 32)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(rect, 4.0, 4.0)

                if not span.continues_before:
                    painter.setBrush(stripe)
                    painter.drawRoundedRect(QRectF(rect.left(), rect.top(), 2.5, rect.height()), 1.0, 1.0)

                text_left = rect.left() + 7.0
                checkbox_rect: QRectF | None = None
                if item.is_task and rect.width() >= 30.0:
                    cb_y = rect.top() + (rect.height() - CHECKBOX_SIZE) / 2.0
                    checkbox_rect = QRectF(rect.left() + 5.0, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                    _draw_task_checkbox(painter, checkbox_rect, item.completed, p, accent_color=cat_hex)
                    text_left = checkbox_rect.right() + 4.0

                draw_font = QFont(item_font)
                draw_font.setStrikeOut(item.is_task and item.completed)
                painter.setFont(draw_font)
                painter.setPen(fg)
                label = f"↻ {item.title}" if item.is_recurring else item.title
                if span.continues_before:
                    label = f"← {label}"
                if span.continues_after:
                    label = f"{label} →"
                t_rect = QRectF(text_left, rect.top(), max(4.0, rect.right() - text_left - 5.0), rect.height())
                elided = QFontMetrics(draw_font).elidedText(
                    label, Qt.TextElideMode.ElideRight, int(t_rect.width())
                )
                painter.drawText(t_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)
                self._hits.append(_MonthHit(item=item, rect=rect, checkbox_rect=checkbox_rect))

            # Paint referenced Documents + borderless timed rows in free lanes for each day of this week row
            for col in range(7):
                cell_date = self._dates[week_row * 7 + col]
                day_docs = self._docs_by_date.get(cell_date, ())
                timed = self._timed_by_date.get(cell_date, ())
                day_entries: list[Document | _TimedEntry] = list(day_docs)
                day_entries.extend(timed)

                free_lanes = [lane for lane in range(max_slots) if lane not in col_occupied_lanes[col]]

                hidden = col_hidden_all_day[col]
                if len(day_entries) > len(free_lanes) or (hidden > 0 and len(free_lanes) > 0):
                    usable_lanes = free_lanes[:-1] if free_lanes else []
                    visible_entries = day_entries[: len(usable_lanes)]
                    overflow = hidden + max(0, len(day_entries) - len(visible_entries))
                    more_lane = free_lanes[-1] if free_lanes else None
                else:
                    usable_lanes = free_lanes
                    visible_entries = day_entries
                    overflow = hidden
                    more_lane = None

                cell_left = col * col_w + 7.0
                cell_w = max(16.0, col_w - 14.0)

                for entry, lane in zip(visible_entries, usable_lanes):
                    top = row_top + lane * (ITEM_ROW_HEIGHT + ITEM_ROW_GAP)
                    if isinstance(entry, Document):
                        rect = QRectF(col * col_w + 6.0, top, max(16.0, col_w - 12.0), ITEM_ROW_HEIGHT)
                        accent = QColor(p.text_muted if entry.completed else p.now_line)
                        bg = QColor(accent)
                        bg.setAlpha(18 if entry.completed else 28)
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(bg)
                        painter.drawRoundedRect(rect, 4.0, 4.0)
                        painter.setBrush(accent)
                        painter.drawRoundedRect(QRectF(rect.left(), rect.top(), 2.5, rect.height()), 1.0, 1.0)

                        cb_y = rect.top() + (rect.height() - CHECKBOX_SIZE) / 2.0
                        cb_rect = QRectF(rect.left() + 5.0, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                        _draw_task_checkbox(painter, cb_rect, entry.completed, p)

                        icon_rect = QRectF(cb_rect.right() + 4.0, rect.top() + 3.5, 8.0, 10.0)
                        _draw_document_icon(painter, icon_rect, accent)

                        text_left = icon_rect.right() + 4.0
                        avail_w = max(4.0, rect.right() - text_left - 5.0)
                        df = QFont(item_font)
                        df.setStrikeOut(entry.completed)
                        painter.setFont(df)
                        painter.setPen(QColor(p.completed_text if entry.completed else p.text_primary))
                        elided = QFontMetrics(df).elidedText(
                            entry.display_title, Qt.TextElideMode.ElideRight, int(avail_w)
                        )
                        painter.drawText(
                            QRectF(text_left, rect.top(), avail_w, rect.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            elided,
                        )
                        self._doc_hits.append(
                            _MonthDocHit(doc=entry, ref_date=cell_date, rect=rect, checkbox_rect=cb_rect)
                        )
                        continue

                    item = entry.item
                    rect = QRectF(cell_left, top, cell_w, ITEM_ROW_HEIGHT)

                    checkbox_rect = None
                    text_left = rect.left()
                    cat_hex = category_color(item.category, p)
                    if item.is_task:
                        cb_y = rect.top() + (rect.height() - CHECKBOX_SIZE) / 2.0
                        checkbox_rect = QRectF(rect.left(), cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                        _draw_task_checkbox(painter, checkbox_rect, item.completed, p, accent_color=cat_hex)
                        text_left = checkbox_rect.right() + 5.0
                    else:
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.setBrush(QColor(cat_hex or p.event_stripe))
                        painter.drawEllipse(QPointF(rect.left() + 3.0, rect.center().y()), 2.6, 2.6)
                        text_left = rect.left() + 10.0

                    prefix = "↑ " if entry.is_continuation else f"{_format_minutes(entry.start_minute, self._use_24h)} "
                    time_w = QFontMetrics(item_font).horizontalAdvance(prefix)

                    painter.setFont(item_font)
                    painter.setPen(QColor(p.text_muted if item.completed else p.text_secondary))
                    if text_left + time_w < rect.right() - 18.0:
                        painter.drawText(
                            QRectF(text_left, rect.top(), time_w, rect.height()),
                            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                            prefix,
                        )
                        title_x = text_left + time_w
                    else:
                        title_x = text_left

                    draw_font = QFont(item_font)
                    draw_font.setStrikeOut(item.is_task and item.completed)
                    painter.setFont(draw_font)
                    painter.setPen(QColor(p.completed_text if item.completed else p.text_primary))
                    avail_w = max(4.0, rect.right() - title_x)
                    elided = QFontMetrics(draw_font).elidedText(
                        item.title, Qt.TextElideMode.ElideRight, int(avail_w)
                    )
                    painter.drawText(
                        QRectF(title_x, rect.top(), avail_w, rect.height()),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided,
                    )
                    self._hits.append(_MonthHit(item=item, rect=rect, checkbox_rect=checkbox_rect))

                if overflow > 0 and more_lane is not None:
                    top = row_top + more_lane * (ITEM_ROW_HEIGHT + ITEM_ROW_GAP)
                    painter.setFont(more_font)
                    painter.setPen(QColor(p.text_secondary))
                    painter.drawText(
                        QRectF(cell_left, top, cell_w, ITEM_ROW_HEIGHT),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        f"+{overflow} more",
                    )


class MonthView(QFrame):
    """Composite monthly calendar widget combining weekday strip and editorial month grid."""

    day_focus_requested = Signal(object)  # (date,)
    item_activated = Signal(object)  # (Item,)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    item_dropped_on_date = Signal(int, object)  # (item_id, date)
    task_toggled = Signal(int, bool)
    task_occurrence_toggled = Signal(int, bool, object)  # (item_id, completed, occurrence_date)
    add_event_on_day_requested = Signal(object)  # (date,)
    add_task_on_day_requested = Signal(object)  # (date,)
    document_activated = Signal(int, object)  # (doc_id, ref_date)
    document_context_menu_requested = Signal(object, object, object)  # (Document, ref_date, QPoint)
    document_toggled = Signal(int, bool)  # (doc_id, completed)
    document_dropped_on_date = Signal(int, object)  # (doc_id, target_date)
    document_ref_moved = Signal(int, object, object)  # (doc_id, from_date, to_date)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("weekContainer")

        self._weekday_header = MonthWeekdayHeader(self)
        self._grid = MonthGridCanvas(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._weekday_header)
        layout.addWidget(self._grid, 1)

        self._grid.day_focus_requested.connect(self.day_focus_requested.emit)
        self._grid.item_activated.connect(self.item_activated.emit)
        self._grid.item_context_menu_requested.connect(self.item_context_menu_requested.emit)
        self._grid.item_dropped_on_date.connect(self.item_dropped_on_date.emit)
        self._grid.task_toggled.connect(self.task_toggled.emit)
        self._grid.task_occurrence_toggled.connect(self.task_occurrence_toggled.emit)
        self._grid.add_event_on_day_requested.connect(self.add_event_on_day_requested.emit)
        self._grid.add_task_on_day_requested.connect(self.add_task_on_day_requested.emit)
        self._grid.document_activated.connect(self.document_activated.emit)
        self._grid.document_context_menu_requested.connect(self.document_context_menu_requested.emit)
        self._grid.document_toggled.connect(self.document_toggled.emit)
        self._grid.document_dropped_on_date.connect(self.document_dropped_on_date.emit)
        self._grid.document_ref_moved.connect(self.document_ref_moved.emit)

    def set_month_data(
        self,
        *,
        year: int,
        month: int,
        first_weekday: int,
        today: date,
        focused_date: date,
        timed_items: list[Item],
        all_day_items: list[Item],
        palette: ThemePalette,
        use_24h: bool,
        docs_by_date: dict[date, list[Document]] | None = None,
    ) -> None:
        dates = month_grid_dates(year, month, first_weekday)
        grid_start = dates[0]
        grid_end_exclusive = dates[-1] + timedelta(days=1)
        rows = len(dates) // 7

        # Continuous multi-day all-day spans packed per week row
        all_day_spans_by_row: dict[int, list[AllDaySpan]] = {}
        for r in range(rows):
            week_row_start = dates[r * 7]
            all_day_spans_by_row[r] = layout_week_all_day_items(all_day_items, week_row_start)

        # Timed items bucketed per date
        timed_by_date: dict[date, list[_TimedEntry]] = {d: [] for d in dates}
        for item in timed_items:
            if item.schedule_kind != ScheduleKind.TIMED or item.local_start is None or item.local_end is None:
                continue
            clipped_start = max(item.local_start, datetime.combine(grid_start, time.min))
            clipped_end = min(item.local_end, datetime.combine(grid_end_exclusive, time.min))
            if clipped_end <= clipped_start:
                continue
            cur_date = clipped_start.date()
            last_date = (clipped_end - timedelta(minutes=1)).date()
            while cur_date <= last_date:
                if cur_date in timed_by_date:
                    day_start_dt = datetime.combine(cur_date, time.min)
                    is_cont = item.local_start < day_start_dt
                    start_min = 0 if is_cont else (item.local_start.hour * 60 + item.local_start.minute)
                    timed_by_date[cur_date].append(
                        _TimedEntry(item=item, start_minute=start_min, is_continuation=is_cont)
                    )
                cur_date += timedelta(days=1)

        task_counts: dict[date, tuple[int, int]] = {}
        for idx, d in enumerate(dates):
            row, col = divmod(idx, 7)
            timed_by_date[d].sort(
                key=lambda e: (e.start_minute, 0 if e.item.is_event else 1, e.item.id or 0)
            )
            seen: set[int] = set()
            done = 0
            total = 0
            for e in timed_by_date[d]:
                if e.item.is_task:
                    key = e.item.id if e.item.id is not None else id(e.item)
                    if key not in seen:
                        seen.add(key)
                        total += 1
                        if e.item.completed:
                            done += 1
            for sp in all_day_spans_by_row[row]:
                if sp.item.is_task and sp.start_col <= col < sp.end_col:
                    key = sp.item.id if sp.item.id is not None else id(sp.item)
                    if key not in seen:
                        seen.add(key)
                        total += 1
                        if sp.item.completed:
                            done += 1
            task_counts[d] = (done, total)

        self._weekday_header.set_state(first_weekday, palette)
        self._grid.set_state(
            year=year,
            month=month,
            dates=dates,
            today=today,
            focused_date=focused_date,
            all_day_spans_by_row=all_day_spans_by_row,
            timed_by_date=timed_by_date,
            task_counts=task_counts,
            palette=palette,
            use_24h=use_24h,
            docs_by_date=docs_by_date,
        )
