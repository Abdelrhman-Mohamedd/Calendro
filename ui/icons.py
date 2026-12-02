"""Crisp HiDPI vector QIcons drawn with QPainter so toolbar chrome has zero Unicode glyphs."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _render_icon(draw_fn, color: str, size: int = 18) -> QIcon:
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_fn(p, size, QColor(color))
    p.end()
    return QIcon(pm)


def chevron_left_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.55)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        cx, cy = s / 2.0, s / 2.0
        p.drawLine(QPointF(cx + 2.2, cy - 4.4), QPointF(cx - 2.2, cy))
        p.drawLine(QPointF(cx - 2.2, cy), QPointF(cx + 2.2, cy + 4.4))

    return _render_icon(_draw, color, size)


def chevron_right_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.55)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        cx, cy = s / 2.0, s / 2.0
        p.drawLine(QPointF(cx - 2.2, cy - 4.4), QPointF(cx + 2.2, cy))
        p.drawLine(QPointF(cx + 2.2, cy), QPointF(cx - 2.2, cy + 4.4))

    return _render_icon(_draw, color, size)


def plus_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        cx, cy = s / 2.0, s / 2.0
        r = 4.6
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        p.drawLine(QPointF(cx, cy - r), QPointF(cx, cy + r))

    return _render_icon(_draw, color, size)


def search_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = s / 2.0 - 1.2, s / 2.0 - 1.2
        p.drawEllipse(QPointF(cx, cy), 4.6, 4.6)
        p.drawLine(QPointF(cx + 3.3, cy + 3.3), QPointF(cx + 6.8, cy + 6.8))

    return _render_icon(_draw, color, size)


def sidebar_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(2.0, 3.0, s - 4.0, s - 6.0), 2.5, 2.5)
        p.drawLine(QPointF(6.2, 3.0), QPointF(6.2, s - 3.0))

    return _render_icon(_draw, color, size)


def theme_icon(color: str, is_dark: bool, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        cx, cy = s / 2.0, s / 2.0
        if is_dark:
            # Sun icon (switch to light)
            pen = QPen(c, 1.4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 3.1, 3.1)
            for dx, dy in (
                (0, -6.0), (0, 6.0), (-6.0, 0), (6.0, 0),
                (-4.2, -4.2), (4.2, 4.2), (-4.2, 4.2), (4.2, -4.2),
            ):
                p.drawLine(QPointF(cx + dx * 0.78, cy + dy * 0.78), QPointF(cx + dx, cy + dy))
        else:
            # Crescent moon icon (switch to dark)
            outer = QPainterPath()
            outer.addEllipse(QPointF(cx, cy), 5.2, 5.2)
            cut = QPainterPath()
            cut.addEllipse(QPointF(cx + 3.0, cy - 2.2), 4.7, 4.7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawPath(outer.subtracted(cut))

    return _render_icon(_draw, color, size)


def settings_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        # 3 clean horizontal slider lines
        for y, knob_x in ((4.5, 6.0), (8.0, 11.0), (11.5, 7.5)):
            p.drawLine(QPointF(2.5, y), QPointF(s - 2.5, y))
            p.setBrush(c)
            p.drawEllipse(QPointF(knob_x, y), 1.6, 1.6)
            p.setBrush(Qt.BrushStyle.NoBrush)

    return _render_icon(_draw, color, size)


def help_icon(color: str, size: int = 16) -> QIcon:
    """Draw a crisp circular '?' icon for the User Manual button."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        cx, cy = s / 2.0, s / 2.0
        p.drawEllipse(QPointF(cx, cy), s / 2.0 - 1.8, s / 2.0 - 1.8)

        # Question mark hook
        arc_path = QPainterPath()
        arc_path.moveTo(cx - 2.0, cy - 1.7)
        arc_path.cubicTo(cx - 2.0, cy - 4.0, cx + 2.2, cy - 4.0, cx + 2.1, cy - 1.5)
        arc_path.cubicTo(cx + 2.0, cy - 0.1, cx, cy - 0.1, cx, cy + 1.1)
        p.drawPath(arc_path)

        # Bottom dot
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(cx, cy + 3.4), 0.95, 0.95)

    return _render_icon(_draw, color, size)

