"""Interactive spotlight guided tour overlay painted directly over MainWindow."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ui.styles import LIGHT_THEME, ThemePalette


@dataclass(slots=True)
class TourStep:
    title: str
    description: str
    target_widget: QWidget
    hint: str = ""


class TourOverlay(QWidget):
    """Dims the window while cutting out a glowing spotlight around each live UI target."""

    finished = Signal()

    def __init__(
        self,
        parent: QWidget,
        steps: list[TourStep],
        palette: ThemePalette = LIGHT_THEME,
    ) -> None:
        super().__init__(parent)
        self._steps = [s for s in steps if s.target_widget is not None]
        self._palette = palette
        self._index = 0

        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # Floating popover card anchored near the spotlight cutout
        self._card = QFrame(self)
        self._card.setObjectName("undoToast")
        self._card.setFixedWidth(330)

        card_layout = QVBoxLayout(self._card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(8)

        top_row = QHBoxLayout()
        self._step_badge = QLabel(self._card)
        self._step_badge.setObjectName("sectionLabel")
        top_row.addWidget(self._step_badge)
        top_row.addStretch(1)

        skip_btn = QPushButton("Skip", self._card)
        skip_btn.setObjectName("ghostButton")
        skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        skip_btn.clicked.connect(self.finish_tour)
        top_row.addWidget(skip_btn)
        card_layout.addLayout(top_row)

        self._title_lbl = QLabel(self._card)
        self._title_lbl.setStyleSheet("font-size: 14px; font-weight: 700;")
        self._title_lbl.setWordWrap(True)
        card_layout.addWidget(self._title_lbl)

        self._desc_lbl = QLabel(self._card)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setStyleSheet(f"color: {palette.text_secondary}; font-size: 12px;")
        card_layout.addWidget(self._desc_lbl)

        self._hint_lbl = QLabel(self._card)
        self._hint_lbl.setWordWrap(True)
        self._hint_lbl.setStyleSheet(
            f"color: {palette.now_line}; font-size: 11px; font-weight: 600;"
        )
        card_layout.addWidget(self._hint_lbl)

        nav_row = QHBoxLayout()
        nav_row.setContentsMargins(0, 4, 0, 0)
        nav_row.setSpacing(8)

        self._back_btn = QPushButton("← Back", self._card)
        self._back_btn.setObjectName("ghostButton")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self.previous_step)
        nav_row.addWidget(self._back_btn)

        nav_row.addStretch(1)

        self._next_btn = QPushButton("Next →", self._card)
        self._next_btn.setObjectName("primaryButton")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self.next_step)
        nav_row.addWidget(self._next_btn)
        card_layout.addLayout(nav_row)

        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self._update_step()
        self.show()
        self.raise_()
        self.setFocus()

    @property
    def current_index(self) -> int:
        return self._index

    @property
    def step_count(self) -> int:
        return len(self._steps)

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._desc_lbl.setStyleSheet(f"color: {palette.text_secondary}; font-size: 12px;")
        self._hint_lbl.setStyleSheet(
            f"color: {palette.now_line}; font-size: 11px; font-weight: 600;"
        )
        self.update()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
            self._position_card()
            self.update()
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finish_tour()
            return
        if event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next_step()
            return
        if event.key() == Qt.Key.Key_Left:
            self.previous_step()
            return
        super().keyPressEvent(event)

    def next_step(self) -> None:
        if self._index + 1 >= len(self._steps):
            self.finish_tour()
            return
        self._index += 1
        self._update_step()

    def previous_step(self) -> None:
        if self._index > 0:
            self._index -= 1
            self._update_step()

    def finish_tour(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            parent.removeEventFilter(self)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def _spotlight_rect(self) -> QRectF:
        if not self._steps:
            return QRectF()
        target = self._steps[self._index].target_widget
        if not target.isVisible():
            return QRectF(self.width() / 2 - 120, self.height() / 2 - 40, 240, 80)
        top_left = target.mapTo(self.parentWidget(), QPoint(0, 0))
        r = QRect(top_left, target.size())
        return QRectF(r).adjusted(-5.0, -5.0, 5.0, 5.0)

    def _update_step(self) -> None:
        if not self._steps:
            self.finish_tour()
            return
        step = self._steps[self._index]
        self._step_badge.setText(f"STEP {self._index + 1} OF {len(self._steps)}")
        self._title_lbl.setText(step.title)
        self._desc_lbl.setText(step.description)
        self._hint_lbl.setText(step.hint)
        self._hint_lbl.setVisible(bool(step.hint))
        self._back_btn.setEnabled(self._index > 0)
        self._next_btn.setText("Finish" if self._index == len(self._steps) - 1 else "Next →")
        inner_w = self._card.width() - 32
        self._title_lbl.setFixedHeight(max(20, self._title_lbl.heightForWidth(inner_w)))
        self._desc_lbl.setFixedHeight(max(20, self._desc_lbl.heightForWidth(inner_w)))
        if step.hint:
            self._hint_lbl.setFixedHeight(max(18, self._hint_lbl.heightForWidth(inner_w)))
        self._card.layout().activate()
        self._card.adjustSize()
        self._position_card()
        self.update()

    def _position_card(self) -> None:
        spot = self._spotlight_rect()
        cw = self._card.width()
        ch = self._card.sizeHint().height()
        self._card.resize(cw, ch)
        margin = 16.0

        # Try placing right of spotlight, then left, then below, then above, then centered
        candidates = [
            QPoint(int(spot.right() + margin), int(max(margin, min(self.height() - ch - margin, spot.top())))),
            QPoint(int(spot.left() - cw - margin), int(max(margin, min(self.height() - ch - margin, spot.top())))),
            QPoint(int(max(margin, min(self.width() - cw - margin, spot.left()))), int(spot.bottom() + margin)),
            QPoint(int(max(margin, min(self.width() - cw - margin, spot.left()))), int(spot.top() - ch - margin)),
        ]
        chosen: QPoint | None = None
        for pt in candidates:
            rect = QRectF(pt.x(), pt.y(), cw, ch)
            if (
                rect.left() >= margin
                and rect.top() >= margin
                and rect.right() <= self.width() - margin
                and rect.bottom() <= self.height() - margin
            ):
                chosen = pt
                break
        if chosen is None:
            chosen = QPoint(
                max(int(margin), (self.width() - cw) // 2),
                max(int(margin), (self.height() - ch) // 2),
            )
        self._card.move(chosen)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        spot = self._spotlight_rect()
        full = QPainterPath()
        full.addRect(QRectF(self.rect()))
        cutout = QPainterPath()
        cutout.addRoundedRect(spot, 10.0, 10.0)
        dim_path = full.subtracted(cutout)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 165 if self._palette.name == "dark" else 115))
        p.drawPath(dim_path)

        # Glowing #12F3F3 accent ring around highlighted target
        ring_color = QColor(self._palette.now_line)
        glow = QColor(ring_color)
        glow.setAlpha(70)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(glow, 6.0))
        p.drawRoundedRect(spot, 10.0, 10.0)
        p.setPen(QPen(ring_color, 2.0))
        p.drawRoundedRect(spot, 10.0, 10.0)
