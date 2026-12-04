"""Borderless editorial 1-day Focus view (Layout B): 2-column time + title/notes rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QFont, QFontMetrics, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from core.calendar_logic import TimedSegment, format_event_countdown, split_timed_item_for_week
from core.models import Document, Item
from ui.styles import LIGHT_THEME, ThemePalette, category_color
from ui.week_view import (
    _build_document_tooltip,
    _build_item_tooltip,
    _draw_document_icon,
    _draw_task_checkbox,
    _format_minutes,
    _format_segment_time,
)

HEADER_HEIGHT = 64
CONTENT_MAX_WIDTH = 740.0
CONTENT_PAD_X = 28.0
CONTENT_TOP_PAD = 20.0
CONTENT_BOTTOM_PAD = 28.0
SECTION_LABEL_HEIGHT = 20.0
TIME_COL_WIDTH = 132.0
ALL_DAY_BASE_H = 38.0
ALL_DAY_NOTES_H = 58.0
TIMED_BASE_H = 54.0
TIMED_NOTES_H = 82.0
NOW_BAND_HEIGHT = 28.0
ADD_BTN_HEIGHT = 34.0
CHECKBOX_SIZE = 14.0


@dataclass(slots=True)
class _DayRowHit:
    item: Item
    rect: QRectF
    checkbox_rect: QRectF | None


@dataclass(slots=True)
class _DayDocHit:
    doc: Document
    rect: QRectF
    checkbox_rect: QRectF


def _relative_day_badge(target: date, today: date) -> str | None:
    diff = (target - today).days
    if diff == 0:
        return "TODAY"
    if diff == -1:
        return "YESTERDAY"
    if diff == 1:
        return "TOMORROW"
    return None


def _format_all_day_span_label(item: Item) -> str:
    if item.start_date is None or item.end_date is None:
        return "All day"
    inclusive_end = item.end_date - timedelta(days=1)
    if inclusive_end == item.start_date:
        return "All day"
    return f"{item.start_date.strftime('%b %d')} – {inclusive_end.strftime('%b %d')}"


class DayHeaderBanner(QWidget):
    """Quiet editorial header banner for Day Focus mode."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._target_date: date = date.today()
        self._today: date = date.today()
        self._palette: ThemePalette = LIGHT_THEME
        self._total_items: int = 0
        self._tasks_done: int = 0
        self._tasks_total: int = 0
        self.setFixedHeight(HEADER_HEIGHT)

    def set_state(
        self,
        target_date: date,
        today: date,
        palette: ThemePalette,
        *,
        total_items: int,
        tasks_done: int,
        tasks_total: int,
    ) -> None:
        self._target_date = target_date
        self._today = today
        self._palette = palette
        self._total_items = total_items
        self._tasks_done = tasks_done
        self._tasks_total = tasks_total
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))
        painter.setPen(QPen(QColor(p.grid_hour_line), 1))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

        content_w = min(CONTENT_MAX_WIDTH, max(280.0, self.width() - CONTENT_PAD_X * 2))
        left_x = max(CONTENT_PAD_X, (self.width() - content_w) / 2.0)
        right_x = left_x + content_w

        title_font = QFont(self.font())
        title_font.setPointSize(14)
        title_font.setWeight(QFont.Weight.DemiBold)
        date_text = self._target_date.strftime("%A, %b %d, %Y").replace(" 0", " ")
        title_w = QFontMetrics(title_font).horizontalAdvance(date_text)

        painter.setFont(title_font)
        painter.setPen(QColor(p.text_primary))
        painter.drawText(
            QRectF(left_x, 0, title_w + 6.0, self.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            date_text,
        )

        badge_text = _relative_day_badge(self._target_date, self._today)
        if badge_text is not None:
            is_today = badge_text == "TODAY"
            bfont = QFont(self.font())
            bfont.setPointSize(8)
            bfont.setWeight(QFont.Weight.Bold)
            painter.setFont(bfont)
            painter.setPen(QColor(p.now_line if is_today else p.text_muted))
            painter.drawText(
                QRectF(left_x + title_w + 14.0, 0, 90.0, self.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                badge_text,
            )

        summary_parts: list[str] = []
        if self._total_items == 0:
            summary_parts.append("No items")
        else:
            summary_parts.append(f"{self._total_items} item{'s' if self._total_items != 1 else ''}")
        if self._tasks_total > 0:
            summary_parts.append(f"{self._tasks_done}/{self._tasks_total} tasks done")

        sfont = QFont(self.font())
        sfont.setPointSize(9)
        sfont.setWeight(QFont.Weight.Medium)
        painter.setFont(sfont)
        all_done = self._tasks_total > 0 and self._tasks_done == self._tasks_total
        painter.setPen(QColor(p.task_stripe if all_done else p.text_muted))
        painter.drawText(
            QRectF(left_x, 0, right_x - left_x, self.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            "  •  ".join(summary_parts),
        )


class DayFocusCanvasWidget(QWidget):
    """Borderless 2-column editorial daily agenda with inline notes and live Now hairline."""

    item_activated = Signal(object)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    task_toggled = Signal(int, bool)
    task_occurrence_toggled = Signal(int, bool, object)  # (item_id, completed, occurrence_date)
    add_requested = Signal(object, int)  # (date, default_hour)
    document_activated = Signal(int, object)  # (doc_id, ref_date)
    document_context_menu_requested = Signal(object, object, object)  # (Document, ref_date, QPoint)
    document_toggled = Signal(int, bool)  # (doc_id, completed)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._target_date: date = date.today()
        self._now: datetime = datetime.now()
        self._all_day_items: list[Item] = []
        self._timed_segments: list[TimedSegment] = []
        self._documents: list[Document] = []
        self._hits: list[_DayRowHit] = []
        self._doc_hits: list[_DayDocHit] = []
        self._hovered_hit_idx: int = -1
        self._hovered_doc_idx: int = -1
        self._add_btn_rect: QRectF | None = None
        self._add_btn_hovered: bool = False
        self._palette: ThemePalette = LIGHT_THEME
        self._use_24h: bool = True
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

    def set_state(
        self,
        target_date: date,
        now: datetime,
        all_day_items: list[Item],
        timed_segments: list[TimedSegment],
        palette: ThemePalette,
        use_24h: bool,
        documents: list[Document] | None = None,
    ) -> None:
        self._target_date = target_date
        self._now = now
        self._all_day_items = all_day_items
        self._timed_segments = timed_segments
        self._documents = list(documents) if documents else []
        self._palette = palette
        self._use_24h = use_24h
        self._hovered_hit_idx = -1
        self._hovered_doc_idx = -1
        self._recompute_min_height()
        self.update()

    def update_clock(self, now: datetime) -> None:
        self._now = now
        self._recompute_min_height()
        self.update()

    def _all_day_h(self, item: Item) -> float:
        return ALL_DAY_NOTES_H if item.notes else ALL_DAY_BASE_H

    def _timed_h(self, item: Item) -> float:
        return TIMED_NOTES_H if item.notes else TIMED_BASE_H

    def _doc_h(self, doc: Document) -> float:
        return ALL_DAY_NOTES_H if doc.preview_snippet else ALL_DAY_BASE_H

    def _recompute_min_height(self) -> None:
        h = CONTENT_TOP_PAD + CONTENT_BOTTOM_PAD + ADD_BTN_HEIGHT + 16.0
        if self._documents:
            h += SECTION_LABEL_HEIGHT + 8.0
            for doc in self._documents:
                h += self._doc_h(doc) + 6.0
            h += 14.0
        if self._all_day_items:
            h += SECTION_LABEL_HEIGHT + 8.0
            for item in self._all_day_items:
                h += self._all_day_h(item) + 6.0
            h += 14.0

        is_today = self._target_date == self._now.date()
        if self._timed_segments:
            h += SECTION_LABEL_HEIGHT + 8.0
            for seg in self._timed_segments:
                h += self._timed_h(seg.item) + 4.0
            if is_today:
                h += NOW_BAND_HEIGHT + 6.0
        else:
            if is_today:
                h += NOW_BAND_HEIGHT + 6.0
            if not self._all_day_items and not self._documents:
                h += 96.0

        self.setMinimumHeight(int(max(260.0, h)))

    def _default_hour(self) -> int:
        if self._target_date == self._now.date():
            return min(23, (self._now.hour + 1) % 24)
        return 9

    def _hit_index_at(self, pos: QPointF) -> int:
        for idx in range(len(self._hits) - 1, -1, -1):
            if self._hits[idx].rect.contains(pos):
                return idx
        return -1

    def _hit_at(self, pos: QPointF) -> _DayRowHit | None:
        idx = self._hit_index_at(pos)
        return self._hits[idx] if idx >= 0 else None

    def _doc_hit_index_at(self, pos: QPointF) -> int:
        for idx in range(len(self._doc_hits) - 1, -1, -1):
            if self._doc_hits[idx].rect.contains(pos):
                return idx
        return -1

    def _doc_hit_at(self, pos: QPointF) -> _DayDocHit | None:
        idx = self._doc_hit_index_at(pos)
        return self._doc_hits[idx] if idx >= 0 else None

    def event(self, ev: QEvent) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            pos = QPointF(ev.pos())
            dhit = self._doc_hit_at(pos)
            if dhit is not None:
                QToolTip.showText(ev.globalPos(), _build_document_tooltip(dhit.doc, self._target_date), self)
                return True
            hit = self._hit_at(pos)
            if hit is not None:
                QToolTip.showText(ev.globalPos(), _build_item_tooltip(hit.item, self._use_24h), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        pos = QPointF(event.pos())
        dhit = self._doc_hit_at(pos)
        if dhit is not None:
            self.document_context_menu_requested.emit(dhit.doc, self._target_date, event.globalPos())
            event.accept()
            return
        hit = self._hit_at(pos)
        if hit is not None:
            self.item_context_menu_requested.emit(hit.item, event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_hit_idx != -1 or self._hovered_doc_idx != -1 or self._add_btn_hovered:
            self._hovered_hit_idx = -1
            self._hovered_doc_idx = -1
            self._add_btn_hovered = False
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        doc_idx = self._doc_hit_index_at(pos)
        hit_idx = -1 if doc_idx != -1 else self._hit_index_at(pos)
        add_hover = (
            doc_idx == -1
            and hit_idx == -1
            and self._add_btn_rect is not None
            and self._add_btn_rect.contains(pos)
        )
        if (
            hit_idx != self._hovered_hit_idx
            or doc_idx != self._hovered_doc_idx
            or add_hover != self._add_btn_hovered
        ):
            self._hovered_hit_idx = hit_idx
            self._hovered_doc_idx = doc_idx
            self._add_btn_hovered = add_hover
            self.update()

        self.setCursor(
            Qt.CursorShape.PointingHandCursor
            if (doc_idx != -1 or hit_idx != -1 or add_hover)
            else Qt.CursorShape.ArrowCursor
        )
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            dhit = self._doc_hit_at(pos)
            if dhit is not None and dhit.doc.id is not None:
                if dhit.checkbox_rect.adjusted(-4, -4, 4, 4).contains(pos):
                    self.document_toggled.emit(dhit.doc.id, not dhit.doc.completed)
                else:
                    self.document_activated.emit(dhit.doc.id, self._target_date)
                return

            hit = self._hit_at(pos)
            if hit is not None:
                if (
                    hit.checkbox_rect is not None
                    and hit.checkbox_rect.adjusted(-4, -4, 4, 4).contains(pos)
                    and hit.item.id is not None
                ):
                    if hit.item.occurrence_date is not None:
                        self.task_occurrence_toggled.emit(
                            hit.item.id, not hit.item.completed, hit.item.occurrence_date
                        )
                    else:
                        self.task_toggled.emit(hit.item.id, not hit.item.completed)
                else:
                    self.item_activated.emit(hit.item)
                return

            if self._add_btn_rect is not None and self._add_btn_rect.contains(pos):
                self.add_requested.emit(self._target_date, self._default_hour())
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            if (
                self._doc_hit_at(pos) is None
                and self._hit_at(pos) is None
                and (self._add_btn_rect is None or not self._add_btn_rect.contains(pos))
            ):
                self.add_requested.emit(self._target_date, self._default_hour())
                return
        super().mouseDoubleClickEvent(event)

    def _draw_now_indicator(
        self,
        painter: QPainter,
        left_x: float,
        content_w: float,
        y: float,
        now_minute: int,
    ) -> None:
        p = self._palette
        now_color = QColor(p.now_line)
        mid_y = y + NOW_BAND_HEIGHT / 2.0

        tfont = QFont(self.font())
        tfont.setPointSize(9)
        tfont.setWeight(QFont.Weight.Bold)
        label = _format_minutes(now_minute, self._use_24h)
        lw = QFontMetrics(tfont).horizontalAdvance(label)

        painter.setFont(tfont)
        painter.setPen(now_color)
        painter.drawText(
            QRectF(left_x + 8.0, y, lw + 6.0, NOW_BAND_HEIGHT),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label,
        )

        line_start = left_x + 8.0 + lw + 10.0
        line_end = left_x + content_w - 8.0
        if line_end > line_start:
            painter.setPen(QPen(now_color, 1.5))
            painter.drawLine(QPointF(line_start, mid_y), QPointF(line_end, mid_y))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        painter.fillRect(self.rect(), QColor(p.surface_bg))

        content_w = min(CONTENT_MAX_WIDTH, max(280.0, self.width() - CONTENT_PAD_X * 2))
        left_x = max(CONTENT_PAD_X, (self.width() - content_w) / 2.0)
        time_col_w = TIME_COL_WIDTH
        y = CONTENT_TOP_PAD

        section_font = QFont(self.font())
        section_font.setPointSize(8)
        section_font.setWeight(QFont.Weight.DemiBold)

        time_font = QFont(self.font())
        time_font.setPointSize(9)
        time_font.setWeight(QFont.Weight.Medium)

        title_font = QFont(self.font())
        title_font.setPointSize(11)
        title_font.setWeight(QFont.Weight.Medium)

        notes_font = QFont(self.font())
        notes_font.setPointSize(9)

        hair_pen = QPen(QColor(p.grid_hour_line), 1)
        self._hits = []
        self._doc_hits = []

        # --- Referenced Documents ---
        if self._documents:
            painter.setFont(section_font)
            painter.setPen(QColor(p.text_muted))
            painter.drawText(
                QRectF(left_x + 8.0, y, content_w, SECTION_LABEL_HEIGHT),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                "DOCUMENTS",
            )
            y += SECTION_LABEL_HEIGHT + 6.0

            for doc in self._documents:
                rh = self._doc_h(doc)
                rect = QRectF(left_x, y, content_w, rh)
                doc_idx = len(self._doc_hits)
                is_hovered = doc_idx == self._hovered_doc_idx

                accent = QColor(p.text_muted if doc.completed else p.now_line)
                bg = QColor(accent)
                bg.setAlpha(42 if is_hovered else (18 if doc.completed else 26))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(rect, 6.0, 6.0)
                painter.setBrush(accent)
                painter.drawRoundedRect(QRectF(rect.left(), rect.top(), 3.0, rect.height()), 1.5, 1.5)

                inner_left = rect.left() + 14.0
                inner_right = rect.right() - 12.0
                cb_y = rect.top() + (11.0 if doc.preview_snippet else (rh - CHECKBOX_SIZE) / 2.0)
                cb_rect = QRectF(inner_left, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                _draw_task_checkbox(painter, cb_rect, doc.completed, p)

                icon_rect = QRectF(cb_rect.right() + 9.0, cb_y + 1.0, 10.5, 12.0)
                _draw_document_icon(painter, icon_rect, accent)
                title_left = icon_rect.right() + 8.0

                top_row_y = rect.top() + (8.0 if doc.preview_snippet else (rh - 22.0) / 2.0)
                badge_lbl = "Completed" if doc.completed else "Open Document →"
                painter.setFont(time_font)
                badge_w = QFontMetrics(time_font).horizontalAdvance(badge_lbl)
                painter.setPen(accent if not doc.completed else QColor(p.text_muted))
                painter.drawText(
                    QRectF(inner_right - badge_w, top_row_y, badge_w, 22.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    badge_lbl,
                )

                df = QFont(title_font)
                df.setStrikeOut(doc.completed)
                painter.setFont(df)
                painter.setPen(QColor(p.completed_text if doc.completed else p.text_primary))
                t_avail = max(20.0, inner_right - badge_w - 14.0 - title_left)
                elided_t = QFontMetrics(df).elidedText(doc.display_title, Qt.TextElideMode.ElideRight, int(t_avail))
                painter.drawText(
                    QRectF(title_left, top_row_y, t_avail, 22.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided_t,
                )

                if doc.preview_snippet:
                    painter.setFont(notes_font)
                    painter.setPen(QColor(p.text_muted if doc.completed else p.text_secondary))
                    n_avail = max(20.0, inner_right - title_left)
                    elided_n = QFontMetrics(notes_font).elidedText(
                        doc.preview_snippet, Qt.TextElideMode.ElideRight, int(n_avail)
                    )
                    painter.drawText(
                        QRectF(title_left, rect.top() + 32.0, n_avail, 20.0),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_n,
                    )

                self._doc_hits.append(_DayDocHit(doc=doc, rect=rect, checkbox_rect=cb_rect))
                y += rh + 6.0

            y += 12.0

        # --- All-day ribbons ---
        if self._all_day_items:
            painter.setFont(section_font)
            painter.setPen(QColor(p.text_muted))
            painter.drawText(
                QRectF(left_x + 8.0, y, content_w, SECTION_LABEL_HEIGHT),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                "ALL DAY",
            )
            y += SECTION_LABEL_HEIGHT + 6.0

            for item in self._all_day_items:
                rh = self._all_day_h(item)
                rect = QRectF(left_x, y, content_w, rh)
                hit_idx = len(self._hits)
                is_hovered = hit_idx == self._hovered_hit_idx

                cat_hex = category_color(item.category, p)
                stripe = QColor(
                    (cat_hex or p.event_stripe)
                    if item.is_event
                    else (p.text_muted if item.completed else (cat_hex or p.task_stripe))
                )
                bg = QColor(stripe)
                bg.setAlpha(44 if is_hovered else (20 if item.completed else 30))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(rect, 6.0, 6.0)
                painter.setBrush(stripe)
                painter.drawRoundedRect(QRectF(rect.left(), rect.top(), 3.0, rect.height()), 1.5, 1.5)

                inner_left = rect.left() + 14.0
                inner_right = rect.right() - 12.0
                checkbox_rect: QRectF | None = None
                title_left = inner_left

                if item.is_task:
                    cb_y = rect.top() + (11.0 if item.notes else (rh - CHECKBOX_SIZE) / 2.0)
                    checkbox_rect = QRectF(inner_left, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)
                    _draw_task_checkbox(painter, checkbox_rect, item.completed, p, accent_color=cat_hex)
                    title_left = checkbox_rect.right() + 9.0

                span_lbl = _format_all_day_span_label(item)
                if item.is_recurring:
                    span_lbl = f"{span_lbl} ↻"
                cd_lbl = format_event_countdown(item, self._now)
                if cd_lbl:
                    span_lbl = f"{cd_lbl}  •  {span_lbl}"
                painter.setFont(time_font)
                span_w = QFontMetrics(time_font).horizontalAdvance(span_lbl)
                painter.setPen(QColor(p.text_muted))
                top_row_y = rect.top() + (8.0 if item.notes else (rh - 22.0) / 2.0)
                painter.drawText(
                    QRectF(inner_right - span_w, top_row_y, span_w, 22.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    span_lbl,
                )

                df = QFont(title_font)
                df.setStrikeOut(item.is_task and item.completed)
                painter.setFont(df)
                painter.setPen(QColor(p.completed_text if item.completed else p.text_primary))
                t_avail = max(20.0, inner_right - span_w - 14.0 - title_left)
                elided_t = QFontMetrics(df).elidedText(item.title, Qt.TextElideMode.ElideRight, int(t_avail))
                painter.drawText(
                    QRectF(title_left, top_row_y, t_avail, 22.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided_t,
                )

                if item.notes:
                    painter.setFont(notes_font)
                    painter.setPen(QColor(p.text_secondary))
                    single = item.notes.replace("\n", " ")
                    n_avail = max(20.0, inner_right - title_left)
                    elided_n = QFontMetrics(notes_font).elidedText(
                        single, Qt.TextElideMode.ElideRight, int(n_avail)
                    )
                    painter.drawText(
                        QRectF(title_left, rect.top() + 32.0, n_avail, 20.0),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        elided_n,
                    )

                self._hits.append(_DayRowHit(item=item, rect=rect, checkbox_rect=checkbox_rect))
                y += rh + 6.0

            y += 12.0

        # --- Borderless 2-column schedule rows ---
        is_today = self._target_date == self._now.date()
        now_minute = self._now.hour * 60 + self._now.minute
        now_drawn = False

        if self._timed_segments:
            painter.setFont(section_font)
            painter.setPen(QColor(p.text_muted))
            painter.drawText(
                QRectF(left_x + 8.0, y, content_w, SECTION_LABEL_HEIGHT),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                "SCHEDULE",
            )
            y += SECTION_LABEL_HEIGHT + 6.0

            painter.setPen(hair_pen)
            painter.drawLine(QPointF(left_x + 8.0, y), QPointF(left_x + content_w - 8.0, y))
            y += 4.0

            for seg in self._timed_segments:
                if is_today and not now_drawn and seg.start_minute > now_minute:
                    self._draw_now_indicator(painter, left_x, content_w, y, now_minute)
                    y += NOW_BAND_HEIGHT + 4.0
                    now_drawn = True

                item = seg.item
                rh = self._timed_h(item)
                rect = QRectF(left_x, y, content_w, rh)
                hit_idx = len(self._hits)

                if hit_idx == self._hovered_hit_idx:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(p.hover_tint))
                    painter.drawRoundedRect(rect, 7.0, 7.0)

                # Left column: tabular time range (+ optional countdown)
                time_text = _format_segment_time(seg, self._use_24h)
                if item.is_recurring:
                    time_text = f"{time_text} ↻"
                cd_lbl = format_event_countdown(item, self._now)
                if cd_lbl:
                    time_text = f"{time_text} · {cd_lbl}"
                painter.setFont(time_font)
                painter.setPen(QColor(p.completed_text if item.completed else p.text_secondary))
                painter.drawText(
                    QRectF(left_x + 10.0, y + 12.0, time_col_w - 14.0, 22.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    time_text,
                )

                # Right column: indicator dot/checkbox + title + inline notes
                body_x = left_x + time_col_w
                body_right = left_x + content_w - 12.0
                checkbox_rect = None
                cat_hex = category_color(item.category, p)

                if item.is_task:
                    checkbox_rect = QRectF(body_x, y + 16.0, CHECKBOX_SIZE, CHECKBOX_SIZE)
                    _draw_task_checkbox(painter, checkbox_rect, item.completed, p, accent_color=cat_hex)
                    text_x = checkbox_rect.right() + 10.0
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(cat_hex or p.event_stripe))
                    painter.drawEllipse(QPointF(body_x + 6.0, y + 23.0), 3.6, 3.6)
                    text_x = body_x + 20.0

                df = QFont(title_font)
                df.setStrikeOut(item.is_task and item.completed)
                painter.setFont(df)
                painter.setPen(QColor(p.completed_text if item.completed else p.text_primary))
                avail_w = max(20.0, body_right - text_x)
                elided_t = QFontMetrics(df).elidedText(item.title, Qt.TextElideMode.ElideRight, int(avail_w))
                painter.drawText(
                    QRectF(text_x, y + 12.0, avail_w, 22.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided_t,
                )

                if item.notes:
                    painter.setFont(notes_font)
                    painter.setPen(QColor(p.text_muted if item.completed else p.text_secondary))
                    notes_rect = QRectF(text_x, y + 36.0, avail_w, rh - 42.0)
                    painter.drawText(
                        notes_rect,
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                        item.notes,
                    )

                painter.setPen(hair_pen)
                painter.drawLine(QPointF(left_x + 8.0, y + rh + 2.0), QPointF(left_x + content_w - 8.0, y + rh + 2.0))

                self._hits.append(_DayRowHit(item=item, rect=rect, checkbox_rect=checkbox_rect))
                y += rh + 4.0

            if is_today and not now_drawn:
                self._draw_now_indicator(painter, left_x, content_w, y, now_minute)
                y += NOW_BAND_HEIGHT + 6.0
        else:
            if is_today:
                self._draw_now_indicator(painter, left_x, content_w, y, now_minute)
                y += NOW_BAND_HEIGHT + 8.0

            if not self._all_day_items and not self._documents:
                painter.setFont(title_font)
                painter.setPen(QColor(p.text_muted))
                painter.drawText(
                    QRectF(left_x, y + 20.0, content_w, 24.0),
                    Qt.AlignmentFlag.AlignCenter,
                    "Nothing scheduled for this day",
                )
                painter.setFont(notes_font)
                painter.drawText(
                    QRectF(left_x, y + 46.0, content_w, 20.0),
                    Qt.AlignmentFlag.AlignCenter,
                    "Click below or press Ctrl+N to add an event or task.",
                )
                y += 84.0

        # Quiet ghost "+ Add to this day" button
        add_rect = QRectF(left_x + 8.0, y + 8.0, content_w - 16.0, ADD_BTN_HEIGHT)
        self._add_btn_rect = add_rect
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.hover_tint if self._add_btn_hovered else p.surface_alt_bg))
        painter.drawRoundedRect(add_rect, 7.0, 7.0)
        painter.setFont(time_font)
        painter.setPen(QColor(p.text_primary if self._add_btn_hovered else p.text_secondary))
        painter.drawText(add_rect, Qt.AlignmentFlag.AlignCenter, "+ Add to this day")


class DayFocusView(QFrame):
    """Original editorial 1-day Focus view combining header banner and scrollable agenda rows."""

    item_activated = Signal(object)
    item_context_menu_requested = Signal(object, object)  # (Item, QPoint)
    task_toggled = Signal(int, bool)
    task_occurrence_toggled = Signal(int, bool, object)  # (item_id, completed, occurrence_date)
    timed_slot_requested = Signal(object, int)  # (date, hour)
    document_activated = Signal(int, object)  # (doc_id, ref_date)
    document_context_menu_requested = Signal(object, object, object)  # (Document, ref_date, QPoint)
    document_toggled = Signal(int, bool)  # (doc_id, completed)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("weekContainer")

        self._header = DayHeaderBanner(self)
        self._canvas = DayFocusCanvasWidget(self)

        scroll = QScrollArea(self)
        scroll.setWidget(self._canvas)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header)
        layout.addWidget(scroll, 1)

        self._canvas.item_activated.connect(self.item_activated.emit)
        self._canvas.item_context_menu_requested.connect(self.item_context_menu_requested.emit)
        self._canvas.task_toggled.connect(self.task_toggled.emit)
        self._canvas.task_occurrence_toggled.connect(self.task_occurrence_toggled.emit)
        self._canvas.add_requested.connect(self.timed_slot_requested.emit)
        self._canvas.document_activated.connect(self.document_activated.emit)
        self._canvas.document_context_menu_requested.connect(self.document_context_menu_requested.emit)
        self._canvas.document_toggled.connect(self.document_toggled.emit)

    def set_day_data(
        self,
        target_date: date,
        now: datetime,
        timed_items: list[Item],
        all_day_items: list[Item],
        palette: ThemePalette,
        use_24h: bool,
        *,
        documents: list[Document] | None = None,
    ) -> None:
        segments: list[TimedSegment] = []
        for item in timed_items:
            for seg in split_timed_item_for_week(item, target_date):
                if seg.day_index == 0:
                    segments.append(seg)
        segments.sort(
            key=lambda s: (
                s.start_minute,
                s.end_minute,
                s.item.id if s.item.id is not None else 0,
                s.item.title.lower(),
            )
        )

        seen_task_ids: set[int] = set()
        tasks_done = 0
        tasks_total = 0
        for item in list(all_day_items) + [s.item for s in segments]:
            if item.is_task:
                key = item.id if item.id is not None else id(item)
                if key not in seen_task_ids:
                    seen_task_ids.add(key)
                    tasks_total += 1
                    if item.completed:
                        tasks_done += 1

        self._header.set_state(
            target_date=target_date,
            today=now.date(),
            palette=palette,
            total_items=len(all_day_items) + len(segments),
            tasks_done=tasks_done,
            tasks_total=tasks_total,
        )
        self._canvas.set_state(
            target_date=target_date,
            now=now,
            all_day_items=all_day_items,
            timed_segments=segments,
            palette=palette,
            use_24h=use_24h,
            documents=documents,
        )

    def update_clock(self, now: datetime) -> None:
        self._canvas.update_clock(now)
