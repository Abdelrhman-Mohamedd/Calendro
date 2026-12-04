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


# --- Rich Day Document Toolbar Icons ---


def checklist_icon(color: str, size: int = 16) -> QIcon:
    """Two circular checkboxes + lines echoing Calendro's circular checklist style."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Top row: checked circle + line
        p.drawEllipse(QPointF(4.3, 5.0), 2.3, 2.3)
        p.drawLine(QPointF(3.3, 5.0), QPointF(4.0, 5.7))
        p.drawLine(QPointF(4.0, 5.7), QPointF(5.5, 4.1))
        p.drawLine(QPointF(8.5, 5.0), QPointF(s - 2.0, 5.0))

        # Bottom row: open circle + line
        p.drawEllipse(QPointF(4.3, 11.2), 2.3, 2.3)
        p.drawLine(QPointF(8.5, 11.2), QPointF(s - 2.0, 11.2))

    return _render_icon(_draw, color, size)


def bullet_list_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        for y in (4.2, 8.0, 11.8):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(QPointF(3.4, y), 1.2, 1.2)
            p.setPen(pen)
            p.drawLine(QPointF(6.8, y), QPointF(s - 2.0, y))

    return _render_icon(_draw, color, size)


def numbered_list_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        # Tiny "1"
        p.drawLine(QPointF(3.4, 3.0), QPointF(3.4, 5.4))
        p.drawLine(QPointF(2.7, 3.6), QPointF(3.4, 3.0))
        # Tiny "2" / dot-bars for compact legibility
        p.drawLine(QPointF(2.5, 7.2), QPointF(4.2, 7.2))
        p.drawLine(QPointF(4.2, 7.2), QPointF(2.5, 8.8))
        p.drawLine(QPointF(2.5, 8.8), QPointF(4.2, 8.8))
        # Tiny "3"
        p.drawLine(QPointF(2.5, 10.8), QPointF(4.2, 10.8))
        p.drawLine(QPointF(2.9, 11.8), QPointF(4.2, 11.8))
        p.drawLine(QPointF(2.5, 12.8), QPointF(4.2, 12.8))
        p.drawLine(QPointF(4.2, 10.8), QPointF(4.2, 12.8))

        for y in (4.2, 8.0, 11.8):
            p.drawLine(QPointF(7.2, y), QPointF(s - 2.0, y))

    return _render_icon(_draw, color, size)


def table_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r = QRectF(2.2, 2.8, s - 4.4, s - 5.6)
        p.drawRoundedRect(r, 2.0, 2.0)
        # Header divider + row divider + vertical column divider
        p.drawLine(QPointF(r.left(), r.top() + 3.6), QPointF(r.right(), r.top() + 3.6))
        p.drawLine(QPointF(r.left(), r.top() + 7.2), QPointF(r.right(), r.top() + 7.2))
        p.drawLine(QPointF(s / 2.0, r.top()), QPointF(s / 2.0, r.bottom()))

    return _render_icon(_draw, color, size)


def divider_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        y = s / 2.0
        for x0, x1 in ((2.0, 4.4), (6.8, 9.2), (11.6, 14.0)):
            p.drawLine(QPointF(x0, y), QPointF(x1, y))

    return _render_icon(_draw, color, size)


def text_color_icon(color: str, swatch: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        cx = s / 2.0
        # Crisp vector 'A'
        p.drawLine(QPointF(cx, 2.4), QPointF(cx - 3.6, 10.4))
        p.drawLine(QPointF(cx, 2.4), QPointF(cx + 3.6, 10.4))
        p.drawLine(QPointF(cx - 2.3, 7.8), QPointF(cx + 2.3, 7.8))
        # Color bar underneath
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(swatch))
        p.drawRoundedRect(QRectF(2.4, 12.2, s - 4.8, 2.4), 1.0, 1.0)

    return _render_icon(_draw, color, size)


def highlight_icon(color: str, swatch: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        # Tilted highlighter nib
        path = QPainterPath()
        path.moveTo(4.2, 10.2)
        path.lineTo(9.4, 3.0)
        path.lineTo(12.6, 5.3)
        path.lineTo(7.4, 11.4)
        path.closeSubpath()
        p.drawPath(path)
        # Highlight bar underneath
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(swatch))
        p.drawRoundedRect(QRectF(2.4, 12.4, s - 4.8, 2.2), 1.0, 1.0)

    return _render_icon(_draw, color, size)


def align_icon(color: str, align: str = "left", size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        widths = (s - 4.4, s - 7.8, s - 5.4, s - 9.0)
        ys = (3.6, 6.5, 9.5, 12.4)
        for y, w in zip(ys, widths):
            if align == "center":
                x0 = (s - w) / 2.0
            elif align == "right":
                x0 = s - 2.2 - w
            else:
                x0 = 2.2
            p.drawLine(QPointF(x0, y), QPointF(x0 + w, y))

    return _render_icon(_draw, color, size)


def clear_format_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        # Top bar & stem of T
        p.drawLine(QPointF(4.0, 3.4), QPointF(12.2, 3.4))
        p.drawLine(QPointF(8.1, 3.4), QPointF(7.2, 12.4))
        # Diagonal strike-through
        p.drawLine(QPointF(2.8, 13.0), QPointF(13.2, 2.8))

    return _render_icon(_draw, color, size)


def undo_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(4.0, 6.6)
        path.lineTo(9.4, 6.6)
        path.cubicTo(12.4, 6.6, 12.8, 11.8, 9.2, 11.8)
        path.lineTo(6.2, 11.8)
        p.drawPath(path)
        p.drawLine(QPointF(6.2, 4.4), QPointF(3.6, 6.6))
        p.drawLine(QPointF(6.2, 8.8), QPointF(3.6, 6.6))

    return _render_icon(_draw, color, size)


def redo_icon(color: str, size: int = 16) -> QIcon:
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.45)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(12.0, 6.6)
        path.lineTo(6.6, 6.6)
        path.cubicTo(3.6, 6.6, 3.2, 11.8, 6.8, 11.8)
        path.lineTo(9.8, 11.8)
        p.drawPath(path)
        p.drawLine(QPointF(9.8, 4.4), QPointF(12.4, 6.6))
        p.drawLine(QPointF(9.8, 8.8), QPointF(12.4, 6.6))

    return _render_icon(_draw, color, size)


def document_icon(color: str, size: int = 16) -> QIcon:
    """Crisp folded-corner page icon for rich Inbox Documents."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        l, t, r, b = 3.2, 2.0, s - 3.2, s - 2.0
        fold = 3.4
        path = QPainterPath()
        path.moveTo(l, t)
        path.lineTo(r - fold, t)
        path.lineTo(r, t + fold)
        path.lineTo(r, b)
        path.lineTo(l, b)
        path.closeSubpath()
        p.drawPath(path)

        p.drawLine(QPointF(r - fold, t), QPointF(r - fold, t + fold))
        p.drawLine(QPointF(r - fold, t + fold), QPointF(r, t + fold))
        p.drawLine(QPointF(l + 2.2, s * 0.56), QPointF(r - 2.2, s * 0.56))
        p.drawLine(QPointF(l + 2.2, s * 0.74), QPointF(r - 4.0, s * 0.74))

    return _render_icon(_draw, color, size)


def image_icon(color: str, size: int = 16) -> QIcon:
    """Crisp landscape picture icon for inserting images into Documents."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        p.drawRoundedRect(QRectF(2.2, 2.8, s - 4.4, s - 5.6), 2.2, 2.2)
        # Sun dot
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(s * 0.36, s * 0.42), 1.25, 1.25)
        # Mountain ridge
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        path = QPainterPath()
        path.moveTo(2.8, s - 4.0)
        path.lineTo(s * 0.44, s * 0.56)
        path.lineTo(s * 0.62, s * 0.72)
        path.lineTo(s * 0.78, s * 0.48)
        path.lineTo(s - 2.8, s - 4.0)
        p.drawPath(path)

    return _render_icon(_draw, color, size)


def star_icon(color: str, *, filled: bool = False, size: int = 16) -> QIcon:
    """Crisp 5-point star icon for pinned/starred Documents."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        import math

        cx, cy = s / 2.0, s / 2.0
        outer = s * 0.39
        inner = s * 0.18
        path = QPainterPath()
        for i in range(10):
            angle = math.radians(-90.0 + i * 36.0)
            r = outer if i % 2 == 0 else inner
            pt = QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle))
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        path.closeSubpath()

        pen = QPen(c, 1.3)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(c if filled else Qt.BrushStyle.NoBrush)
        p.drawPath(path)

    return _render_icon(_draw, color, size)


def timer_icon(color: str, size: int = 16) -> QIcon:
    """Minimalist stopwatch/focus timer vector icon."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        cx = s / 2.0
        cy = s * 0.56
        r = s * 0.34
        p.drawEllipse(QPointF(cx, cy), r, r)
        # Top stem
        p.drawLine(QPointF(cx - 2.2, s * 0.14), QPointF(cx + 2.2, s * 0.14))
        # Hands
        p.drawLine(QPointF(cx, cy), QPointF(cx, cy - r * 0.58))
        p.drawLine(QPointF(cx, cy), QPointF(cx + r * 0.44, cy + r * 0.16))

    return _render_icon(_draw, color, size)


def outline_icon(color: str, size: int = 16) -> QIcon:
    """Clean hierarchical outline / Table of Contents icon."""
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        pen = QPen(c, 1.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(2.5, 4.0), QPointF(s - 2.5, 4.0))
        p.drawLine(QPointF(5.5, 8.0), QPointF(s - 2.5, 8.0))
        p.drawLine(QPointF(5.5, 12.0), QPointF(s - 4.5, 12.0))

    return _render_icon(_draw, color, size)



