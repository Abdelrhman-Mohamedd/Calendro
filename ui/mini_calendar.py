"""Interactive mini month calendar widget embedded in Calendro's left rail."""

from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.calendar_logic import month_grid_dates, shift_month
from ui.icons import chevron_left_icon, chevron_right_icon
from ui.styles import LIGHT_THEME, ThemePalette


class _MiniMonthGrid(QWidget):
    date_clicked = Signal(object)  # (date,)
    date_double_clicked = Signal(object)  # (date,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._year = date.today().year
        self._month = date.today().month
        self._first_weekday = 0
        self._dates: list[date] = []
        self._today = date.today()
        self._focused_date = date.today()
        self._highlight_week_start: date | None = None
        self._active_dates: set[date] = set()
        self._hovered_date: date | None = None
        self._palette: ThemePalette = LIGHT_THEME
        self.setMouseTracking(True)
        self.setFixedHeight(178)

    def set_state(
        self,
        *,
        year: int,
        month: int,
        first_weekday: int,
        today: date,
        focused_date: date,
        highlight_week_start: date | None,
        active_dates: set[date],
        palette: ThemePalette,
    ) -> None:
        self._year = year
        self._month = month
        self._first_weekday = first_weekday
        self._dates = month_grid_dates(year, month, first_weekday)
        self._today = today
        self._focused_date = focused_date
        self._highlight_week_start = highlight_week_start
        self._active_dates = active_dates
        self._palette = palette
        rows = max(1, len(self._dates) // 7)
        self.setFixedHeight(22 + rows * 25 + 6)
        self.update()

    def _date_at(self, pos: QPointF) -> date | None:
        if pos.y() < 22 or not self._dates:
            return None
        col_w = max(1.0, self.width() / 7.0)
        col = max(0, min(6, int(pos.x() / col_w)))
        row = int((pos.y() - 22) // 25)
        idx = row * 7 + col
        return self._dates[idx] if 0 <= idx < len(self._dates) else None

    def leaveEvent(self, event) -> None:
        if self._hovered_date is not None:
            self._hovered_date = None
            self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        d = self._date_at(event.position())
        if d != self._hovered_date:
            self._hovered_date = d
            self.update()
        self.setCursor(Qt.CursorShape.PointingHandCursor if d is not None else Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            d = self._date_at(event.position())
            if d is not None:
                self.date_clicked.emit(d)
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            d = self._date_at(event.position())
            if d is not None:
                self.date_double_clicked.emit(d)
                return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette

        if not self._dates:
            return

        col_w = max(1.0, self.width() / 7.0)
        base_monday = date(2026, 6, 1)

        # Weekday initial row (S M T W T F S / M T W T F S S)
        wd_font = QFont(self.font())
        wd_font.setPointSize(7)
        wd_font.setWeight(QFont.Weight.DemiBold)
        p.setFont(wd_font)
        p.setPen(QColor(pal.text_muted))
        for col in range(7):
            ch = (base_monday + timedelta(days=(self._first_weekday + col) % 7)).strftime("%a")[0]
            p.drawText(QRectF(col * col_w, 0, col_w, 18), Qt.AlignmentFlag.AlignCenter, ch)

        # Optional subtle band highlighting the currently viewed week
        rows = len(self._dates) // 7
        if self._highlight_week_start is not None:
            for row in range(rows):
                if self._dates[row * 7] == self._highlight_week_start:
                    band_rect = QRectF(0, 22 + row * 25, self.width(), 24)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(pal.hover_tint))
                    p.drawRoundedRect(band_rect, 6.0, 6.0)
                    break

        num_font = QFont(self.font())
        num_font.setPointSize(8)
        num_font.setWeight(QFont.Weight.Medium)
        p.setFont(num_font)

        for idx, d in enumerate(self._dates):
            row, col = divmod(idx, 7)
            cx = col * col_w + col_w / 2.0
            cy = 22 + row * 25 + 11.5
            in_month = d.year == self._year and d.month == self._month
            is_today = d == self._today
            is_focused = d == self._focused_date
            is_hovered = d == self._hovered_date

            if is_today:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.today_badge_bg))
                p.drawEllipse(QPointF(cx, cy), 10.0, 10.0)
                p.setPen(QColor(pal.today_badge_text))
            else:
                if is_hovered:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(pal.surface_alt_bg))
                    p.drawEllipse(QPointF(cx, cy), 10.0, 10.0)
                if is_focused:
                    p.setPen(QPen(QColor(pal.event_stripe), 1.3))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QPointF(cx, cy), 10.0, 10.0)
                p.setPen(QColor(pal.text_primary if in_month else pal.text_muted))

            p.drawText(QRectF(col * col_w, 22 + row * 25, col_w, 22), Qt.AlignmentFlag.AlignCenter, str(d.day))

            if d in self._active_dates:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.today_badge_text if is_today else pal.event_stripe))
                p.drawEllipse(QPointF(cx, 22 + row * 25 + 21.5), 1.5, 1.5)


class MiniMonthWidget(QWidget):
    """Self-contained mini month navigator with independent month browsing."""

    date_selected = Signal(object)  # (date,)
    date_focus_requested = Signal(object)  # (date,)
    month_browsed = Signal(int, int)  # (year, month)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._view_year = date.today().year
        self._view_month = date.today().month
        self._first_weekday = 0
        self._palette: ThemePalette = LIGHT_THEME

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        hdr = QHBoxLayout()
        hdr.setContentsMargins(2, 0, 0, 0)
        hdr.setSpacing(2)

        self._title = QLabel()
        self._title.setStyleSheet("font-size: 12px; font-weight: 600;")
        hdr.addWidget(self._title)
        hdr.addStretch(1)

        self._prev_btn = QPushButton()
        self._prev_btn.setObjectName("ghostIconButton")
        self._prev_btn.setFixedSize(24, 24)
        self._prev_btn.setToolTip("Previous month")
        self._prev_btn.clicked.connect(lambda: self._step_month(-1))
        hdr.addWidget(self._prev_btn)

        self._next_btn = QPushButton()
        self._next_btn.setObjectName("ghostIconButton")
        self._next_btn.setFixedSize(24, 24)
        self._next_btn.setToolTip("Next month")
        self._next_btn.clicked.connect(lambda: self._step_month(1))
        hdr.addWidget(self._next_btn)

        layout.addLayout(hdr)

        self._grid = _MiniMonthGrid(self)
        self._grid.date_clicked.connect(self.date_selected.emit)
        self._grid.date_double_clicked.connect(self.date_focus_requested.emit)
        layout.addWidget(self._grid)

    @property
    def visible_year_month(self) -> tuple[int, int]:
        return self._view_year, self._view_month

    def _step_month(self, delta: int) -> None:
        shifted = shift_month(date(self._view_year, self._view_month, 1), delta)
        self._view_year = shifted.year
        self._view_month = shifted.month
        self.month_browsed.emit(self._view_year, self._view_month)

    def sync_month(self, year: int, month: int) -> None:
        self._view_year = year
        self._view_month = month

    def set_state(
        self,
        *,
        first_weekday: int,
        today: date,
        focused_date: date,
        highlight_week_start: date | None,
        active_dates: set[date],
        palette: ThemePalette,
    ) -> None:
        self._first_weekday = first_weekday
        self._palette = palette
        self._title.setText(date(self._view_year, self._view_month, 1).strftime("%B %Y"))
        self._prev_btn.setIcon(chevron_left_icon(palette.text_secondary, 14))
        self._next_btn.setIcon(chevron_right_icon(palette.text_secondary, 14))
        self._grid.set_state(
            year=self._view_year,
            month=self._view_month,
            first_weekday=first_weekday,
            today=today,
            focused_date=focused_date,
            highlight_week_start=highlight_week_start,
            active_dates=active_dates,
            palette=palette,
        )

