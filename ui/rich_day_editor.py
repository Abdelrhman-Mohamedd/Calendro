"""Word/Notion-style rich daily document editor for Calendro Day Focus view."""

from __future__ import annotations

import base64
from datetime import date
from pathlib import Path
import re

from core.markdown_parser import InlineSpan, MdBlock, looks_like_markdown, parse_markdown
from core.models import Document

from PySide6.QtCore import QBuffer, QIODevice, QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDropEvent,
    QFont,
    QFontDatabase,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QSyntaxHighlighter,
    QTextBlock,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextLength,
    QTextListFormat,
    QTextTable,
    QTextTableCellFormat,
    QTextTableFormat,
)
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from ui.icons import (
    align_icon,
    bullet_list_icon,
    checklist_icon,
    chevron_left_icon,
    clear_format_icon,
    divider_icon,
    highlight_icon,
    image_icon,
    numbered_list_icon,
    outline_icon,
    redo_icon,
    star_icon,
    table_icon,
    text_color_icon,
    undo_icon,
)
from ui.styles import DARK_THEME, LIGHT_THEME, ThemePalette

CHECKBOX_SIZE = 15.0
MAX_PAGE_WIDTH = 780
MIN_SIDE_MARGIN = 26
MAX_EMBED_IMAGE_WIDTH = 660
MIME_DOC_TAB_ID = "application/x-calendro-doc-tab"
_IMAGE_FILE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_MD_FILE_EXTS = {".md", ".markdown"}

# Curated high-legibility palettes tuned for both neutral dark & crisp light themes.
TEXT_COLOR_SWATCHES: list[tuple[str, str]] = [
    ("Cyan", "#12F3F3"),
    ("Sky", "#60A5FA"),
    ("Indigo", "#8B95F6"),
    ("Purple", "#C084FC"),
    ("Emerald", "#34D399"),
    ("Amber", "#FBBF24"),
    ("Orange", "#FB923C"),
    ("Rose", "#F87171"),
    ("Muted", "#8E929E"),
]

HIGHLIGHT_SWATCHES_DARK: list[tuple[str, str]] = [
    ("Cyan", "#103D42"),
    ("Blue", "#1B2E4B"),
    ("Purple", "#33214A"),
    ("Green", "#153629"),
    ("Amber", "#423314"),
    ("Rose", "#441E25"),
]

HIGHLIGHT_SWATCHES_LIGHT: list[tuple[str, str]] = [
    ("Cyan", "#D4FAFA"),
    ("Blue", "#DBEAFE"),
    ("Purple", "#F3E8FF"),
    ("Green", "#D1FAE5"),
    ("Amber", "#FEF3C7"),
    ("Rose", "#FFE4E6"),
]

BLOCK_STYLES: list[tuple[str, str, int, QFont.Weight, float, float]] = [
    ("normal", "Normal", 11, QFont.Weight.Normal, 2.0, 4.0),
    ("h1", "Heading 1", 21, QFont.Weight.Bold, 12.0, 8.0),
    ("h2", "Heading 2", 16, QFont.Weight.Bold, 14.0, 6.0),
    ("h3", "Heading 3", 13, QFont.Weight.DemiBold, 10.0, 4.0),
    ("quote", "Quote", 11, QFont.Weight.Normal, 6.0, 6.0),
]

FONT_SIZES = [9, 10, 11, 12, 14, 16, 18, 21, 24, 28]

# Curated Layout B Table Designs: (id, label, dark_hdr, light_hdr, dark_stripe, light_stripe, dark_border, light_border, border_px)
TABLE_DESIGNS: list[tuple[str, str, str, str, str | None, str | None, str, str, float]] = [
    ("minimal", "Minimal", "#191B20", "#F2F3F5", None, None, "#23252C", "#E4E5E9", 1.0),
    ("cyan", "Cyan Accent", "#113237", "#D7FAFA", None, None, "#1D4E55", "#9EEAEA", 1.0),
    ("striped", "Striped", "#191B20", "#F2F3F5", "#14161B", "#F8F9FB", "#23252C", "#E4E5E9", 1.0),
    ("indigo", "Indigo", "#1D2136", "#E9ECFB", None, None, "#30365A", "#C8CEF5", 1.0),
    ("emerald", "Emerald", "#142921", "#E2F5EC", None, None, "#234739", "#B4E4CE", 1.0),
    ("borderless", "Borderless", "#191B20", "#F2F3F5", "#14161B", "#F8F9FB", "#23252C", "#E4E5E9", 0.0),
]

TABLE_WIDTH_OPTIONS: list[tuple[str, int]] = [
    ("50%", 50),
    ("65%", 65),
    ("80%", 80),
    ("100%", 100),
]

TABLE_DENSITY_OPTIONS: list[tuple[str, float]] = [
    ("Compact", 4.0),
    ("Normal", 8.0),
    ("Spacious", 13.0),
]

# Broad Unicode emoji matcher covering pictographs, flags, dingbats, keycaps, skin tones & ZWJ sequences.
_EMOJI_RUN_RE = re.compile(
    r"(?:"
    r"[0-9#*]\uFE0F?\u20E3"
    r"|[\U0001F1E6-\U0001F1FF]{2}"
    r"|[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF\U00002B05-\U00002B55]"
    r"(?:[\uFE0F\U0001F3FB-\U0001F3FF]"
    r"|\u200D[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U00002300-\U000023FF\U00002B05-\U00002B55\uFE0F])*"
    r")"
)

_CACHED_EMOJI_FONT: str | None = None
_EMOJI_FONT_PROBED: bool = False


def _font_renders_emoji(family: str) -> bool:
    """Return True if Qt actually draws non-blank pixels for an emoji in `family`."""
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    font = QFont(family, 18)
    font.setStyleStrategy(QFont.StyleStrategy.NoFontMerging)
    painter.setFont(font)
    painter.setPen(QColor("#FFFFFF"))
    painter.drawText(QRect(0, 0, 32, 32), Qt.AlignmentFlag.AlignCenter, "🔐")
    painter.end()

    # Check if any pixel was painted with visible alpha
    for y in range(0, 32, 2):
        for x in range(0, 32, 2):
            if img.pixelColor(x, y).alpha() > 25:
                return True
    return False


def _resolve_working_emoji_font() -> str | None:
    """Pick the best Qt-renderable color (or outline fallback) emoji font on this OS."""
    global _CACHED_EMOJI_FONT, _EMOJI_FONT_PROBED
    if _EMOJI_FONT_PROBED:
        return _CACHED_EMOJI_FONT
    _EMOJI_FONT_PROBED = True

    from pathlib import Path
    import sys

    candidate_families: list[str] = []

    if sys.platform == "win32":
        candidate_families.extend(["Segoe UI Emoji", "Twemoji Mozilla", "Noto Color Emoji"])
    elif sys.platform == "darwin":
        candidate_families.extend(["Apple Color Emoji", "Twemoji Mozilla", "Noto Color Emoji"])
    else:
        # On Linux, Fedora/Arch ship COLRv1 Noto-COLRv1.ttf which Qt 6 renders blank;
        # prefer COLRv0 Twemoji (full color!) or CBDT Noto Color Emoji, falling back to Noto Emoji.
        font_files = [
            Path(__file__).resolve().parent.parent / "resources" / "fonts" / "TwemojiMozilla.ttf",
            Path("/usr/lib64/firefox/fonts/TwemojiMozilla.ttf"),
            Path("/usr/lib/firefox/fonts/TwemojiMozilla.ttf"),
            Path("/usr/share/fonts/twemoji/TwemojiMozilla.ttf"),
            Path("/usr/share/fonts/truetype/twemoji/TwemojiMozilla.ttf"),
            Path("/usr/share/fonts/google-noto-emoji-fonts/NotoEmoji-Regular.ttf"),
        ]
        for fpath in font_files:
            if fpath.is_file():
                fid = QFontDatabase.addApplicationFont(str(fpath))
                if fid != -1:
                    for fam in QFontDatabase.applicationFontFamilies(fid):
                        if fam not in candidate_families:
                            candidate_families.append(fam)
        for fam in ("Twemoji Mozilla", "Noto Color Emoji", "Noto Emoji"):
            if fam not in candidate_families:
                candidate_families.append(fam)

    for family in candidate_families:
        if _font_renders_emoji(family):
            _CACHED_EMOJI_FONT = family
            return family

    _CACHED_EMOJI_FONT = None
    return None


class _EmojiHighlighter(QSyntaxHighlighter):
    """Overlays a verified Qt-renderable emoji font onto emoji runs without altering stored HTML."""

    def __init__(self, doc: QTextDocument, emoji_family: str) -> None:
        super().__init__(doc)
        self._family = emoji_family

    def highlightBlock(self, text: str) -> None:
        if not text:
            return
        block = self.currentBlock()
        for match in _EMOJI_RUN_RE.finditer(text):
            utf16_start = len(text[: match.start()].encode("utf-16-le")) // 2
            utf16_len = len(match.group(0).encode("utf-16-le")) // 2

            # Preserve the underlying text fragment's point size / colors / strikeout
            base_cf: QTextCharFormat | None = None
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    rel = frag.position() - block.position()
                    if rel <= utf16_start < rel + frag.length():
                        base_cf = frag.charFormat()
                        break
                it += 1

            fmt = QTextCharFormat(base_cf) if base_cf is not None else QTextCharFormat()
            emoji_font = QFont(self._family)
            emoji_font.setStyleStrategy(QFont.StyleStrategy.NoFontMerging)
            if base_cf is not None and base_cf.fontPointSize() > 0:
                emoji_font.setPointSizeF(base_cf.fontPointSize())
            fmt.setFont(emoji_font)
            self.setFormat(utf16_start, utf16_len, fmt)


def _is_divider_block(block: QTextBlock) -> bool:
    return block.blockFormat().hasProperty(
        QTextBlockFormat.Property.BlockTrailingHorizontalRulerWidth
    )


def _is_checklist_block(block: QTextBlock) -> bool:
    return block.blockFormat().marker() in (
        QTextBlockFormat.MarkerType.Unchecked,
        QTextBlockFormat.MarkerType.Checked,
    )


def _is_quote_block(block: QTextBlock) -> bool:
    bf = block.blockFormat()
    return (
        block.textList() is None
        and not _is_divider_block(block)
        and bf.leftMargin() >= 14.0
        and bf.headingLevel() == 0
    )


def _draw_circular_checkbox(
    painter: QPainter,
    rect: QRectF,
    checked: bool,
    palette: ThemePalette,
) -> None:
    """Paint a crisp anti-aliased circular checkbox matching Calendro's editorial aesthetic."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if checked:
        fill = QColor(palette.today_badge_bg if palette.name == "dark" else palette.now_line)
        check_pen_color = QColor(palette.today_badge_text if palette.name == "dark" else "#FFFFFF")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(rect)

        pen = QPen(check_pen_color, 1.85)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        cx, cy = rect.center().x(), rect.center().y()
        r = rect.width() * 0.25
        painter.drawLine(QPointF(cx - r * 1.05, cy + r * 0.05), QPointF(cx - r * 0.15, cy + r * 0.95))
        painter.drawLine(QPointF(cx - r * 0.15, cy + r * 0.95), QPointF(cx + r * 1.15, cy - r * 0.85))
    else:
        border = QColor(palette.text_secondary if palette.name == "dark" else palette.text_muted)
        painter.setPen(QPen(border, 1.45))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(rect.adjusted(0.8, 0.8, -0.8, -0.8))
    painter.restore()


class _ToolbarFlowLayout(QLayout):
    """Minimal wrapping flow layout so the formatting toolbar stays 1 row when wide and wraps cleanly in narrow splits."""

    def __init__(self, parent: QWidget | None = None, h_spacing: int = 3, v_spacing: int = 4) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_space = h_spacing
        self._v_space = v_spacing

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), dry_run=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, dry_run=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, *, dry_run: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0

        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            sz = item.sizeHint()
            next_x = x + sz.width() + self._h_space
            if next_x - self._h_space > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y = y + line_h + self._v_space
                next_x = x + sz.width() + self._h_space
                line_h = 0
            if not dry_run:
                # Vertically center shorter items (like 22px separators) inside the 32px row
                y_off = max(0, (32 - sz.height()) // 2)
                item.setGeometry(QRect(x, y + y_off, sz.width(), sz.height()))
            x = next_x
            line_h = max(line_h, sz.height(), 32)

        return y + line_h - rect.y() + m.bottom()


class TableSizePickerWidget(QWidget):
    """Compact interactive hover grid for choosing table rows x columns."""

    table_chosen = Signal(int, int)  # (rows, cols)

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._max_rows = 6
        self._max_cols = 6
        self._hover_rows = 3
        self._hover_cols = 2
        self._cell_size = 20
        self._gap = 4
        self._pad = 10
        self._label_h = 22
        self.setMouseTracking(True)
        w = self._pad * 2 + self._max_cols * self._cell_size + (self._max_cols - 1) * self._gap
        h = self._pad * 2 + self._max_rows * self._cell_size + (self._max_rows - 1) * self._gap + self._label_h
        self.setFixedSize(w, h)

    def _cell_at(self, pos: QPointF) -> tuple[int, int]:
        step = self._cell_size + self._gap
        col = int((pos.x() - self._pad) // step) + 1
        row = int((pos.y() - self._pad) // step) + 1
        return (
            max(1, min(self._max_rows, row)),
            max(1, min(self._max_cols, col)),
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        r, c = self._cell_at(event.position())
        if r != self._hover_rows or c != self._hover_cols:
            self._hover_rows, self._hover_cols = r, c
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            r, c = self._cell_at(event.position())
            self.table_chosen.emit(max(2, r), max(1, c))
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        step = self._cell_size + self._gap
        active_fill = QColor(p.now_line)
        active_fill.setAlpha(95 if p.name == "dark" else 130)
        active_border = QColor(p.now_line)
        idle_fill = QColor(p.surface_alt_bg)
        idle_border = QColor(p.border)

        for r in range(1, self._max_rows + 1):
            for c in range(1, self._max_cols + 1):
                x = self._pad + (c - 1) * step
                y = self._pad + (r - 1) * step
                rect = QRectF(x, y, self._cell_size, self._cell_size)
                selected = r <= self._hover_rows and c <= self._hover_cols
                painter.setBrush(active_fill if selected else idle_fill)
                painter.setPen(QPen(active_border if selected else idle_border, 1.0))
                painter.drawRoundedRect(rect, 3.0, 3.0)

        label_y = self._pad + self._max_rows * step + 2
        font = QFont(self.font())
        font.setPointSize(9)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(p.text_secondary))
        painter.drawText(
            QRectF(0, label_y, self.width(), self._label_h),
            Qt.AlignmentFlag.AlignCenter,
            f"{self._hover_rows} × {self._hover_cols} table",
        )


class RichTextEdit(QTextEdit):
    """Word/Notion-inspired QTextEdit with clickable circular checkboxes, dashed rules, and tables."""

    format_state_changed = Signal()
    escape_pressed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dayDocEditor")
        self._palette: ThemePalette = LIGHT_THEME
        self._center_page: bool = True
        self._checkbox_hits: list[tuple[int, QRectF]] = []
        # Interactive mouse-drag table resize state
        self._resizing_table: QTextTable | None = None
        self._resize_col_index: int | None = None  # 0..cols-2 = internal divider, -1 = right outer edge
        self._resize_start_x: float = 0.0
        self._resize_start_widths: list[float] = []
        self._resize_start_table_pct: float = 100.0
        self._resize_table_rect: QRectF = QRectF()
        self._resize_guide_x: float | None = None

        self.setAcceptRichText(True)
        self.setAutoFormatting(QTextEdit.AutoFormattingFlag.AutoNone)
        self.setTabChangesFocus(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setMouseTracking(True)
        self.setPlaceholderText(
            "Write your day plan, headings, checklists, notes, or tables…\n"
            "Tip: Use the toolbar above, or type  #  for headings,  []  for checkboxes,  1.  for lists,  ---  for a divider."
        )

        base_font = QFont(self.font())
        base_font.setPointSize(11)
        self.setFont(base_font)
        self.document().setDocumentMargin(14)
        self.document().setIndentWidth(28)

        emoji_family = _resolve_working_emoji_font()
        self._emoji_highlighter = (
            _EmojiHighlighter(self.document(), emoji_family) if emoji_family else None
        )

        self.apply_palette(LIGHT_THEME)

    def set_center_page(self, centered: bool) -> None:
        self._center_page = bool(centered)
        self._update_page_margins()

    def _update_page_margins(self) -> None:
        w = self.width()
        if self._center_page and w > MAX_PAGE_WIDTH + MIN_SIDE_MARGIN * 2:
            side = (w - MAX_PAGE_WIDTH) // 2
        else:
            side = MIN_SIDE_MARGIN
        self.setViewportMargins(side, 10, side, 20)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_page_margins()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        # Do NOT set `body { color: ... }` in defaultStyleSheet — Qt's setHtml() would bake
        # the dark/light text color permanently into every <span>! QSS + QPalette handle body color.
        self.document().setDefaultStyleSheet(
            f"""
            li.unchecked::marker {{ content: " "; }}
            li.checked::marker {{ content: " "; }}
            hr {{ height: 1px; border-width: 0; background-color: transparent; }}
            a {{ color: {palette.now_line}; }}
            """
        )
        self._restyle_theme_sensitive_elements()
        self.viewport().update()

    @staticmethod
    def _is_invisible_neutral_fg(color: QColor, is_dark: bool) -> bool:
        """Return True for neutral white-on-light or black-on-dark colors that should inherit theme text."""
        hex_c = color.name().lower()
        if hex_c in {"#f2f2f4", "#16171a"}:
            return True
        # Low-saturation neutral white/black/grey that clashes with active page background
        sat = color.hsvSaturation()
        val = color.value()
        if sat <= 28:
            if not is_dark and val >= 205:
                return True
            if is_dark and val <= 55:
                return True
        return False

    def _restyle_theme_sensitive_elements(self) -> None:
        """Keep table designs, checked items, and neutral text colors crisp when toggling Dark <-> Light."""
        doc = self.document()
        p = self._palette
        is_dark = p.name == "dark"
        checked_fg = QColor(p.completed_text)
        known_bgs = {
            c.lower()
            for _id, _lbl, dh, lh, ds, ls, _db, _lb, _bw in TABLE_DESIGNS
            for c in (dh, lh, ds, ls)
            if c is not None
        }

        self.blockSignals(True)
        try:
            # Update all tables in the document while preserving their chosen design preset
            root = doc.rootFrame()
            for frame in root.childFrames():
                if isinstance(frame, QTextTable):
                    design_id = self.detect_table_design(frame)
                    self._apply_table_design_colors(frame, design_id, known_bgs)

            # Heal any baked/pasted invisible neutral text colors (e.g., #f2f2f4 in Light mode)
            # on list formats, block char formats (used for 1., 2., • markers!), and inline fragments,
            # and keep checked checklist items aligned with current theme's muted color.
            healed_lists: set[int] = set()
            block = doc.begin()
            while block.isValid():
                tlist = block.textList()
                if tlist is not None and id(tlist) not in healed_lists:
                    healed_lists.add(id(tlist))
                    tlf = tlist.format()
                    if (
                        tlf.foreground().style() != Qt.BrushStyle.NoBrush
                        and self._is_invisible_neutral_fg(tlf.foreground().color(), is_dark)
                    ):
                        tlf.clearForeground()
                        tlist.setFormat(tlf)

                if block.blockFormat().marker() == QTextBlockFormat.MarkerType.Checked:
                    cur = QTextCursor(block)
                    cur.select(QTextCursor.SelectionType.BlockUnderCursor)
                    cf = QTextCharFormat()
                    cf.setForeground(QBrush(checked_fg))
                    cf.setFontStrikeOut(True)
                    cur.mergeCharFormat(cf)
                else:
                    bcf = block.charFormat()
                    if (
                        bcf.foreground().style() != Qt.BrushStyle.NoBrush
                        and self._is_invisible_neutral_fg(bcf.foreground().color(), is_dark)
                    ):
                        updated_bcf = QTextCharFormat(bcf)
                        updated_bcf.clearForeground()
                        bcur = QTextCursor(block)
                        bcur.setBlockCharFormat(updated_bcf)

                    bbf = block.blockFormat()
                    if (
                        bbf.foreground().style() != Qt.BrushStyle.NoBrush
                        and self._is_invisible_neutral_fg(bbf.foreground().color(), is_dark)
                    ):
                        updated_bbf = QTextBlockFormat(bbf)
                        updated_bbf.clearForeground()
                        bcur = QTextCursor(block)
                        bcur.setBlockFormat(updated_bbf)

                    it = block.begin()
                    while not it.atEnd():
                        frag = it.fragment()
                        if frag.isValid():
                            fcf = frag.charFormat()
                            updated_cf = QTextCharFormat(fcf)
                            changed = False
                            if (
                                fcf.foreground().style() != Qt.BrushStyle.NoBrush
                                and self._is_invisible_neutral_fg(fcf.foreground().color(), is_dark)
                            ):
                                updated_cf.clearForeground()
                                changed = True
                            # Keep inline-code pill backgrounds & accent text crisp across Dark <-> Light toggles
                            if fcf.background().style() != Qt.BrushStyle.NoBrush:
                                bg_hex = fcf.background().color().name().lower()
                                code_bgs = {
                                    DARK_THEME.surface_alt_bg.lower(),
                                    LIGHT_THEME.surface_alt_bg.lower(),
                                    "#1c1e22",
                                    "#f2f3f5",
                                }
                                if bg_hex in code_bgs:
                                    fams = [str(f).lower() for f in (fcf.fontFamilies() or [])]
                                    if fcf.fontFixedPitch() or any(
                                        m in fam for fam in fams for m in ("mono", "consolas", "cascadia")
                                    ):
                                        updated_cf.setBackground(QBrush(QColor(p.surface_alt_bg)))
                                        if fcf.foreground().color().name().lower() in {
                                            DARK_THEME.now_line.lower(),
                                            LIGHT_THEME.now_line.lower(),
                                        }:
                                            updated_cf.setForeground(QBrush(QColor(p.now_line)))
                                        changed = True
                            if changed:
                                fcur = QTextCursor(doc)
                                fcur.setPosition(frag.position())
                                fcur.setPosition(
                                    frag.position() + frag.length(),
                                    QTextCursor.MoveMode.KeepAnchor,
                                )
                                fcur.setCharFormat(updated_cf)
                        it += 1
                block = block.next()
        finally:
            self.blockSignals(False)

    def has_rich_structure(self) -> bool:
        """Return True if document contains tables, images, dividers, or checklist/list blocks."""
        doc = self.document()
        for frame in doc.rootFrame().childFrames():
            if isinstance(frame, QTextTable):
                return True
        block = doc.begin()
        while block.isValid():
            if _is_divider_block(block) or _is_checklist_block(block):
                return True
            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid() and frag.charFormat().isImageFormat():
                    return True
                it += 1
            block = block.next()
        return False

    # --- Custom Painting: Circular Checkboxes, Dashed Dividers, Quote Accent Bars ---

    def _checkbox_rect_for_block(self, block: QTextBlock) -> QRectF:
        cr = self.cursorRect(QTextCursor(block))
        cb_x = float(cr.left()) - CHECKBOX_SIZE - 9.0
        cb_y = float(cr.top()) + max(0.0, (float(cr.height()) - CHECKBOX_SIZE) / 2.0)
        return QRectF(cb_x, cb_y, CHECKBOX_SIZE, CHECKBOX_SIZE)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette
        vp_rect = self.viewport().rect()
        bg_color = QColor(p.surface_bg)
        self._checkbox_hits = []

        block = self.document().begin()
        while block.isValid():
            cr = self.cursorRect(QTextCursor(block))
            if cr.bottom() >= -24 and cr.top() <= vp_rect.height() + 24:
                marker = block.blockFormat().marker()
                if marker in (
                    QTextBlockFormat.MarkerType.Unchecked,
                    QTextBlockFormat.MarkerType.Checked,
                ):
                    cb_rect = self._checkbox_rect_for_block(block)
                    # Mask Qt's built-in square marker gutter cleanly with surface_bg
                    mask_rect = QRectF(
                        cb_rect.left() - 12.0,
                        float(cr.top()) - 2.0,
                        (float(cr.left()) - 2.0) - (cb_rect.left() - 12.0),
                        float(cr.height()) + 4.0,
                    )
                    if mask_rect.width() > 0:
                        painter.fillRect(mask_rect, bg_color)
                    _draw_circular_checkbox(
                        painter,
                        cb_rect,
                        marker == QTextBlockFormat.MarkerType.Checked,
                        p,
                    )
                    self._checkbox_hits.append((block.blockNumber(), cb_rect))
                elif _is_divider_block(block):
                    # Mask Qt's built-in <hr> across the entire viewport width (zero stray pixels)
                    y_mid = float(cr.center().y()) + 2.0
                    doc_margin = self.document().documentMargin()
                    left_x = doc_margin
                    right_x = max(left_x + 40.0, float(vp_rect.width()) - doc_margin)
                    painter.fillRect(
                        QRectF(0.0, float(cr.top()) - 3.0, float(vp_rect.width()), float(cr.height()) + 10.0),
                        bg_color,
                    )
                    dash_color = QColor("#353844" if p.name == "dark" else "#D5D8E0")
                    pen = QPen(dash_color, 1.25)
                    pen.setStyle(Qt.PenStyle.CustomDashLine)
                    pen.setDashPattern([4.5, 4.5])
                    painter.setPen(pen)
                    painter.drawLine(QPointF(left_x, y_mid), QPointF(right_x, y_mid))
                elif _is_quote_block(block):
                    # Quiet cyan vertical accent bar on quote blocks
                    bar_x = float(cr.left()) - 12.0
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(p.now_line))
                    painter.drawRoundedRect(
                        QRectF(bar_x, float(cr.top()) + 1.0, 2.5, max(14.0, float(cr.height()) - 2.0)),
                        1.2,
                        1.2,
                    )

            block = block.next()

        # Draw crisp cyan vertical resize guide while dragging a table column/width edge
        if self._resize_guide_x is not None and not self._resize_table_rect.isEmpty():
            gx = self._resize_guide_x
            pen = QPen(QColor(p.now_line), 2.0)
            painter.setPen(pen)
            painter.drawLine(
                QPointF(gx, self._resize_table_rect.top()),
                QPointF(gx, self._resize_table_rect.bottom()),
            )

        painter.end()

    # --- Interactive Circular Checkbox Clicks & Mouse-Drag Table Resizing ---

    def _hit_checkbox_block_number(self, pos: QPointF) -> int | None:
        for block_num, rect in self._checkbox_hits:
            if rect.adjusted(-5.0, -4.0, 5.0, 4.0).contains(pos):
                return block_num
        return None

    def _table_viewport_rect(self, table: QTextTable) -> QRectF:
        doc_rect = self.document().documentLayout().frameBoundingRect(table)
        dx = float(self.horizontalScrollBar().value())
        dy = float(self.verticalScrollBar().value())
        return doc_rect.translated(-dx, -dy)

    def _table_column_percents(self, table: QTextTable) -> list[float]:
        cols = max(1, table.columns())
        constraints = table.format().columnWidthConstraints()
        if len(constraints) == cols and all(
            c.type() == QTextLength.Type.PercentageLength and c.rawValue() > 0 for c in constraints
        ):
            raw = [float(c.rawValue()) for c in constraints]
            total = sum(raw)
            if total > 0:
                return [v * 100.0 / total for v in raw]
        return [100.0 / cols for _ in range(cols)]

    def _hit_table_resize_edge(self, pos: QPointF) -> tuple[QTextTable, int, QRectF] | None:
        """Return (table, divider_index, table_vp_rect) when hovering near a column border or right edge."""
        for frame in self.document().rootFrame().childFrames():
            if not isinstance(frame, QTextTable):
                continue
            trect = self._table_viewport_rect(frame)
            if trect.isEmpty() or not (trect.top() - 4.0 <= pos.y() <= trect.bottom() + 4.0):
                continue
            # Check right outer edge (resizes overall table width)
            if abs(pos.x() - trect.right()) <= 6.0:
                return (frame, -1, trect)
            # Check internal column dividers
            pcts = self._table_column_percents(frame)
            cum = 0.0
            for idx in range(len(pcts) - 1):
                cum += pcts[idx]
                div_x = trect.left() + trect.width() * (cum / 100.0)
                if abs(pos.x() - div_x) <= 5.0:
                    return (frame, idx, trect)
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        if self._resizing_table is not None and self._resize_col_index is not None:
            table = self._resizing_table
            trect = self._resize_table_rect
            if self._resize_col_index == -1:
                # Dragging right outer edge -> resize overall table width %
                content_w = max(120.0, float(self.viewport().width()) - self.document().documentMargin() * 2.0)
                new_px = max(120.0, min(content_w, pos.x() - trect.left()))
                new_pct = max(30.0, min(100.0, round(new_px * 100.0 / content_w, 1)))
                self._resize_guide_x = trect.left() + new_px
                self.set_table_width_percent(table, new_pct, emit_change=False)
            else:
                # Dragging internal divider between col k and col k+1
                idx = self._resize_col_index
                if idx + 1 < len(self._resize_start_widths) and trect.width() > 20.0:
                    delta_pct = (pos.x() - self._resize_start_x) * 100.0 / trect.width()
                    w_left = self._resize_start_widths[idx]
                    w_right = self._resize_start_widths[idx + 1]
                    pair_total = w_left + w_right
                    new_left = max(10.0, min(pair_total - 10.0, w_left + delta_pct))
                    new_right = pair_total - new_left
                    updated = list(self._resize_start_widths)
                    updated[idx] = round(new_left, 1)
                    updated[idx + 1] = round(new_right, 1)
                    cum = sum(updated[: idx + 1])
                    self._resize_guide_x = trect.left() + trect.width() * (cum / 100.0)
                    self.set_table_column_widths(table, updated, emit_change=False)
            self.viewport().update()
            event.accept()
            return

        if self._hit_checkbox_block_number(pos) is not None:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        elif self._hit_table_resize_edge(pos) is not None:
            self.viewport().setCursor(Qt.CursorShape.SplitHCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position()
            block_num = self._hit_checkbox_block_number(pos)
            if block_num is not None:
                self.toggle_checkbox_at_block(block_num)
                event.accept()
                return
            edge_hit = self._hit_table_resize_edge(pos)
            if edge_hit is not None:
                table, col_idx, trect = edge_hit
                self._resizing_table = table
                self._resize_col_index = col_idx
                self._resize_start_x = pos.x()
                self._resize_start_widths = self._table_column_percents(table)
                self._resize_start_table_pct = self.get_table_width_percent(table)
                self._resize_table_rect = trect
                self._resize_guide_x = pos.x()
                self.viewport().setCursor(Qt.CursorShape.SplitHCursor)
                self.viewport().update()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._resizing_table is not None:
            self._resizing_table = None
            self._resize_col_index = None
            self._resize_guide_x = None
            self.viewport().update()
            self.format_state_changed.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def toggle_checkbox_at_block(self, block_number: int) -> bool:
        block = self.document().findBlockByNumber(block_number)
        if not block.isValid() or not _is_checklist_block(block):
            return False

        was_checked = block.blockFormat().marker() == QTextBlockFormat.MarkerType.Checked
        now_checked = not was_checked

        cur = QTextCursor(block)
        cur.beginEditBlock()
        try:
            bf = block.blockFormat()
            bf.setMarker(
                QTextBlockFormat.MarkerType.Checked
                if now_checked
                else QTextBlockFormat.MarkerType.Unchecked
            )
            cur.setBlockFormat(bf)

            # Style the checklist text (muted + strike when checked; clean default when unchecked)
            cur.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cur.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cf = QTextCharFormat()
            cf.setFontStrikeOut(now_checked)
            if now_checked:
                cf.setForeground(QBrush(QColor(self._palette.completed_text)))
            else:
                cf.clearForeground()
            cur.mergeCharFormat(cf)
        finally:
            cur.endEditBlock()

        self.viewport().update()
        self.format_state_changed.emit()
        return True

    # --- Formatting Operations ---

    def _clean_normal_char_format(self) -> QTextCharFormat:
        cf = QTextCharFormat()
        cf.setFontPointSize(11)
        cf.setFontWeight(QFont.Weight.Normal)
        cf.setFontItalic(False)
        cf.setFontUnderline(False)
        cf.setFontStrikeOut(False)
        cf.clearForeground()
        cf.clearBackground()
        return cf

    def apply_block_style(self, style_id: str) -> None:
        spec = next((s for s in BLOCK_STYLES if s[0] == style_id), BLOCK_STYLES[0])
        _, _label, pt_size, weight, top_m, bot_m = spec

        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            # Headings/Quotes shouldn't remain inside checklist/bullet lists
            if style_id in {"h1", "h2", "h3", "quote"} and cur.currentList() is not None:
                cur.currentList().remove(cur.block())

            bf = QTextBlockFormat()
            bf.setAlignment(cur.blockFormat().alignment())
            bf.setTopMargin(top_m)
            bf.setBottomMargin(bot_m)
            bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            if style_id == "h1":
                bf.setHeadingLevel(1)
            elif style_id == "h2":
                bf.setHeadingLevel(2)
            elif style_id == "h3":
                bf.setHeadingLevel(3)
            elif style_id == "quote":
                bf.setLeftMargin(18.0)
                bf.setHeadingLevel(0)
            else:
                bf.setHeadingLevel(0)
                bf.setLeftMargin(0.0)
            bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
            cur.setBlockFormat(bf)

            cf = QTextCharFormat()
            cf.setFontPointSize(pt_size)
            cf.setFontWeight(weight)
            cf.setFontItalic(style_id == "quote")
            if style_id == "quote":
                cf.setForeground(QBrush(QColor(self._palette.text_secondary)))
            else:
                cf.clearForeground()

            # Apply to entire current block if no selection, or to selected blocks
            if not cur.hasSelection():
                sel = QTextCursor(cur.block())
                sel.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                sel.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                sel.mergeCharFormat(cf)
                cur.setBlockCharFormat(cf)
                cur.setCharFormat(cf)
            else:
                cur.mergeCharFormat(cf)
        finally:
            cur.endEditBlock()

        self.setTextCursor(cur)
        self.setFocus()
        self.format_state_changed.emit()

    def current_block_style_id(self) -> str:
        block = self.textCursor().block()
        level = block.blockFormat().headingLevel()
        if level == 1:
            return "h1"
        if level == 2:
            return "h2"
        if level == 3:
            return "h3"
        if _is_quote_block(block):
            return "quote"
        return "normal"

    def toggle_bold(self) -> None:
        cur = self.textCursor()
        is_bold = cur.charFormat().fontWeight() >= QFont.Weight.DemiBold
        cf = QTextCharFormat()
        cf.setFontWeight(QFont.Weight.Normal if is_bold else QFont.Weight.Bold)
        self._merge_inline_format(cf)

    def toggle_italic(self) -> None:
        cur = self.textCursor()
        cf = QTextCharFormat()
        cf.setFontItalic(not cur.charFormat().fontItalic())
        self._merge_inline_format(cf)

    def toggle_underline(self) -> None:
        cur = self.textCursor()
        cf = QTextCharFormat()
        cf.setFontUnderline(not cur.charFormat().fontUnderline())
        self._merge_inline_format(cf)

    def toggle_strikethrough(self) -> None:
        cur = self.textCursor()
        cf = QTextCharFormat()
        cf.setFontStrikeOut(not cur.charFormat().fontStrikeOut())
        self._merge_inline_format(cf)

    def toggle_inline_code(self) -> None:
        cur = self.textCursor()
        is_mono = cur.charFormat().fontFixedPitch()
        cf = QTextCharFormat()
        if is_mono:
            cf.setFontFixedPitch(False)
            cf.setFontFamilies(["Inter", "Segoe UI", "Cantarell", "Noto Sans"])
            cf.clearBackground()
            cf.clearForeground()
        else:
            cf.setFontFixedPitch(True)
            cf.setFontFamilies(["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"])
            cf.setBackground(QBrush(QColor(self._palette.surface_alt_bg)))
            cf.setForeground(QBrush(QColor(self._palette.now_line)))
        self._merge_inline_format(cf)

    def set_font_size(self, point_size: int) -> None:
        cf = QTextCharFormat()
        cf.setFontPointSize(float(point_size))
        self._merge_inline_format(cf)

    def set_text_color(self, color_hex: str | None) -> None:
        cf = QTextCharFormat()
        if color_hex:
            cf.setForeground(QBrush(QColor(color_hex)))
        else:
            cf.clearForeground()
        self._merge_inline_format(cf)

    def set_highlight_color(self, color_hex: str | None) -> None:
        cf = QTextCharFormat()
        if color_hex:
            cf.setBackground(QBrush(QColor(color_hex)))
        else:
            cf.clearBackground()
        self._merge_inline_format(cf)

    def _merge_inline_format(self, cf: QTextCharFormat) -> None:
        cur = self.textCursor()
        if not cur.hasSelection():
            cur.mergeCharFormat(cf)
            self.mergeCurrentCharFormat(cf)
        else:
            cur.mergeCharFormat(cf)
        self.setFocus()
        self.format_state_changed.emit()

    def set_line_alignment(self, flag: Qt.AlignmentFlag) -> None:
        self.setAlignment(flag)
        self.viewport().update()
        self.setFocus()
        self.format_state_changed.emit()

    def clear_formatting(self) -> None:
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            if cur.currentList() is not None:
                cur.currentList().remove(cur.block())
            bf = QTextBlockFormat()
            bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cur.setBlockFormat(bf)
            clean = self._clean_normal_char_format()
            if cur.hasSelection():
                cur.setCharFormat(clean)
            else:
                sel = QTextCursor(cur.block())
                sel.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                sel.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
                sel.setCharFormat(clean)
                cur.setCharFormat(clean)
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.setFocus()
        self.format_state_changed.emit()

    def toggle_checklist(self) -> None:
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            block = cur.block()
            if _is_checklist_block(block):
                if cur.currentList() is not None:
                    cur.currentList().remove(block)
                bf = QTextBlockFormat()
                bf.setTopMargin(2.0)
                bf.setBottomMargin(4.0)
                bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                cur.setBlockFormat(bf)
                # Remove strikeout if it was checked
                sel = QTextCursor(block)
                sel.select(QTextCursor.SelectionType.BlockUnderCursor)
                cf = QTextCharFormat()
                cf.setFontStrikeOut(False)
                cf.clearForeground()
                sel.mergeCharFormat(cf)
            else:
                lf = QTextListFormat()
                lf.setStyle(QTextListFormat.Style.ListDisc)
                lf.setIndent(1)
                cur.createList(lf)
                bf = cur.blockFormat()
                bf.setHeadingLevel(0)
                bf.setTopMargin(3.0)
                bf.setBottomMargin(3.0)
                bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                bf.setMarker(QTextBlockFormat.MarkerType.Unchecked)
                cur.setBlockFormat(bf)
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.viewport().update()
        self.setFocus()
        self.format_state_changed.emit()

    def toggle_list(self, style: QTextListFormat.Style) -> None:
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            current_list = cur.currentList()
            if (
                current_list is not None
                and current_list.format().style() == style
                and not _is_checklist_block(cur.block())
            ):
                current_list.remove(cur.block())
                bf = QTextBlockFormat()
                bf.setTopMargin(2.0)
                bf.setBottomMargin(4.0)
                cur.setBlockFormat(bf)
            else:
                lf = QTextListFormat()
                lf.setStyle(style)
                lf.setIndent(1)
                cur.createList(lf)
                bf = cur.blockFormat()
                bf.setHeadingLevel(0)
                bf.setTopMargin(2.0)
                bf.setBottomMargin(3.0)
                bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                cur.setBlockFormat(bf)
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.setFocus()
        self.format_state_changed.emit()

    def insert_divider(self) -> None:
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            if cur.block().text().strip():
                cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                cur.insertBlock()
            if cur.currentList() is not None:
                cur.currentList().remove(cur.block())

            hr_bf = QTextBlockFormat()
            hr_bf.setTopMargin(10.0)
            hr_bf.setBottomMargin(10.0)
            hr_bf.setProperty(
                QTextBlockFormat.Property.BlockTrailingHorizontalRulerWidth,
                QTextLength(QTextLength.Type.PercentageLength, 100.0),
            )
            cur.setBlockFormat(hr_bf)

            # Immediately insert a clean Normal paragraph below so the next line does not inherit HR
            next_bf = QTextBlockFormat()
            next_bf.setTopMargin(4.0)
            next_bf.setBottomMargin(4.0)
            next_bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cur.insertBlock(next_bf, self._clean_normal_char_format())
        finally:
            cur.endEditBlock()
        self.setTextCursor(cur)
        self.viewport().update()
        self.setFocus()
        self.format_state_changed.emit()

    def insert_styled_table(
        self,
        rows: int = 3,
        cols: int = 2,
        *,
        design: str = "minimal",
        width_percent: float = 100.0,
        cell_padding: float = 8.0,
    ) -> QTextTable:
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            if cur.currentList() is not None:
                cur.currentList().remove(cur.block())
            if cur.block().text().strip():
                cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                cur.insertBlock(QTextBlockFormat(), self._clean_normal_char_format())

            tfmt = QTextTableFormat()
            tfmt.setCellPadding(cell_padding)
            tfmt.setCellSpacing(0.0)
            tfmt.setTopMargin(8.0)
            tfmt.setBottomMargin(10.0)
            eff_w = min(96.0, max(30.0, float(width_percent)))
            tfmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, eff_w))
            col_pct = eff_w / max(1, cols)
            tfmt.setColumnWidthConstraints(
                [QTextLength(QTextLength.Type.PercentageLength, col_pct) for _ in range(cols)]
            )

            table = cur.insertTable(rows, cols, tfmt)

            header_char_fmt = QTextCharFormat()
            header_char_fmt.setFontWeight(QFont.Weight.DemiBold)
            header_char_fmt.setFontPointSize(10.5)
            for c in range(cols):
                ccur = table.cellAt(0, c).firstCursorPosition()
                ccur.setCharFormat(header_char_fmt)

            self._apply_table_design_colors(table, design)

            first_cur = table.cellAt(0, 0).firstCursorPosition()
            first_cur.setCharFormat(header_char_fmt)
            self.setTextCursor(first_cur)
        finally:
            cur.endEditBlock()

        self.setFocus()
        self.format_state_changed.emit()
        return table

    # --- Table Design, Width, Density & Structure Controls ---

    def current_table(self) -> QTextTable | None:
        return self.textCursor().currentTable()

    def detect_table_design(self, table: QTextTable) -> str:
        tfmt = table.format()
        if tfmt.border() <= 0.05:
            return "borderless"
        hdr_hex = ""
        if table.rows() > 0 and table.columns() > 0:
            bg = table.cellAt(0, 0).format().toTableCellFormat().background()
            if bg.style() != Qt.BrushStyle.NoBrush:
                hdr_hex = bg.color().name().lower()
        border_hex = tfmt.borderBrush().color().name().lower()
        body_striped = False
        if table.rows() >= 3 and table.columns() > 0:
            bg2 = table.cellAt(2, 0).format().toTableCellFormat().background()
            if bg2.style() != Qt.BrushStyle.NoBrush:
                body_striped = bg2.color().name().lower() in {"#14161b", "#f8f9fb"}

        for did, _lbl, dh, lh, _ds, _ls, db, lb, bpx in TABLE_DESIGNS:
            if bpx == 0.0:
                continue
            if did in {"cyan", "indigo", "emerald"} and (
                hdr_hex in {dh.lower(), lh.lower()} or border_hex in {db.lower(), lb.lower()}
            ):
                return did
        if body_striped:
            return "striped"
        return "minimal"

    def _apply_table_design_colors(
        self,
        table: QTextTable,
        design_id: str,
        known_bgs: set[str] | None = None,
    ) -> None:
        spec = next((d for d in TABLE_DESIGNS if d[0] == design_id), TABLE_DESIGNS[0])
        _did, _lbl, dh, lh, ds, ls, db, lb, border_px = spec
        is_dark = self._palette.name == "dark"
        hdr_hex = dh if is_dark else lh
        stripe_hex = ds if is_dark else ls
        border_hex = db if is_dark else lb

        tfmt = table.format()
        tfmt.setBorder(border_px)
        tfmt.setBorderStyle(
            QTextTableFormat.BorderStyle.BorderStyle_Solid
            if border_px > 0
            else QTextTableFormat.BorderStyle.BorderStyle_None
        )
        tfmt.setBorderBrush(QBrush(QColor(border_hex)))
        table.setFormat(tfmt)

        clear_set = known_bgs or {
            c.lower()
            for _id, _l, d_h, l_h, d_s, l_s, _d_b, _l_b, _bw in TABLE_DESIGNS
            for c in (d_h, l_h, d_s, l_s)
            if c is not None
        }

        for r in range(table.rows()):
            for c in range(table.columns()):
                cell = table.cellAt(r, c)
                cfmt = cell.format().toTableCellFormat()
                if r == 0:
                    cfmt.setBackground(QBrush(QColor(hdr_hex)))
                elif stripe_hex is not None and r % 2 == 0:
                    cfmt.setBackground(QBrush(QColor(stripe_hex)))
                else:
                    cfmt.clearBackground()
                cell.setFormat(cfmt)

                # Clear any theme-baked block/span background inside cells from previous renders
                cell_start = cell.firstCursorPosition().position()
                cell_end = cell.lastCursorPosition().position()
                block = cell.firstCursorPosition().block()
                end_block = cell.lastCursorPosition().block()
                while block.isValid():
                    bcur = QTextCursor(block)
                    bf = block.blockFormat()
                    if (
                        bf.background().style() != Qt.BrushStyle.NoBrush
                        and bf.background().color().name().lower() in clear_set
                    ):
                        bf.clearBackground()
                        bcur.setBlockFormat(bf)
                    it = block.begin()
                    while not it.atEnd():
                        frag = it.fragment()
                        if frag.isValid():
                            fcf = frag.charFormat()
                            if (
                                fcf.background().style() != Qt.BrushStyle.NoBrush
                                and fcf.background().color().name().lower() in clear_set
                            ):
                                fcur = QTextCursor(self.document())
                                fcur.setPosition(frag.position())
                                fcur.setPosition(frag.position() + frag.length(), QTextCursor.MoveMode.KeepAnchor)
                                updated_cf = QTextCharFormat(fcf)
                                updated_cf.clearBackground()
                                fcur.setCharFormat(updated_cf)
                        it += 1
                    if block == end_block:
                        break
                    block = block.next()
                if r == 0 and cell_end >= cell_start:
                    ccur = QTextCursor(self.document())
                    ccur.setPosition(cell_start)
                    ccur.setPosition(cell_end, QTextCursor.MoveMode.KeepAnchor)
                    bold_cf = QTextCharFormat()
                    bold_cf.setFontWeight(QFont.Weight.DemiBold)
                    ccur.mergeCharFormat(bold_cf)

    def apply_table_design(self, design_id: str, table: QTextTable | None = None) -> None:
        target = table or self.current_table()
        if target is None:
            return
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            self._apply_table_design_colors(target, design_id)
        finally:
            cur.endEditBlock()
        self.viewport().update()
        self.setFocus()
        self.format_state_changed.emit()

    def get_table_width_percent(self, table: QTextTable) -> float:
        w = table.format().width()
        if w.type() == QTextLength.Type.PercentageLength and w.rawValue() > 0:
            raw = float(w.rawValue())
            return 100.0 if raw >= 95.0 else raw
        return 100.0

    def set_table_width_percent(
        self,
        table: QTextTable | None,
        percent: float,
        *,
        emit_change: bool = True,
    ) -> None:
        target = table or self.current_table()
        if target is None:
            return
        pct = max(30.0, min(100.0, float(percent)))
        eff_w = min(96.0, pct)
        rel_cols = self._table_column_percents(target)
        tfmt = target.format()
        tfmt.setWidth(QTextLength(QTextLength.Type.PercentageLength, eff_w))
        tfmt.setColumnWidthConstraints(
            [QTextLength(QTextLength.Type.PercentageLength, eff_w * c / 100.0) for c in rel_cols]
        )
        target.setFormat(tfmt)
        if emit_change:
            self.setFocus()
            self.format_state_changed.emit()

    def set_table_column_widths(
        self,
        table: QTextTable | None,
        percents: list[float],
        *,
        emit_change: bool = True,
    ) -> None:
        target = table or self.current_table()
        if target is None or len(percents) != target.columns():
            return
        total = sum(percents)
        if total <= 0:
            return
        eff_w = min(96.0, self.get_table_width_percent(target))
        norm = [eff_w * p / total for p in percents]
        tfmt = target.format()
        tfmt.setColumnWidthConstraints(
            [QTextLength(QTextLength.Type.PercentageLength, v) for v in norm]
        )
        target.setFormat(tfmt)
        if emit_change:
            self.setFocus()
            self.format_state_changed.emit()

    def equalize_table_columns(self, table: QTextTable | None = None) -> None:
        target = table or self.current_table()
        if target is None:
            return
        cols = max(1, target.columns())
        self.set_table_column_widths(target, [100.0 / cols for _ in range(cols)])

    def get_table_density(self, table: QTextTable) -> float:
        return float(table.format().cellPadding())

    def set_table_density(self, padding_px: float, table: QTextTable | None = None) -> None:
        target = table or self.current_table()
        if target is None:
            return
        tfmt = target.format()
        tfmt.setCellPadding(max(2.0, min(20.0, float(padding_px))))
        target.setFormat(tfmt)
        self.setFocus()
        self.format_state_changed.emit()

    def set_current_cell_shading(self, color_hex: str | None) -> None:
        cur = self.textCursor()
        table = cur.currentTable()
        if table is None:
            return
        cur.beginEditBlock()
        try:
            cell = table.cellAt(cur)
            cfmt = cell.format().toTableCellFormat()
            if color_hex:
                cfmt.setBackground(QBrush(QColor(color_hex)))
            else:
                cfmt.clearBackground()
            cell.setFormat(cfmt)
        finally:
            cur.endEditBlock()
        self.setFocus()
        self.format_state_changed.emit()

    def add_table_row(self, *, above: bool = False) -> None:
        cur = self.textCursor()
        table = cur.currentTable()
        if table is None:
            return
        design = self.detect_table_design(table)
        row = table.cellAt(cur).row()
        cur.beginEditBlock()
        try:
            table.insertRows(row if above else row + 1, 1)
            self._apply_table_design_colors(table, design)
        finally:
            cur.endEditBlock()
        self.setFocus()
        self.format_state_changed.emit()

    def delete_table_row(self) -> None:
        cur = self.textCursor()
        table = cur.currentTable()
        if table is None or table.rows() <= 1:
            return
        design = self.detect_table_design(table)
        row = table.cellAt(cur).row()
        cur.beginEditBlock()
        try:
            table.removeRows(row, 1)
            self._apply_table_design_colors(table, design)
        finally:
            cur.endEditBlock()
        self.setFocus()
        self.format_state_changed.emit()

    def add_table_column(self, *, left: bool = False) -> None:
        cur = self.textCursor()
        table = cur.currentTable()
        if table is None:
            return
        design = self.detect_table_design(table)
        col = table.cellAt(cur).column()
        cur.beginEditBlock()
        try:
            table.insertColumns(col if left else col + 1, 1)
            cols = table.columns()
            self.set_table_column_widths(table, [100.0 / cols for _ in range(cols)], emit_change=False)
            self._apply_table_design_colors(table, design)
        finally:
            cur.endEditBlock()
        self.setFocus()
        self.format_state_changed.emit()

    def delete_table_column(self) -> None:
        cur = self.textCursor()
        table = cur.currentTable()
        if table is None or table.columns() <= 1:
            return
        design = self.detect_table_design(table)
        col = table.cellAt(cur).column()
        cur.beginEditBlock()
        try:
            table.removeColumns(col, 1)
            cols = table.columns()
            self.set_table_column_widths(table, [100.0 / cols for _ in range(cols)], emit_change=False)
            self._apply_table_design_colors(table, design)
        finally:
            cur.endEditBlock()
        self.setFocus()
        self.format_state_changed.emit()

    # --- Smart Word/Notion & Live Markdown Keyboard / Paste Behavior ---

    def _insert_inline_spans(
        self,
        cur: QTextCursor,
        spans: list[InlineSpan],
        base_cf: QTextCharFormat,
    ) -> None:
        p = self._palette
        for span in spans:
            cf = QTextCharFormat(base_cf)
            if span.bold:
                cf.setFontWeight(QFont.Weight.Bold)
            if span.italic:
                cf.setFontItalic(True)
            if span.strike:
                cf.setFontStrikeOut(True)
            if span.code:
                cf.setFontFixedPitch(True)
                cf.setFontFamilies(["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"])
                cf.setBackground(QBrush(QColor(p.surface_alt_bg)))
                cf.setForeground(QBrush(QColor(p.now_line)))
            cur.insertText(span.text, cf)

    def insert_markdown(self, markdown_text: str) -> None:
        """Convert Markdown text into native styled rich blocks, circular checkboxes, dividers, and tables."""
        blocks = parse_markdown(markdown_text)
        if not blocks:
            return

        p = self._palette
        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            if cur.hasSelection():
                cur.removeSelectedText()

            # Reuse current block if it is empty; otherwise start on a new block
            first_reuse = not cur.block().text().strip() and cur.currentTable() is None
            active_list = None
            active_list_kind: str | None = None

            for idx, blk in enumerate(blocks):
                if blk.kind == "table" and blk.table_rows:
                    active_list = None
                    active_list_kind = None
                    if not (idx == 0 and first_reuse):
                        cur.insertBlock(QTextBlockFormat(), self._clean_normal_char_format())
                    self.setTextCursor(cur)
                    rows = len(blk.table_rows)
                    cols = max(len(r) for r in blk.table_rows)
                    table = self.insert_styled_table(rows, cols)
                    for r_idx, row_cells in enumerate(blk.table_rows):
                        for c_idx, cell_spans in enumerate(row_cells):
                            if c_idx >= cols:
                                break
                            cell = table.cellAt(r_idx, c_idx)
                            ccur = cell.firstCursorPosition()
                            base = QTextCharFormat()
                            base.setFontPointSize(10.5)
                            if r_idx == 0:
                                base.setFontWeight(QFont.Weight.DemiBold)
                            self._insert_inline_spans(ccur, cell_spans, base)
                    # Move cursor cleanly after the table for any following blocks
                    cur = table.lastCursorPosition()
                    cur.movePosition(QTextCursor.MoveOperation.NextBlock)
                    if cur.currentTable() is not None:
                        cur = QTextCursor(self.document().lastBlock())
                        cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                    first_reuse = False
                    continue

                if blk.kind == "divider":
                    active_list = None
                    active_list_kind = None
                    if not (idx == 0 and first_reuse):
                        cur.insertBlock(QTextBlockFormat(), self._clean_normal_char_format())
                    if cur.currentList() is not None:
                        cur.currentList().remove(cur.block())
                    hr_bf = QTextBlockFormat()
                    hr_bf.setTopMargin(10.0)
                    hr_bf.setBottomMargin(10.0)
                    hr_bf.setProperty(
                        QTextBlockFormat.Property.BlockTrailingHorizontalRulerWidth,
                        QTextLength(QTextLength.Type.PercentageLength, 100.0),
                    )
                    cur.setBlockFormat(hr_bf)
                    # Always leave a fresh normal paragraph after a trailing divider
                    if idx == len(blocks) - 1:
                        next_bf = QTextBlockFormat()
                        next_bf.setTopMargin(4.0)
                        next_bf.setBottomMargin(4.0)
                        next_bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                        cur.insertBlock(next_bf, self._clean_normal_char_format())
                    first_reuse = False
                    continue

                is_list_kind = blk.kind in {"checklist", "bullet", "numbered"}
                if not (idx == 0 and first_reuse):
                    cur.insertBlock(QTextBlockFormat(), self._clean_normal_char_format())
                first_reuse = False

                if is_list_kind:
                    if active_list is None or active_list_kind != blk.kind:
                        lf = QTextListFormat()
                        lf.setStyle(
                            QTextListFormat.Style.ListDecimal
                            if blk.kind == "numbered"
                            else QTextListFormat.Style.ListDisc
                        )
                        lf.setIndent(1)
                        active_list = cur.createList(lf)
                        active_list_kind = blk.kind
                    else:
                        active_list.add(cur.block())

                    bf = cur.blockFormat()
                    bf.setHeadingLevel(0)
                    bf.setTopMargin(3.0 if blk.kind == "checklist" else 2.0)
                    bf.setBottomMargin(3.0)
                    bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                    if blk.kind == "checklist":
                        bf.setMarker(
                            QTextBlockFormat.MarkerType.Checked
                            if blk.checked
                            else QTextBlockFormat.MarkerType.Unchecked
                        )
                    else:
                        bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                    cur.setBlockFormat(bf)

                    base_cf = self._clean_normal_char_format()
                    if blk.kind == "checklist" and blk.checked:
                        base_cf.setFontStrikeOut(True)
                        base_cf.setForeground(QBrush(QColor(p.completed_text)))
                    self._insert_inline_spans(cur, blk.spans, base_cf)
                    continue

                # Non-list block: heading, quote, or paragraph
                active_list = None
                active_list_kind = None
                if cur.currentList() is not None:
                    cur.currentList().remove(cur.block())

                if blk.kind == "heading":
                    style_id = f"h{max(1, min(3, blk.level))}"
                    spec = next((s for s in BLOCK_STYLES if s[0] == style_id), BLOCK_STYLES[1])
                    _, _lbl, pt_size, weight, top_m, bot_m = spec
                    bf = QTextBlockFormat()
                    bf.setHeadingLevel(max(1, min(3, blk.level)))
                    bf.setTopMargin(top_m)
                    bf.setBottomMargin(bot_m)
                    bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                    cur.setBlockFormat(bf)
                    base_cf = self._clean_normal_char_format()
                    base_cf.setFontPointSize(pt_size)
                    base_cf.setFontWeight(weight)
                    self._insert_inline_spans(cur, blk.spans, base_cf)
                elif blk.kind == "quote":
                    bf = QTextBlockFormat()
                    bf.setLeftMargin(18.0)
                    bf.setTopMargin(6.0)
                    bf.setBottomMargin(6.0)
                    bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                    cur.setBlockFormat(bf)
                    base_cf = self._clean_normal_char_format()
                    base_cf.setFontItalic(True)
                    base_cf.setForeground(QBrush(QColor(p.text_secondary)))
                    self._insert_inline_spans(cur, blk.spans, base_cf)
                else:
                    bf = QTextBlockFormat()
                    bf.setTopMargin(2.0)
                    bf.setBottomMargin(4.0)
                    bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                    cur.setBlockFormat(bf)
                    base_cf = self._clean_normal_char_format()
                    self._insert_inline_spans(cur, blk.spans, base_cf)

            # Reset typing format to clean normal after paste
            cur.setCharFormat(self._clean_normal_char_format())
            self.setTextCursor(cur)
            self.setCurrentCharFormat(self._clean_normal_char_format())
        finally:
            cur.endEditBlock()

        self.viewport().update()
        self.format_state_changed.emit()

    def insert_image(self, image: QImage, *, max_width: int = MAX_EMBED_IMAGE_WIDTH) -> bool:
        """Auto-fit and embed a QImage inline as a self-contained data URI (survives DB reload & PDF export)."""
        if image.isNull() or image.width() <= 0 or image.height() <= 0:
            return False

        scaled = image
        if scaled.width() > max_width:
            scaled = scaled.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)

        # Use PNG for screenshots/transparency; use compact high-quality JPEG for large opaque photos
        use_jpeg = (not scaled.hasAlphaChannel()) and (scaled.width() * scaled.height() > 220_000)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        if use_jpeg and scaled.save(buf, "JPEG", 88):
            mime = "image/jpeg"
        else:
            buf.buffer().clear()
            buf.seek(0)
            if not scaled.save(buf, "PNG"):
                return False
            mime = "image/png"

        b64 = base64.b64encode(bytes(buf.data())).decode("ascii")
        uri = f"data:{mime};base64,{b64}"
        w, h = scaled.width(), scaled.height()

        cur = self.textCursor()
        cur.beginEditBlock()
        try:
            if cur.hasSelection():
                cur.removeSelectedText()
            if _is_divider_block(cur.block()):
                next_bf = QTextBlockFormat()
                next_bf.setTopMargin(4.0)
                next_bf.setBottomMargin(4.0)
                next_bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
                cur.insertBlock(next_bf, self._clean_normal_char_format())
            cur.insertHtml(f'<img src="{uri}" width="{w}" height="{h}" />')
        finally:
            cur.endEditBlock()

        self.setTextCursor(cur)
        self.viewport().update()
        self.format_state_changed.emit()
        return True

    def insert_image_file(self, path: Path | str) -> bool:
        img = QImage(str(path))
        if img.isNull():
            return False
        return self.insert_image(img)

    def canInsertFromMimeData(self, source: QMimeData) -> bool:
        if source.hasImage():
            return True
        if source.hasUrls():
            for url in source.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in (_IMAGE_FILE_EXTS | _MD_FILE_EXTS):
                    return True
        return super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Handle pasted screenshots, dropped image/.md files, Markdown auto-conversion, and theme healing."""
        if source.hasImage():
            img_data = source.imageData()
            img = img_data if isinstance(img_data, QImage) else QImage(img_data)
            if not img.isNull():
                self.insert_image(img)
                return

        if source.hasUrls():
            image_paths = [
                Path(u.toLocalFile())
                for u in source.urls()
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in _IMAGE_FILE_EXTS
            ]
            if image_paths:
                for p in image_paths:
                    self.insert_image_file(p)
                return
            md_paths = [
                Path(u.toLocalFile())
                for u in source.urls()
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in _MD_FILE_EXTS
            ]
            if md_paths:
                for mp in md_paths:
                    try:
                        self.insert_markdown(mp.read_text(encoding="utf-8-sig", errors="replace"))
                    except OSError:
                        continue
                return

        if source.hasText():
            text = source.text()
            if (not source.hasHtml() or looks_like_markdown(text)) and looks_like_markdown(text):
                self.insert_markdown(text)
                return
        super().insertFromMimeData(source)
        self._restyle_theme_sensitive_elements()

    def _try_inline_markdown_shortcut(self, typed_char: str) -> bool:
        """Convert **bold**, __bold__, *italic*, _italic_, ~~strike~~, and `code` live on closing delimiter."""
        if typed_char not in {"*", "_", "~", "`"}:
            return False
        cur = self.textCursor()
        if cur.hasSelection():
            return False

        before = cur.block().text()[: cur.positionInBlock()] + typed_char
        match = None
        kind = ""

        if typed_char == "*":
            m = re.search(r"\*\*([^*\n]+)\*\*$", before)
            if m:
                match = m
                kind = "bold"
            else:
                m = re.search(r"(?<!\*)\*([^*\s](?:[^*\n]*?[^*\s])?)\*$", before)
                if m:
                    match = m
                    kind = "italic"
        elif typed_char == "_":
            m = re.search(r"__([^_\n]+)__$", before)
            if m:
                match = m
                kind = "bold"
            else:
                m = re.search(r"(?<!\w)_([^_\s](?:[^_\n]*?[^_\s])?)_$", before)
                if m:
                    match = m
                    kind = "italic"
        elif typed_char == "~":
            m = re.search(r"~~([^~\n]+)~~$", before)
            if m:
                match = m
                kind = "strike"
        elif typed_char == "`":
            m = re.search(r"`([^`\n]+)`$", before)
            if m:
                match = m
                kind = "code"

        if match is None:
            return False

        inner_text = match.group(1)
        # Length to delete from the document (excluding the not-yet-inserted typed_char)
        chars_to_replace = len(match.group(0)) - 1
        base_cf = QTextCharFormat(cur.charFormat())
        styled_cf = QTextCharFormat(base_cf)

        if kind == "bold":
            styled_cf.setFontWeight(QFont.Weight.Bold)
        elif kind == "italic":
            styled_cf.setFontItalic(True)
        elif kind == "strike":
            styled_cf.setFontStrikeOut(True)
        elif kind == "code":
            styled_cf.setFontFixedPitch(True)
            styled_cf.setFontFamilies(["JetBrains Mono", "Cascadia Code", "Consolas", "monospace"])
            styled_cf.setBackground(QBrush(QColor(self._palette.surface_alt_bg)))
            styled_cf.setForeground(QBrush(QColor(self._palette.now_line)))

        cur.beginEditBlock()
        try:
            cur.movePosition(
                QTextCursor.MoveOperation.Left,
                QTextCursor.MoveMode.KeepAnchor,
                chars_to_replace,
            )
            cur.removeSelectedText()
            cur.insertText(inner_text, styled_cf)
            # Reset typing char format right after the converted span so following text is normal
            reset_cf = QTextCharFormat(base_cf)
            if kind == "bold":
                reset_cf.setFontWeight(QFont.Weight.Normal)
            elif kind == "italic":
                reset_cf.setFontItalic(False)
            elif kind == "strike":
                reset_cf.setFontStrikeOut(False)
            elif kind == "code":
                reset_cf.setFontFixedPitch(False)
                reset_cf.setFontFamilies(["Inter", "Segoe UI", "Cantarell", "Noto Sans"])
                reset_cf.clearBackground()
                reset_cf.clearForeground()
            cur.setCharFormat(reset_cf)
        finally:
            cur.endEditBlock()

        self.setTextCursor(cur)
        self.setCurrentCharFormat(reset_cf)
        self.format_state_changed.emit()
        return True

    def _try_markdown_shortcut_on_space(self) -> bool:
        cur = self.textCursor()
        if cur.hasSelection() or cur.currentTable() is not None:
            return False
        block = cur.block()
        prefix = block.text()[: cur.positionInBlock()]
        is_numbered = bool(re.match(r"^\d+[.)]$", prefix))
        if (
            not is_numbered
            and prefix
            not in {
                "#",
                "##",
                "###",
                "[]",
                "[ ]",
                "- [ ]",
                "* [ ]",
                "+ [ ]",
                "[x]",
                "[X]",
                "- [x]",
                "- [X]",
                "* [x]",
                "* [X]",
                "+ [x]",
                "+ [X]",
                "-",
                "*",
                "+",
                ">",
            }
        ):
            return False

        cur.beginEditBlock()
        try:
            cur.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cur.removeSelectedText()
            self.setTextCursor(cur)
            if prefix == "#":
                self.apply_block_style("h1")
            elif prefix == "##":
                self.apply_block_style("h2")
            elif prefix == "###":
                self.apply_block_style("h3")
            elif prefix in {"[]", "[ ]", "- [ ]", "* [ ]", "+ [ ]"}:
                self.toggle_checklist()
            elif prefix in {"[x]", "[X]", "- [x]", "- [X]", "* [x]", "* [X]", "+ [x]", "+ [X]"}:
                self.toggle_checklist()
                bnum = self.textCursor().block().blockNumber()
                self.toggle_checkbox_at_block(bnum)
                checked_cf = self._clean_normal_char_format()
                checked_cf.setFontStrikeOut(True)
                checked_cf.setForeground(QBrush(QColor(self._palette.completed_text)))
                self.setCurrentCharFormat(checked_cf)
            elif prefix in {"-", "*", "+"}:
                self.toggle_list(QTextListFormat.Style.ListDisc)
            elif is_numbered:
                self.toggle_list(QTextListFormat.Style.ListDecimal)
            elif prefix == ">":
                self.apply_block_style("quote")
        finally:
            cur.endEditBlock()
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()

        if key == Qt.Key.Key_Escape and mods == Qt.KeyboardModifier.NoModifier:
            self.escape_pressed.emit()
            event.accept()
            return

        # Rich formatting shortcuts inside editor
        if mods == Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_B:
                self.toggle_bold()
                event.accept()
                return
            if key == Qt.Key.Key_I:
                self.toggle_italic()
                event.accept()
                return
            if key == Qt.Key.Key_U:
                self.toggle_underline()
                event.accept()
                return
            if key == Qt.Key.Key_L:
                self.set_line_alignment(Qt.AlignmentFlag.AlignLeft)
                event.accept()
                return
            if key == Qt.Key.Key_E:
                self.set_line_alignment(Qt.AlignmentFlag.AlignHCenter)
                event.accept()
                return
            if key == Qt.Key.Key_R:
                self.set_line_alignment(Qt.AlignmentFlag.AlignRight)
                event.accept()
                return
            if key == Qt.Key.Key_Z:
                self.undo()
                event.accept()
                return
            if key == Qt.Key.Key_Y:
                self.redo()
                event.accept()
                return
        elif mods == (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            if key == Qt.Key.Key_X:
                self.toggle_strikethrough()
                event.accept()
                return
            if key == Qt.Key.Key_Z:
                self.redo()
                event.accept()
                return
            if key == Qt.Key.Key_7:
                self.toggle_list(QTextListFormat.Style.ListDecimal)
                event.accept()
                return
            if key == Qt.Key.Key_8:
                self.toggle_list(QTextListFormat.Style.ListDisc)
                event.accept()
                return
            if key == Qt.Key.Key_9:
                self.toggle_checklist()
                event.accept()
                return

        # Markdown-like live auto-formatting on Space
        if key == Qt.Key.Key_Space and mods == Qt.KeyboardModifier.NoModifier:
            if self._try_markdown_shortcut_on_space():
                event.accept()
                return

        # Live inline Markdown auto-conversion (**bold**, *italic*, ~~strike~~, `code`)
        typed = event.text()
        if typed in {"*", "_", "~", "`"} and not (mods & Qt.KeyboardModifier.ControlModifier):
            if self._try_inline_markdown_shortcut(typed):
                event.accept()
                return

        # Smart Enter behavior: ---/*** /___ divider, exit empty list, reset checked/heading style
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and mods == Qt.KeyboardModifier.NoModifier:
            cur = self.textCursor()
            block = cur.block()
            text = block.text()

            # Typing "---" / "***" / "___" + Enter creates a crisp dashed divider
            if text.strip() in {"---", "***", "___"} and cur.currentTable() is None:
                cur.beginEditBlock()
                cur.select(QTextCursor.SelectionType.BlockUnderCursor)
                cur.removeSelectedText()
                self.setTextCursor(cur)
                self.insert_divider()
                cur.endEditBlock()
                event.accept()
                return

            # Pressing Enter on an empty list/checklist item exits the list cleanly
            if cur.currentList() is not None and not text.strip():
                cur.beginEditBlock()
                cur.currentList().remove(block)
                bf = QTextBlockFormat()
                bf.setTopMargin(2.0)
                bf.setBottomMargin(4.0)
                bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                cur.setBlockFormat(bf)
                cur.setCharFormat(self._clean_normal_char_format())
                cur.endEditBlock()
                self.setTextCursor(cur)
                self.viewport().update()
                event.accept()
                return

            # Pressing Enter at end of a checklist item creates a fresh UNCHECKED item
            if _is_checklist_block(block):
                super().keyPressEvent(event)
                ncur = self.textCursor()
                nbf = ncur.blockFormat()
                nbf.setMarker(QTextBlockFormat.MarkerType.Unchecked)
                ncur.setBlockFormat(nbf)
                clean = self._clean_normal_char_format()
                ncur.setCharFormat(clean)
                self.setTextCursor(ncur)
                self.setCurrentCharFormat(clean)
                self.viewport().update()
                return

            # Pressing Enter at end of a heading drops to Normal paragraph automatically
            if block.blockFormat().headingLevel() > 0 and cur.atBlockEnd():
                cur.beginEditBlock()
                nbf = QTextBlockFormat()
                nbf.setTopMargin(2.0)
                nbf.setBottomMargin(4.0)
                nbf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                cur.insertBlock(nbf, self._clean_normal_char_format())
                cur.endEditBlock()
                self.setTextCursor(cur)
                self.format_state_changed.emit()
                event.accept()
                return

        # Backspace at column 0 of a list/checklist exits the list cleanly
        if key == Qt.Key.Key_Backspace and mods == Qt.KeyboardModifier.NoModifier:
            cur = self.textCursor()
            if not cur.hasSelection() and cur.positionInBlock() == 0 and cur.currentList() is not None:
                cur.beginEditBlock()
                cur.currentList().remove(cur.block())
                bf = QTextBlockFormat()
                bf.setTopMargin(2.0)
                bf.setBottomMargin(4.0)
                bf.setMarker(QTextBlockFormat.MarkerType.NoMarker)
                cur.setBlockFormat(bf)
                cur.endEditBlock()
                self.setTextCursor(cur)
                self.viewport().update()
                event.accept()
                return

        # Tab navigation inside tables
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            cur = self.textCursor()
            table = cur.currentTable()
            if table is not None:
                cell = table.cellAt(cur)
                r, c = cell.row(), cell.column()
                if key == Qt.Key.Key_Tab:
                    if c + 1 < table.columns():
                        c += 1
                    elif r + 1 < table.rows():
                        r += 1
                        c = 0
                    else:
                        table.appendRows(1)
                        r += 1
                        c = 0
                else:
                    if c > 0:
                        c -= 1
                    elif r > 0:
                        r -= 1
                        c = table.columns() - 1
                self.setTextCursor(table.cellAt(r, c).firstCursorPosition())
                event.accept()
                return

        super().keyPressEvent(event)

    # --- Context Menu with Table Editing Actions ---

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu(event.pos())
        cur = self.cursorForPosition(event.pos())
        table = cur.currentTable()
        if table is not None:
            self.setTextCursor(cur)
            menu.addSeparator()
            tbl_menu = menu.addMenu("Table")

            design_menu = tbl_menu.addMenu("Design")
            active_design = self.detect_table_design(table)
            for did, dlabel, *_ in TABLE_DESIGNS:
                act = QAction(dlabel, design_menu)
                act.setCheckable(True)
                act.setChecked(did == active_design)
                act.triggered.connect(lambda _=False, d=did, t=table: self.apply_table_design(d, t))
                design_menu.addAction(act)

            width_menu = tbl_menu.addMenu("Table Width")
            cur_w = round(self.get_table_width_percent(table))
            for wlabel, wpct in TABLE_WIDTH_OPTIONS:
                act = QAction(wlabel, width_menu)
                act.setCheckable(True)
                act.setChecked(abs(cur_w - wpct) <= 5)
                act.triggered.connect(lambda _=False, w=wpct, t=table: self.set_table_width_percent(t, float(w)))
                width_menu.addAction(act)

            size_menu = tbl_menu.addMenu("Cell Size")
            cur_pad = self.get_table_density(table)
            for slabel, spad in TABLE_DENSITY_OPTIONS:
                act = QAction(slabel, size_menu)
                act.setCheckable(True)
                act.setChecked(abs(cur_pad - spad) <= 1.5)
                act.triggered.connect(lambda _=False, sp=spad, t=table: self.set_table_density(sp, t))
                size_menu.addAction(act)

            eq_act = QAction("Equalize Column Widths", tbl_menu)
            eq_act.triggered.connect(lambda _=False, t=table: self.equalize_table_columns(t))
            tbl_menu.addAction(eq_act)

            tbl_menu.addSeparator()
            add_below = QAction("Insert Row Below", tbl_menu)
            add_below.triggered.connect(lambda: self.add_table_row(above=False))
            tbl_menu.addAction(add_below)

            add_above = QAction("Insert Row Above", tbl_menu)
            add_above.triggered.connect(lambda: self.add_table_row(above=True))
            tbl_menu.addAction(add_above)

            add_right = QAction("Insert Column Right", tbl_menu)
            add_right.triggered.connect(lambda: self.add_table_column(left=False))
            tbl_menu.addAction(add_right)

            add_left = QAction("Insert Column Left", tbl_menu)
            add_left.triggered.connect(lambda: self.add_table_column(left=True))
            tbl_menu.addAction(add_left)

            tbl_menu.addSeparator()
            if table.rows() > 1:
                del_row = QAction("Delete Row", tbl_menu)
                del_row.triggered.connect(self.delete_table_row)
                tbl_menu.addAction(del_row)
            if table.columns() > 1:
                del_col = QAction("Delete Column", tbl_menu)
                del_col.triggered.connect(self.delete_table_column)
                tbl_menu.addAction(del_col)

        menu.exec(event.globalPos())


class _MiniProgressBar(QWidget):
    """Quiet 56x5 rounded checklist progress bar for the subtle Document footer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(56, 6)
        self._ratio: float = 0.0
        self._palette: ThemePalette = LIGHT_THEME

    def set_progress(self, ratio: float, palette: ThemePalette) -> None:
        self._ratio = max(0.0, min(1.0, float(ratio)))
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette
        rect = QRectF(0.0, 0.5, float(self.width()), float(self.height()) - 1.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.border))
        p.drawRoundedRect(rect, 2.5, 2.5)
        if self._ratio > 0.0:
            fill_w = max(5.0, rect.width() * self._ratio)
            fill_rect = QRectF(rect.x(), rect.y(), min(rect.width(), fill_w), rect.height())
            p.setBrush(QColor(pal.now_line))
            p.drawRoundedRect(fill_rect, 2.5, 2.5)


class _DocTabButton(QPushButton):
    """Draggable, right-clickable Document tab with optional star/pin icon and cyan drop indicator."""

    tab_dropped = Signal(int, int)  # (dragged_doc_id, target_doc_id)
    context_menu_requested = Signal(object, object)  # (Document, QPoint)

    def __init__(self, doc: Document, palette: ThemePalette, parent: QWidget | None = None) -> None:
        title = doc.display_title
        if len(title) > 22:
            title = title[:19] + "…"
        super().__init__(title, parent)
        self._doc = doc
        self._palette = palette
        self._drag_origin: QPoint | None = None
        self._drop_hover = False
        self.setObjectName("docTabButton")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)
        if doc.pinned:
            self.setIcon(star_icon(palette.now_line, filled=True, size=13))
            self.setIconSize(QSize(13, 13))
        if doc.completed:
            f = QFont(self.font())
            f.setStrikeOut(True)
            self.setFont(f)
        tip = doc.display_title
        if doc.pinned:
            tip = f"★ Pinned — {tip}"
        tip += " (drag tab to reorder, right-click for actions)"
        self.setToolTip(tip)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origin = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if (
            self._drag_origin is not None
            and self._doc.id is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and (event.position().toPoint() - self._drag_origin).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            self._drag_origin = None
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(MIME_DOC_TAB_ID, str(self._doc.id).encode("utf-8"))
            drag.setMimeData(mime)
            drag.setPixmap(self.grab())
            drag.exec(Qt.DropAction.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(MIME_DOC_TAB_ID):
            self._drop_hover = True
            self.update()
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self._drop_hover = False
        self.update()
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_hover = False
        self.update()
        if event.mimeData().hasFormat(MIME_DOC_TAB_ID) and self._doc.id is not None:
            raw = bytes(event.mimeData().data(MIME_DOC_TAB_ID)).decode("utf-8", errors="ignore")
            try:
                dragged_id = int(raw)
            except ValueError:
                return
            if dragged_id != self._doc.id:
                event.acceptProposedAction()
                self.tab_dropped.emit(dragged_id, self._doc.id)
            return
        super().dropEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.context_menu_requested.emit(self._doc, event.globalPos())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._drop_hover:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._palette.now_line))
            p.drawRoundedRect(QRectF(0.0, 3.0, 2.5, float(self.height()) - 6.0), 1.2, 1.2)


class RichDayDocumentWidget(QWidget):
    """Composite Word-style document pane: Document tab strip + formatting toolbar + rich editor + auto-save."""

    document_saved = Signal(object, object, str, str, bool)  # (doc_id | None, target_date, html, plain_text, has_rich)
    document_selected = Signal(int)  # (doc_id,)
    new_document_requested = Signal()
    toggle_pin_requested = Signal(int, object, bool)  # (doc_id, target_date, should_pin)
    toggle_star_requested = Signal(int, bool)  # (doc_id, pinned_to_top)
    documents_reordered = Signal(list)  # (ordered_doc_ids,)
    toggle_complete_requested = Signal(int, bool)  # (doc_id, completed)
    export_pdf_requested = Signal(int)  # (doc_id,)
    export_markdown_requested = Signal(int)  # (doc_id,)
    import_markdown_requested = Signal()
    delete_document_requested = Signal(int)  # (doc_id,)
    delete_all_documents_requested = Signal()
    close_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._target_date: date = date.today()
        self._active_doc: Document | None = None
        self._active_doc_id: int | None = None
        self._tab_docs: list[Document] = []
        self._palette: ThemePalette = LIGHT_THEME
        self._active_text_color: str = "#12F3F3"
        self._active_highlight_color: str = "#103D42"
        self._loading: bool = False
        self._dirty: bool = False
        self._find_matches: list[tuple[int, int]] = []
        self._find_current_idx: int = -1

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self.flush_pending_save)

        self._stats_timer = QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(180)
        self._stats_timer.timeout.connect(self._update_footer_stats)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- Quiet Document Tab & Reference Strip ---
        self._tab_bar = QFrame(self)
        self._tab_bar.setObjectName("dayDocTabBar")
        self._tab_bar.setFixedHeight(44)
        tab_outer = QHBoxLayout(self._tab_bar)
        tab_outer.setContentsMargins(16, 0, 16, 0)
        tab_outer.setSpacing(8)

        self._back_btn = QPushButton("Back to Week", self._tab_bar)
        self._back_btn.setObjectName("docActionPill")
        self._back_btn.setIconSize(QSize(15, 15))
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.setToolTip("Close document and return to Week (Esc)")
        self._back_btn.clicked.connect(self._on_close_clicked)
        tab_outer.addWidget(self._back_btn)

        back_sep = QFrame(self._tab_bar)
        back_sep.setObjectName("toolbarSeparator")
        back_sep.setFixedSize(1, 22)
        tab_outer.addWidget(back_sep)

        self._tabs_layout = QHBoxLayout()
        self._tabs_layout.setContentsMargins(0, 0, 0, 0)
        self._tabs_layout.setSpacing(4)
        tab_outer.addLayout(self._tabs_layout)

        self._new_tab_btn = QPushButton("+ New", self._tab_bar)
        self._new_tab_btn.setObjectName("ghostButton")
        self._new_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._new_tab_btn.setToolTip("Create a new Inbox Document")
        self._new_tab_btn.clicked.connect(self.new_document_requested.emit)
        tab_outer.addWidget(self._new_tab_btn)

        tab_outer.addStretch(1)

        self._star_btn = QPushButton(self._tab_bar)
        self._star_btn.setObjectName("docActionPill")
        self._star_btn.setCheckable(True)
        self._star_btn.setIconSize(QSize(14, 14))
        self._star_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._star_btn.setToolTip("Pin/star document to top of Inbox and left of Docs tabs")
        self._star_btn.clicked.connect(self._on_star_clicked)
        self._star_btn.hide()
        tab_outer.addWidget(self._star_btn)

        self._pin_btn = QPushButton(self._tab_bar)
        self._pin_btn.setObjectName("docActionPill")
        self._pin_btn.setCheckable(True)
        self._pin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pin_btn.clicked.connect(self._on_pin_clicked)
        self._pin_btn.hide()
        tab_outer.addWidget(self._pin_btn)

        self._complete_btn = QPushButton(self._tab_bar)
        self._complete_btn.setObjectName("docActionPill")
        self._complete_btn.setCheckable(True)
        self._complete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._complete_btn.clicked.connect(self._on_complete_clicked)
        self._complete_btn.hide()
        tab_outer.addWidget(self._complete_btn)

        self._export_btn = QPushButton("Export ▾", self._tab_bar)
        self._export_btn.setObjectName("docActionPill")
        self._export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._export_btn.setToolTip("Export this document to PDF or Markdown")
        self._export_btn.clicked.connect(self._open_export_menu)
        self._export_btn.hide()
        tab_outer.addWidget(self._export_btn)

        self._outline_btn = QPushButton("Outline", self._tab_bar)
        self._outline_btn.setObjectName("docActionPill")
        self._outline_btn.setCheckable(True)
        self._outline_btn.setIconSize(QSize(14, 14))
        self._outline_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._outline_btn.setToolTip("Toggle Document Outline (jump to H1–H3 headings)")
        self._outline_btn.toggled.connect(self.set_outline_visible)
        self._outline_btn.hide()
        tab_outer.addWidget(self._outline_btn)

        self._more_btn = QPushButton("•••", self._tab_bar)
        self._more_btn.setObjectName("docActionPill")
        self._more_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn.setToolTip("More document actions (Delete / Delete All)")
        self._more_btn.clicked.connect(self._open_more_menu)
        tab_outer.addWidget(self._more_btn)

        self._close_btn = QPushButton("×", self._tab_bar)
        self._close_btn.setObjectName("toastCloseButton")
        self._close_btn.setFixedSize(30, 30)
        self._close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close_btn.setToolTip("Close document (Esc)")
        self._close_btn.clicked.connect(self._on_close_clicked)
        tab_outer.addWidget(self._close_btn)

        root.addWidget(self._tab_bar)

        # --- Comfortable Word/Notion Formatting Toolbar ---
        self._toolbar = QFrame(self)
        self._toolbar.setObjectName("dayDocToolbar")
        self._toolbar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb = _ToolbarFlowLayout(self._toolbar, h_spacing=5, v_spacing=6)
        tb.setContentsMargins(16, 8, 16, 8)

        # Block Style Selector (Normal, H1, H2, H3, Quote)
        self._style_combo = QComboBox(self._toolbar)
        self._style_combo.setObjectName("docStyleCombo")
        self._style_combo.setFixedSize(116, 32)
        self._style_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style_combo.setToolTip("Paragraph & heading style")
        for sid, label, *_ in BLOCK_STYLES:
            self._style_combo.addItem(label, sid)
        self._style_combo.activated.connect(self._on_style_selected)
        tb.addWidget(self._style_combo)

        # Font Size Selector
        self._size_combo = QComboBox(self._toolbar)
        self._size_combo.setObjectName("docStyleCombo")
        self._size_combo.setFixedSize(62, 32)
        self._size_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._size_combo.setToolTip("Font size")
        for sz in FONT_SIZES:
            self._size_combo.addItem(str(sz), sz)
        self._size_combo.setCurrentText("11")
        self._size_combo.activated.connect(self._on_size_selected)
        tb.addWidget(self._size_combo)

        tb.addWidget(self._make_sep())

        # Inline styles: B I U S </>
        self._bold_btn = self._make_text_tool_btn("B", "Bold (Ctrl+B)", checkable=True, bold=True)
        self._bold_btn.clicked.connect(lambda: self._editor.toggle_bold())
        tb.addWidget(self._bold_btn)

        self._italic_btn = self._make_text_tool_btn("I", "Italic (Ctrl+I)", checkable=True, italic=True)
        self._italic_btn.clicked.connect(lambda: self._editor.toggle_italic())
        tb.addWidget(self._italic_btn)

        self._underline_btn = self._make_text_tool_btn("U", "Underline (Ctrl+U)", checkable=True, underline=True)
        self._underline_btn.clicked.connect(lambda: self._editor.toggle_underline())
        tb.addWidget(self._underline_btn)

        self._strike_btn = self._make_text_tool_btn("S", "Strikethrough (Ctrl+Shift+X)", checkable=True, strike=True)
        self._strike_btn.clicked.connect(lambda: self._editor.toggle_strikethrough())
        tb.addWidget(self._strike_btn)

        self._code_btn = self._make_text_tool_btn("</>", "Inline code", checkable=True, width=38)
        self._code_btn.clicked.connect(lambda: self._editor.toggle_inline_code())
        tb.addWidget(self._code_btn)

        tb.addWidget(self._make_sep())

        # Text Color & Highlight Color Popovers
        self._text_color_btn = self._make_icon_tool_btn("Text color")
        self._text_color_btn.clicked.connect(self._open_text_color_menu)
        tb.addWidget(self._text_color_btn)

        self._highlight_btn = self._make_icon_tool_btn("Highlight color")
        self._highlight_btn.clicked.connect(self._open_highlight_menu)
        tb.addWidget(self._highlight_btn)

        tb.addWidget(self._make_sep())

        # Lists & Interactive Circular Checklist
        self._check_btn = self._make_icon_tool_btn("Checklist (Ctrl+Shift+9)", checkable=True)
        self._check_btn.clicked.connect(lambda: self._editor.toggle_checklist())
        tb.addWidget(self._check_btn)

        self._bullet_btn = self._make_icon_tool_btn("Bulleted list (Ctrl+Shift+8)", checkable=True)
        self._bullet_btn.clicked.connect(lambda: self._editor.toggle_list(QTextListFormat.Style.ListDisc))
        tb.addWidget(self._bullet_btn)

        self._number_btn = self._make_icon_tool_btn("Numbered list (Ctrl+Shift+7)", checkable=True)
        self._number_btn.clicked.connect(lambda: self._editor.toggle_list(QTextListFormat.Style.ListDecimal))
        tb.addWidget(self._number_btn)

        tb.addWidget(self._make_sep())

        # Table, Image & Dashed Divider
        self._table_btn = self._make_icon_tool_btn("Insert table")
        self._table_btn.clicked.connect(self._open_table_picker)
        tb.addWidget(self._table_btn)

        self._image_btn = self._make_icon_tool_btn("Insert image (or paste screenshot with Ctrl+V)")
        self._image_btn.clicked.connect(self._open_image_picker)
        tb.addWidget(self._image_btn)

        self._divider_btn = self._make_icon_tool_btn("Insert dashed divider (---)")
        self._divider_btn.clicked.connect(lambda: self._editor.insert_divider())
        tb.addWidget(self._divider_btn)

        tb.addWidget(self._make_sep())

        # Direct Word-style Line Alignment: Left / Center / Right
        self._align_left_btn = self._make_icon_tool_btn("Align Left (Ctrl+L)", checkable=True)
        self._align_left_btn.clicked.connect(lambda: self._set_alignment(Qt.AlignmentFlag.AlignLeft))
        tb.addWidget(self._align_left_btn)

        self._align_center_btn = self._make_icon_tool_btn("Align Center (Ctrl+E)", checkable=True)
        self._align_center_btn.clicked.connect(lambda: self._set_alignment(Qt.AlignmentFlag.AlignHCenter))
        tb.addWidget(self._align_center_btn)

        self._align_right_btn = self._make_icon_tool_btn("Align Right (Ctrl+R)", checkable=True)
        self._align_right_btn.clicked.connect(lambda: self._set_alignment(Qt.AlignmentFlag.AlignRight))
        tb.addWidget(self._align_right_btn)

        tb.addWidget(self._make_sep())

        self._clear_fmt_btn = self._make_icon_tool_btn("Clear formatting")
        self._clear_fmt_btn.clicked.connect(lambda: self._editor.clear_formatting())
        tb.addWidget(self._clear_fmt_btn)

        tb.addWidget(self._make_sep())

        self._undo_btn = self._make_icon_tool_btn("Undo (Ctrl+Z)")
        self._undo_btn.clicked.connect(lambda: self._editor.undo())
        tb.addWidget(self._undo_btn)

        self._redo_btn = self._make_icon_tool_btn("Redo (Ctrl+Shift+Z)")
        self._redo_btn.clicked.connect(lambda: self._editor.redo())
        tb.addWidget(self._redo_btn)

        self._status_label = QLabel("", self._toolbar)
        self._status_label.setObjectName("mutedLabel")
        self._status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._status_label.hide()
        tb.addWidget(self._status_label)

        root.addWidget(self._toolbar)

        # --- Contextual Table Design & Sizing Bar (auto-appears when cursor is inside a table) ---
        self._table_bar = QFrame(self)
        self._table_bar.setObjectName("dayDocTableBar")
        self._table_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tbl_flow = _ToolbarFlowLayout(self._table_bar, h_spacing=6, v_spacing=5)
        tbl_flow.setContentsMargins(16, 6, 16, 6)

        tbl_lbl = QLabel("TABLE", self._table_bar)
        tbl_lbl.setObjectName("sectionLabel")
        tbl_flow.addWidget(tbl_lbl)

        self._table_design_combo = QComboBox(self._table_bar)
        self._table_design_combo.setObjectName("docStyleCombo")
        self._table_design_combo.setFixedSize(120, 28)
        self._table_design_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._table_design_combo.setToolTip("Table visual design")
        for did, dlabel, *_ in TABLE_DESIGNS:
            self._table_design_combo.addItem(dlabel, did)
        self._table_design_combo.activated.connect(self._on_table_design_selected)
        tbl_flow.addWidget(self._table_design_combo)

        self._table_width_combo = QComboBox(self._table_bar)
        self._table_width_combo.setObjectName("docStyleCombo")
        self._table_width_combo.setFixedSize(72, 28)
        self._table_width_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._table_width_combo.setToolTip("Overall table width (or drag the table's right edge)")
        for wlabel, wpct in TABLE_WIDTH_OPTIONS:
            self._table_width_combo.addItem(wlabel, wpct)
        self._table_width_combo.setCurrentText("100%")
        self._table_width_combo.activated.connect(self._on_table_width_selected)
        tbl_flow.addWidget(self._table_width_combo)

        self._table_size_combo = QComboBox(self._table_bar)
        self._table_size_combo.setObjectName("docStyleCombo")
        self._table_size_combo.setFixedSize(96, 28)
        self._table_size_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._table_size_combo.setToolTip("Cell padding / density")
        for slabel, spad in TABLE_DENSITY_OPTIONS:
            self._table_size_combo.addItem(slabel, spad)
        self._table_size_combo.setCurrentText("Normal")
        self._table_size_combo.activated.connect(self._on_table_size_selected)
        tbl_flow.addWidget(self._table_size_combo)

        self._cell_color_btn = QPushButton("Cell Fill", self._table_bar)
        self._cell_color_btn.setObjectName("docActionPill")
        self._cell_color_btn.setFixedHeight(28)
        self._cell_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cell_color_btn.setToolTip("Shade the current table cell")
        self._cell_color_btn.clicked.connect(self._open_cell_shading_menu)
        tbl_flow.addWidget(self._cell_color_btn)

        for label, tip, handler in (
            ("+ Row", "Insert row below", lambda: self._editor.add_table_row(above=False)),
            ("- Row", "Delete current row", lambda: self._editor.delete_table_row()),
            ("+ Col", "Insert column right", lambda: self._editor.add_table_column(left=False)),
            ("- Col", "Delete current column", lambda: self._editor.delete_table_column()),
            ("Equalize", "Reset all columns to equal widths", lambda: self._editor.equalize_table_columns()),
        ):
            btn = QPushButton(label, self._table_bar)
            btn.setObjectName("docActionPill")
            btn.setFixedHeight(28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(handler)
            tbl_flow.addWidget(btn)

        resize_hint = QLabel("Drag borders to resize", self._table_bar)
        resize_hint.setObjectName("mutedLabel")
        tbl_flow.addWidget(resize_hint)

        self._table_bar.hide()
        root.addWidget(self._table_bar)

        # --- Collapsible Find & Replace Bar (Ctrl+H) ---
        self._find_bar = QFrame(self)
        self._find_bar.setObjectName("dayDocFindBar")
        find_outer = QVBoxLayout(self._find_bar)
        find_outer.setContentsMargins(16, 6, 16, 6)
        find_outer.setSpacing(6)

        find_row = QHBoxLayout()
        find_row.setContentsMargins(0, 0, 0, 0)
        find_row.setSpacing(6)

        self._replace_toggle_btn = QPushButton("▸", self._find_bar)
        self._replace_toggle_btn.setObjectName("ghostButton")
        self._replace_toggle_btn.setFixedSize(24, 26)
        self._replace_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._replace_toggle_btn.setToolTip("Show / hide Replace row")
        self._replace_toggle_btn.clicked.connect(self._toggle_replace_row)
        find_row.addWidget(self._replace_toggle_btn)

        self._find_input = QLineEdit(self._find_bar)
        self._find_input.setPlaceholderText("Find in document…")
        self._find_input.setFixedWidth(240)
        self._find_input.textChanged.connect(self._run_find_search)
        self._find_input.returnPressed.connect(self.find_next)
        find_row.addWidget(self._find_input)

        self._find_count_label = QLabel("", self._find_bar)
        self._find_count_label.setObjectName("mutedLabel")
        self._find_count_label.setMinimumWidth(68)
        find_row.addWidget(self._find_count_label)

        self._find_prev_btn = QPushButton("‹", self._find_bar)
        self._find_prev_btn.setObjectName("docActionPill")
        self._find_prev_btn.setFixedSize(28, 26)
        self._find_prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._find_prev_btn.setToolTip("Previous match (Shift+Enter)")
        self._find_prev_btn.clicked.connect(self.find_previous)
        find_row.addWidget(self._find_prev_btn)

        self._find_next_btn = QPushButton("›", self._find_bar)
        self._find_next_btn.setObjectName("docActionPill")
        self._find_next_btn.setFixedSize(28, 26)
        self._find_next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._find_next_btn.setToolTip("Next match (Enter)")
        self._find_next_btn.clicked.connect(self.find_next)
        find_row.addWidget(self._find_next_btn)

        self._find_case_btn = QPushButton("Aa", self._find_bar)
        self._find_case_btn.setObjectName("docActionPill")
        self._find_case_btn.setCheckable(True)
        self._find_case_btn.setFixedHeight(26)
        self._find_case_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._find_case_btn.setToolTip("Match case")
        self._find_case_btn.toggled.connect(lambda _: self._run_find_search())
        find_row.addWidget(self._find_case_btn)

        find_row.addStretch(1)

        self._find_close_btn = QPushButton("×", self._find_bar)
        self._find_close_btn.setObjectName("toastCloseButton")
        self._find_close_btn.setFixedSize(26, 26)
        self._find_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._find_close_btn.setToolTip("Close Find bar (Esc)")
        self._find_close_btn.clicked.connect(self.close_find_bar)
        find_row.addWidget(self._find_close_btn)
        find_outer.addLayout(find_row)

        self._replace_row_widget = QWidget(self._find_bar)
        rep_row = QHBoxLayout(self._replace_row_widget)
        rep_row.setContentsMargins(30, 0, 0, 0)
        rep_row.setSpacing(6)

        self._replace_input = QLineEdit(self._replace_row_widget)
        self._replace_input.setPlaceholderText("Replace with…")
        self._replace_input.setFixedWidth(240)
        self._replace_input.returnPressed.connect(self.replace_current)
        rep_row.addWidget(self._replace_input)

        self._replace_one_btn = QPushButton("Replace", self._replace_row_widget)
        self._replace_one_btn.setObjectName("docActionPill")
        self._replace_one_btn.setFixedHeight(26)
        self._replace_one_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._replace_one_btn.clicked.connect(self.replace_current)
        rep_row.addWidget(self._replace_one_btn)

        self._replace_all_btn = QPushButton("Replace All", self._replace_row_widget)
        self._replace_all_btn.setObjectName("docActionPill")
        self._replace_all_btn.setFixedHeight(26)
        self._replace_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._replace_all_btn.clicked.connect(self.replace_all)
        rep_row.addWidget(self._replace_all_btn)
        rep_row.addStretch(1)

        self._replace_row_widget.hide()
        find_outer.addWidget(self._replace_row_widget)

        self._find_bar.hide()
        root.addWidget(self._find_bar)

        # --- Rich Document Editor + Collapsible Heading Outline Panel ---
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        self._editor = RichTextEdit(self)
        self._editor.textChanged.connect(self._on_text_changed)
        self._editor.cursorPositionChanged.connect(self._sync_toolbar_state)
        self._editor.format_state_changed.connect(self._on_format_state_changed)
        self._editor.escape_pressed.connect(self._handle_editor_escape)
        self._editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        body_row.addWidget(self._editor, 1)

        self._outline_panel = QFrame(self)
        self._outline_panel.setObjectName("dayDocOutline")
        self._outline_panel.setFixedWidth(216)
        ol_vbox = QVBoxLayout(self._outline_panel)
        ol_vbox.setContentsMargins(10, 10, 10, 10)
        ol_vbox.setSpacing(6)

        ol_hdr = QHBoxLayout()
        ol_hdr.setContentsMargins(4, 0, 0, 0)
        ol_title = QLabel("OUTLINE", self._outline_panel)
        ol_title.setObjectName("sectionLabel")
        ol_hdr.addWidget(ol_title)
        ol_hdr.addStretch(1)
        ol_close = QPushButton("×", self._outline_panel)
        ol_close.setObjectName("toastCloseButton")
        ol_close.setFixedSize(22, 22)
        ol_close.setCursor(Qt.CursorShape.PointingHandCursor)
        ol_close.clicked.connect(lambda: self.set_outline_visible(False))
        ol_hdr.addWidget(ol_close)
        ol_vbox.addLayout(ol_hdr)

        self._outline_empty = QLabel("No headings yet.\nUse # H1, ## H2, or ### H3.", self._outline_panel)
        self._outline_empty.setObjectName("mutedLabel")
        self._outline_empty.setWordWrap(True)
        self._outline_empty.setContentsMargins(4, 6, 4, 0)
        ol_vbox.addWidget(self._outline_empty)

        self._outline_list = QListWidget(self._outline_panel)
        self._outline_list.setObjectName("docOutlineList")
        self._outline_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self._outline_list.itemClicked.connect(self._on_outline_item_clicked)
        ol_vbox.addWidget(self._outline_list, 1)

        self._outline_panel.hide()
        body_row.addWidget(self._outline_panel)

        root.addLayout(body_row, 1)

        # --- Subtle Document Footer (Checklist Progress & Word Count) ---
        self._footer_bar = QFrame(self)
        self._footer_bar.setObjectName("dayDocFooter")
        self._footer_bar.setFixedHeight(28)
        footer_row = QHBoxLayout(self._footer_bar)
        footer_row.setContentsMargins(16, 0, 16, 0)
        footer_row.setSpacing(8)

        self._footer_progress = _MiniProgressBar(self._footer_bar)
        self._footer_progress.hide()
        footer_row.addWidget(self._footer_progress)

        self._footer_check_label = QLabel("", self._footer_bar)
        self._footer_check_label.setObjectName("mutedLabel")
        self._footer_check_label.hide()
        footer_row.addWidget(self._footer_check_label)

        footer_row.addStretch(1)

        self._footer_stats_label = QLabel("0 words", self._footer_bar)
        self._footer_stats_label.setObjectName("mutedLabel")
        footer_row.addWidget(self._footer_stats_label)

        root.addWidget(self._footer_bar)

        self.apply_palette(LIGHT_THEME)

    @property
    def is_find_bar_open(self) -> bool:
        return self._find_bar.isVisible()

    def _handle_editor_escape(self) -> None:
        if self._find_bar.isVisible():
            self.close_find_bar()
            return
        self._on_close_clicked()

    def _on_format_state_changed(self) -> None:
        self._sync_toolbar_state()
        self._update_footer_stats()
        if self._outline_panel.isVisible():
            self._refresh_outline()

    def set_outline_visible(self, visible: bool) -> None:
        self._outline_panel.setVisible(bool(visible))
        if self._outline_btn.isChecked() != bool(visible):
            self._outline_btn.blockSignals(True)
            self._outline_btn.setChecked(bool(visible))
            self._outline_btn.blockSignals(False)
        if visible:
            self._refresh_outline()

    def _refresh_outline(self) -> None:
        self._outline_list.clear()
        headings: list[tuple[int, int, str]] = []
        blk = self._editor.document().begin()
        while blk.isValid():
            lvl = blk.blockFormat().headingLevel()
            if lvl in (1, 2, 3):
                txt = blk.text().strip()
                if txt:
                    headings.append((blk.blockNumber(), lvl, txt))
            blk = blk.next()

        if not headings:
            self._outline_empty.show()
            self._outline_list.hide()
            return

        self._outline_empty.hide()
        self._outline_list.show()
        for blk_num, lvl, txt in headings:
            indent = "" if lvl == 1 else ("  " if lvl == 2 else "    ")
            label = f"{indent}{txt}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, blk_num)
            item.setToolTip(f"H{lvl}: {txt}")
            if lvl == 1:
                f = item.font()
                f.setWeight(QFont.Weight.DemiBold)
                item.setFont(f)
            self._outline_list.addItem(item)

    def _on_outline_item_clicked(self, item: QListWidgetItem) -> None:
        blk_num = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(blk_num, int):
            self.jump_to_heading_block(blk_num)

    def jump_to_heading_block(self, block_number: int) -> bool:
        blk = self._editor.document().findBlockByNumber(block_number)
        if not blk.isValid():
            return False
        cur = QTextCursor(blk)
        self._editor.setTextCursor(cur)
        self._editor.ensureCursorVisible()
        self._editor.setFocus()
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self._find_bar.isVisible():
            self.close_find_bar()
            event.accept()
            return
        super().keyPressEvent(event)

    # --- Find & Replace Inside Document ---

    def open_find_bar(self, *, show_replace: bool = False) -> None:
        self._find_bar.show()
        self._set_replace_row_visible(show_replace)
        selected = self._editor.textCursor().selectedText().replace("\u2029", "\n")
        if selected and "\n" not in selected and len(selected) <= 80:
            self._find_input.setText(selected)
        self._find_input.setFocus()
        self._find_input.selectAll()
        self._run_find_search()

    def close_find_bar(self) -> None:
        self._find_bar.hide()
        self._find_matches = []
        self._find_current_idx = -1
        self._editor.setExtraSelections([])
        self._editor.setFocus()

    def _toggle_replace_row(self) -> None:
        self._set_replace_row_visible(not self._replace_row_widget.isVisible())

    def _set_replace_row_visible(self, visible: bool) -> None:
        self._replace_row_widget.setVisible(visible)
        self._replace_toggle_btn.setText("▾" if visible else "▸")

    def _run_find_search(self) -> None:
        query = self._find_input.text()
        self._find_matches = []
        self._find_current_idx = -1
        if not query or not self._find_bar.isVisible():
            self._find_count_label.setText("")
            self._editor.setExtraSelections([])
            return

        doc = self._editor.document()
        flags = QTextDocument.FindFlag(0)
        if self._find_case_btn.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively

        cur = QTextCursor(doc)
        while True:
            found = doc.find(query, cur, flags)
            if found.isNull():
                break
            self._find_matches.append((found.selectionStart(), found.selectionEnd()))
            cur = found

        if not self._find_matches:
            self._find_count_label.setText("No matches")
            self._editor.setExtraSelections([])
            return

        # Jump to the first match at or after current cursor position
        pos = self._editor.textCursor().position()
        idx = 0
        for i, (s, _e) in enumerate(self._find_matches):
            if s >= pos:
                idx = i
                break
        self._select_find_match(idx, scroll=True)

    def _select_find_match(self, idx: int, *, scroll: bool = True) -> None:
        if not self._find_matches:
            self._find_current_idx = -1
            self._find_count_label.setText("No matches")
            self._editor.setExtraSelections([])
            return
        idx = idx % len(self._find_matches)
        self._find_current_idx = idx
        self._find_count_label.setText(f"{idx + 1} / {len(self._find_matches)}")

        p = self._palette
        soft_bg = QColor(p.now_line)
        soft_bg.setAlpha(48 if p.name == "dark" else 42)
        active_bg = QColor(p.now_line)
        active_bg.setAlpha(125 if p.name == "dark" else 110)

        selections: list[QTextEdit.ExtraSelection] = []
        for i, (start, end) in enumerate(self._find_matches):
            sel = QTextEdit.ExtraSelection()
            scur = QTextCursor(self._editor.document())
            scur.setPosition(start)
            scur.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            sel.cursor = scur
            fmt = QTextCharFormat()
            fmt.setBackground(QBrush(active_bg if i == idx else soft_bg))
            sel.format = fmt
            selections.append(sel)
        self._editor.setExtraSelections(selections)

        if scroll:
            s, e = self._find_matches[idx]
            ecur = QTextCursor(self._editor.document())
            ecur.setPosition(s)
            ecur.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            self._editor.setTextCursor(ecur)
            self._editor.ensureCursorVisible()

    def find_next(self) -> None:
        if not self._find_matches:
            self._run_find_search()
            return
        self._select_find_match(self._find_current_idx + 1, scroll=True)

    def find_previous(self) -> None:
        if not self._find_matches:
            self._run_find_search()
            return
        self._select_find_match(self._find_current_idx - 1, scroll=True)

    def replace_current(self) -> bool:
        if not self._find_matches or self._find_current_idx < 0:
            self._run_find_search()
            if not self._find_matches:
                return False
        s, e = self._find_matches[self._find_current_idx]
        replacement = self._replace_input.text()
        cur = QTextCursor(self._editor.document())
        cur.beginEditBlock()
        try:
            cur.setPosition(s)
            cur.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText(replacement)
        finally:
            cur.endEditBlock()
        self._editor.setTextCursor(cur)
        self._run_find_search()
        return True

    def replace_all(self) -> int:
        query = self._find_input.text()
        if not query:
            return 0
        self._run_find_search()
        if not self._find_matches:
            return 0
        replacement = self._replace_input.text()
        count = len(self._find_matches)
        cur = QTextCursor(self._editor.document())
        cur.beginEditBlock()
        try:
            for s, e in reversed(self._find_matches):
                cur.setPosition(s)
                cur.setPosition(e, QTextCursor.MoveMode.KeepAnchor)
                cur.insertText(replacement)
        finally:
            cur.endEditBlock()
        self._run_find_search()
        return count

    # --- Subtle Document Footer Stats ---

    def _update_footer_stats(self) -> None:
        plain = self._editor.toPlainText()
        words = len(re.findall(r"\S+", plain))
        if words == 0:
            self._footer_stats_label.setText("0 words")
        else:
            mins = max(1, (words + 199) // 200)
            word_lbl = "word" if words == 1 else "words"
            self._footer_stats_label.setText(f"{words:,} {word_lbl}  •  {mins} min read")

        checked = 0
        total_checks = 0
        blk = self._editor.document().begin()
        while blk.isValid():
            if _is_checklist_block(blk):
                total_checks += 1
                if blk.blockFormat().marker() == QTextBlockFormat.MarkerType.Checked:
                    checked += 1
            blk = blk.next()

        if total_checks > 0:
            ratio = checked / total_checks
            self._footer_progress.set_progress(ratio, self._palette)
            self._footer_progress.show()
            self._footer_check_label.setText(f"{checked} / {total_checks} checked")
            self._footer_check_label.show()
        else:
            self._footer_progress.hide()
            self._footer_check_label.hide()

        if self._outline_panel.isVisible():
            self._refresh_outline()

    def _open_image_picker(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Insert Image",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;All Files (*)",
        )
        if path_str:
            self._editor.insert_image_file(path_str)
            self._editor.setFocus()

    def set_return_label(self, view_label: str) -> None:
        self._back_btn.setText(f"Back to {view_label}")
        self._back_btn.setToolTip(f"Close document and return to {view_label} (Esc)")

    def _on_close_clicked(self) -> None:
        self.flush_pending_save()
        self.close_requested.emit()

    @property
    def editor(self) -> RichTextEdit:
        return self._editor

    @property
    def active_document_id(self) -> int | None:
        return self._active_doc_id

    def bind_created_document(self, doc: Document) -> None:
        """Bind a newly auto-created Document id without disturbing cursor/editor state."""
        self._active_doc = doc
        self._active_doc_id = doc.id
        if all(d.id != doc.id for d in self._tab_docs):
            self._tab_docs = [doc] + list(self._tab_docs)
        else:
            self._tab_docs = [doc if d.id == doc.id else d for d in self._tab_docs]
        self._rebuild_tab_strip()

    def _on_star_clicked(self) -> None:
        if self._active_doc_id is None or self._active_doc is None:
            return
        self.toggle_star_requested.emit(self._active_doc_id, not self._active_doc.pinned)

    def _on_pin_clicked(self) -> None:
        if self._active_doc_id is None:
            return
        is_currently_pinned = (
            self._active_doc is not None and self._target_date in self._active_doc.ref_dates
        )
        self.toggle_pin_requested.emit(self._active_doc_id, self._target_date, not is_currently_pinned)

    def _on_complete_clicked(self) -> None:
        if self._active_doc_id is None or self._active_doc is None:
            return
        self.toggle_complete_requested.emit(self._active_doc_id, not self._active_doc.completed)

    def _open_export_menu(self) -> None:
        if self._active_doc_id is None:
            return
        doc_id = self._active_doc_id
        menu = QMenu(self)
        pdf_act = menu.addAction("Export as PDF (.pdf)…")
        pdf_act.triggered.connect(lambda: (self.flush_pending_save(), self.export_pdf_requested.emit(doc_id)))
        md_act = menu.addAction("Export as Markdown (.md)…")
        md_act.triggered.connect(lambda: (self.flush_pending_save(), self.export_markdown_requested.emit(doc_id)))
        menu.exec(self._export_btn.mapToGlobal(self._export_btn.rect().bottomLeft()))

    def _open_more_menu(self) -> None:
        menu = QMenu(self)
        find_act = menu.addAction("Find & Replace… (Ctrl+H)")
        find_act.triggered.connect(lambda: self.open_find_bar(show_replace=True))
        imp_md_act = menu.addAction("Import Markdown (.md)…")
        imp_md_act.triggered.connect(lambda: (self.flush_pending_save(), self.import_markdown_requested.emit()))
        if self._active_doc_id is not None and self._active_doc is not None:
            doc_id = self._active_doc_id
            star_lbl = "Unpin from Top" if self._active_doc.pinned else "Pin / Star to Top"
            star_act = menu.addAction(star_lbl)
            star_act.triggered.connect(
                lambda: self.toggle_star_requested.emit(doc_id, not self._active_doc.pinned)
            )
            menu.addSeparator()
            del_one = menu.addAction("Delete This Document")
            del_one.triggered.connect(lambda: (self.flush_pending_save(), self.delete_document_requested.emit(doc_id)))
        menu.addSeparator()
        del_all = menu.addAction("Delete All Documents…")
        del_all.triggered.connect(lambda: (self.flush_pending_save(), self.delete_all_documents_requested.emit()))
        menu.exec(self._more_btn.mapToGlobal(self._more_btn.rect().bottomLeft()))

    def _handle_tab_reordered(self, dragged_id: int, target_id: int) -> None:
        ids = [d.id for d in self._tab_docs if d.id is not None]
        if dragged_id not in ids or target_id not in ids or dragged_id == target_id:
            return
        dragged_doc = next((d for d in self._tab_docs if d.id == dragged_id), None)
        target_doc = next((d for d in self._tab_docs if d.id == target_id), None)
        if dragged_doc is None or target_doc is None:
            return
        # Reorder within the active list while keeping pinned docs ahead of unpinned docs
        ids.remove(dragged_id)
        insert_idx = ids.index(target_id)
        ids.insert(insert_idx, dragged_id)
        pinned_ids = [did for did in ids if any(d.id == did and d.pinned for d in self._tab_docs)]
        unpinned_ids = [did for did in ids if did not in pinned_ids]
        final_order = pinned_ids + unpinned_ids
        self.flush_pending_save()
        self.documents_reordered.emit(final_order)

    def _show_tab_context_menu(self, doc: Document, global_pos: QPoint) -> None:
        if doc.id is None:
            return
        doc_id = doc.id
        menu = QMenu(self)

        star_lbl = "Unpin from Top" if doc.pinned else "Pin / Star to Top"
        star_act = menu.addAction(star_lbl)
        star_act.triggered.connect(lambda: self.toggle_star_requested.emit(doc_id, not doc.pinned))

        same_group = [d.id for d in self._tab_docs if d.id is not None and d.pinned == doc.pinned]
        if doc_id in same_group and len(same_group) > 1:
            g_idx = same_group.index(doc_id)
            if g_idx > 0:
                left_act = menu.addAction("Move Tab Left")
                left_act.triggered.connect(lambda: self._handle_tab_reordered(doc_id, same_group[g_idx - 1]))
            if g_idx < len(same_group) - 1:
                # Move right by swapping with the next tab
                next_id = same_group[g_idx + 1]
                right_act = menu.addAction("Move Tab Right")
                right_act.triggered.connect(lambda: self._handle_tab_reordered(next_id, doc_id))

        menu.addSeparator()
        exp_pdf = menu.addAction("Export as PDF (.pdf)…")
        exp_pdf.triggered.connect(lambda: (self.flush_pending_save(), self.export_pdf_requested.emit(doc_id)))
        exp_md = menu.addAction("Export as Markdown (.md)…")
        exp_md.triggered.connect(lambda: (self.flush_pending_save(), self.export_markdown_requested.emit(doc_id)))

        menu.addSeparator()
        del_one = menu.addAction("Delete Document")
        del_one.triggered.connect(lambda: (self.flush_pending_save(), self.delete_document_requested.emit(doc_id)))
        menu.exec(global_pos)

    def _rebuild_tab_strip(self) -> None:
        while self._tabs_layout.count() > 0:
            item = self._tabs_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        for doc in self._tab_docs:
            btn = _DocTabButton(doc, self._palette, self._tab_bar)
            btn.setChecked(doc.id == self._active_doc_id)
            if doc.id is not None:
                btn.clicked.connect(lambda _=False, did=doc.id: self._select_tab(did))
            btn.tab_dropped.connect(self._handle_tab_reordered)
            btn.context_menu_requested.connect(self._show_tab_context_menu)
            self._tabs_layout.addWidget(btn)

        if self._active_doc is not None and self._active_doc_id is not None:
            is_starred = self._active_doc.pinned
            self._star_btn.setChecked(is_starred)
            self._star_btn.setIcon(
                star_icon(
                    self._palette.now_line if is_starred else self._palette.text_secondary,
                    filled=is_starred,
                    size=14,
                )
            )
            self._star_btn.setText("Pinned" if is_starred else "")
            self._star_btn.setToolTip(
                "Unpin document from top of Inbox & Docs tabs"
                if is_starred
                else "Pin/star document to top of Inbox & Docs tabs"
            )
            self._star_btn.show()

            day_lbl = self._target_date.strftime("%b %d").replace(" 0", " ")
            is_pinned = self._target_date in self._active_doc.ref_dates
            self._pin_btn.setChecked(is_pinned)
            if is_pinned:
                self._pin_btn.setText(f"Linked to {day_lbl}")
                self._pin_btn.setToolTip(f"Click to remove reference from {day_lbl} (stays in Inbox)")
            else:
                self._pin_btn.setText(f"+ Link to {day_lbl}")
                self._pin_btn.setToolTip(f"Add a calendar reference on {day_lbl} (stays in Inbox)")
            self._pin_btn.show()

            self._complete_btn.setChecked(self._active_doc.completed)
            self._complete_btn.setText("Completed" if self._active_doc.completed else "Mark Done")
            self._complete_btn.setToolTip(
                "Reopen document back into Inbox"
                if self._active_doc.completed
                else "Mark document completed (removes from Inbox)"
            )
            self._complete_btn.show()
            self._export_btn.show()
            self._outline_btn.show()
        else:
            self._star_btn.hide()
            self._pin_btn.hide()
            self._complete_btn.hide()
            self._export_btn.hide()
            self._outline_btn.hide()
            self._outline_panel.hide()

    def _select_tab(self, doc_id: int) -> None:
        if doc_id == self._active_doc_id:
            return
        self.flush_pending_save()
        self.document_selected.emit(doc_id)

    def _make_sep(self) -> QFrame:
        sep = QFrame(self._toolbar)
        sep.setObjectName("toolbarSeparator")
        sep.setFixedSize(1, 22)
        return sep

    def _make_text_tool_btn(
        self,
        text: str,
        tooltip: str,
        *,
        checkable: bool = False,
        bold: bool = False,
        italic: bool = False,
        underline: bool = False,
        strike: bool = False,
        width: int = 32,
    ) -> QPushButton:
        btn = QPushButton(text, self._toolbar)
        btn.setObjectName("docToolButton")
        btn.setFixedSize(width, 32)
        btn.setCheckable(checkable)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        f = QFont(btn.font())
        f.setPointSize(11 if len(text) == 1 else 9)
        f.setBold(bold)
        f.setItalic(italic)
        f.setUnderline(underline)
        f.setStrikeOut(strike)
        btn.setFont(f)
        return btn

    def _make_icon_tool_btn(self, tooltip: str, *, checkable: bool = False) -> QPushButton:
        btn = QPushButton(self._toolbar)
        btn.setObjectName("docToolButton")
        btn.setFixedSize(32, 32)
        btn.setCheckable(checkable)
        btn.setIconSize(QSize(18, 18))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        return btn

    def set_center_page(self, centered: bool) -> None:
        self._editor.set_center_page(centered)

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        if palette.name == "dark" and self._active_highlight_color in {c for _, c in HIGHLIGHT_SWATCHES_LIGHT}:
            self._active_highlight_color = HIGHLIGHT_SWATCHES_DARK[0][1]
        elif palette.name == "light" and self._active_highlight_color in {c for _, c in HIGHLIGHT_SWATCHES_DARK}:
            self._active_highlight_color = HIGHLIGHT_SWATCHES_LIGHT[0][1]

        ic = palette.text_secondary
        self._back_btn.setIcon(chevron_left_icon(palette.now_line, 15))
        self._outline_btn.setIcon(outline_icon(ic, 14))
        self._text_color_btn.setIcon(text_color_icon(ic, self._active_text_color, 18))
        self._highlight_btn.setIcon(highlight_icon(ic, self._active_highlight_color, 18))
        self._check_btn.setIcon(checklist_icon(ic, 18))
        self._bullet_btn.setIcon(bullet_list_icon(ic, 18))
        self._number_btn.setIcon(numbered_list_icon(ic, 18))
        self._table_btn.setIcon(table_icon(ic, 18))
        self._image_btn.setIcon(image_icon(ic, 18))
        self._divider_btn.setIcon(divider_icon(ic, 18))
        self._align_left_btn.setIcon(align_icon(ic, "left", 18))
        self._align_center_btn.setIcon(align_icon(ic, "center", 18))
        self._align_right_btn.setIcon(align_icon(ic, "right", 18))
        self._clear_fmt_btn.setIcon(clear_format_icon(ic, 18))
        self._undo_btn.setIcon(undo_icon(ic, 18))
        self._redo_btn.setIcon(redo_icon(ic, 18))
        self._editor.apply_palette(palette)
        self._rebuild_tab_strip()
        self._update_footer_stats()
        if self._find_bar.isVisible() and self._find_matches:
            self._select_find_match(max(0, self._find_current_idx), scroll=False)

    def load_documents(
        self,
        target_date: date,
        tab_docs: list[Document],
        active_doc: Document | None,
    ) -> None:
        """Load the Document tabs and active rich Document (flushing any unsaved edits first)."""
        next_doc_id = active_doc.id if active_doc is not None else None
        if self._dirty and (next_doc_id != self._active_doc_id or target_date != self._target_date):
            self.flush_pending_save()

        # Keep live editor untouched if reloading the exact same active document while dirty
        if next_doc_id is not None and next_doc_id == self._active_doc_id and self._dirty:
            self._target_date = target_date
            self._active_doc = active_doc
            self._tab_docs = list(tab_docs)
            self._rebuild_tab_strip()
            return

        same_doc = (
            next_doc_id is not None
            and next_doc_id == self._active_doc_id
            and active_doc is not None
            and self._active_doc is not None
            and active_doc.content_html == self._active_doc.content_html
        )

        self._target_date = target_date
        self._active_doc = active_doc
        self._active_doc_id = next_doc_id
        self._tab_docs = list(tab_docs)
        self._rebuild_tab_strip()

        if same_doc:
            return

        self._loading = True
        try:
            content_html = active_doc.content_html if active_doc is not None else ""
            if content_html.strip():
                self._editor.setHtml(content_html)
                self._editor.apply_palette(self._palette)
            else:
                self._editor.clear()
                cur = self._editor.textCursor()
                bf = QTextBlockFormat()
                bf.setLineHeight(132.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                cur.setBlockFormat(bf)
                self._editor.setTextCursor(cur)
            self._dirty = False
            self._status_label.setText("")
            self._status_label.hide()
        finally:
            self._loading = False
        self._sync_toolbar_state()
        self._update_footer_stats()
        if self._find_bar.isVisible():
            self._run_find_search()

    def flush_pending_save(self) -> None:
        self._save_timer.stop()
        if not self._dirty:
            return
        self._dirty = False
        plain = self._editor.toPlainText()
        has_rich = self._editor.has_rich_structure()
        html = self._editor.toHtml() if (plain.strip() or has_rich) else ""
        if self._active_doc_id is None and not plain.strip() and not has_rich:
            self._status_label.setText("")
            self._status_label.hide()
            return
        self.document_saved.emit(self._active_doc_id, self._target_date, html, plain, has_rich)
        if plain.strip() or has_rich:
            self._status_label.setText("Saved")
            self._status_label.show()
            QTimer.singleShot(1800, self._clear_saved_badge)
        else:
            self._status_label.setText("")
            self._status_label.hide()

    def _clear_saved_badge(self) -> None:
        if not self._dirty and self._status_label.text() == "Saved":
            self._status_label.setText("")
            self._status_label.hide()

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self._dirty = True
        self._status_label.setText("Saving…")
        self._status_label.show()
        self._save_timer.start()
        self._stats_timer.start()
        if self._find_bar.isVisible():
            self._run_find_search()

    def _on_style_selected(self, index: int) -> None:
        style_id = self._style_combo.itemData(index)
        if isinstance(style_id, str):
            self._editor.apply_block_style(style_id)

    def _on_size_selected(self, index: int) -> None:
        pt = self._size_combo.itemData(index)
        if isinstance(pt, int):
            self._editor.set_font_size(pt)

    def _sync_toolbar_state(self) -> None:
        cur = self._editor.textCursor()
        cf = cur.charFormat()
        block = cur.block()

        style_id = self._editor.current_block_style_id()
        idx = self._style_combo.findData(style_id)
        if idx >= 0 and idx != self._style_combo.currentIndex():
            self._style_combo.blockSignals(True)
            self._style_combo.setCurrentIndex(idx)
            self._style_combo.blockSignals(False)

        pt = int(round(cf.fontPointSize())) if cf.fontPointSize() > 0 else 11
        sz_idx = self._size_combo.findData(pt)
        if sz_idx >= 0 and sz_idx != self._size_combo.currentIndex():
            self._size_combo.blockSignals(True)
            self._size_combo.setCurrentIndex(sz_idx)
            self._size_combo.blockSignals(False)

        self._bold_btn.setChecked(cf.fontWeight() >= QFont.Weight.DemiBold)
        self._italic_btn.setChecked(cf.fontItalic())
        self._underline_btn.setChecked(cf.fontUnderline())
        self._strike_btn.setChecked(cf.fontStrikeOut())
        self._code_btn.setChecked(cf.fontFixedPitch())

        is_check = _is_checklist_block(block)
        lst = cur.currentList()
        self._check_btn.setChecked(is_check)
        self._bullet_btn.setChecked(
            lst is not None and not is_check and lst.format().style() == QTextListFormat.Style.ListDisc
        )
        self._number_btn.setChecked(
            lst is not None and not is_check and lst.format().style() == QTextListFormat.Style.ListDecimal
        )

        # Sync Left / Center / Right alignment toggle buttons
        align = cur.blockFormat().alignment()
        is_center = bool(align & Qt.AlignmentFlag.AlignHCenter)
        is_right = bool(align & Qt.AlignmentFlag.AlignRight)
        self._align_center_btn.setChecked(is_center)
        self._align_right_btn.setChecked(is_right)
        self._align_left_btn.setChecked(not is_center and not is_right)

        # Show & sync contextual Table Design / Sizing bar when cursor is inside a table
        table = cur.currentTable()
        if table is not None:
            self._table_bar.show()
            design_id = self._editor.detect_table_design(table)
            d_idx = self._table_design_combo.findData(design_id)
            if d_idx >= 0 and d_idx != self._table_design_combo.currentIndex():
                self._table_design_combo.blockSignals(True)
                self._table_design_combo.setCurrentIndex(d_idx)
                self._table_design_combo.blockSignals(False)

            cur_w = self._editor.get_table_width_percent(table)
            nearest_w = min(TABLE_WIDTH_OPTIONS, key=lambda o: abs(o[1] - cur_w))[1]
            w_idx = self._table_width_combo.findData(nearest_w)
            if w_idx >= 0 and w_idx != self._table_width_combo.currentIndex():
                self._table_width_combo.blockSignals(True)
                self._table_width_combo.setCurrentIndex(w_idx)
                self._table_width_combo.blockSignals(False)

            cur_pad = self._editor.get_table_density(table)
            nearest_p = min(TABLE_DENSITY_OPTIONS, key=lambda o: abs(o[1] - cur_pad))[1]
            p_idx = self._table_size_combo.findData(nearest_p)
            if p_idx >= 0 and p_idx != self._table_size_combo.currentIndex():
                self._table_size_combo.blockSignals(True)
                self._table_size_combo.setCurrentIndex(p_idx)
                self._table_size_combo.blockSignals(False)
        else:
            self._table_bar.hide()

    def _on_table_design_selected(self, index: int) -> None:
        design_id = self._table_design_combo.itemData(index)
        if isinstance(design_id, str):
            self._editor.apply_table_design(design_id)

    def _on_table_width_selected(self, index: int) -> None:
        wpct = self._table_width_combo.itemData(index)
        if isinstance(wpct, int):
            self._editor.set_table_width_percent(None, float(wpct))

    def _on_table_size_selected(self, index: int) -> None:
        pad = self._table_size_combo.itemData(index)
        if isinstance(pad, float):
            self._editor.set_table_density(pad)

    def _open_cell_shading_menu(self) -> None:
        menu = QMenu(self)
        panel = QWidget(menu)
        vbox = QVBoxLayout(panel)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        lbl = QLabel("CELL SHADING", panel)
        lbl.setObjectName("sectionLabel")
        vbox.addWidget(lbl)

        swatches = HIGHLIGHT_SWATCHES_DARK if self._palette.name == "dark" else HIGHLIGHT_SWATCHES_LIGHT
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, hex_c) in enumerate(swatches):
            btn = QPushButton(panel)
            btn.setFixedSize(26, 22)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_c}; border: 1px solid {self._palette.border}; border-radius: 5px; }}"
                f"QPushButton:hover {{ border: 2px solid {self._palette.text_primary}; }}"
            )
            btn.clicked.connect(lambda _=False, c=hex_c, m=menu: (m.close(), self._editor.set_current_cell_shading(c)))
            grid.addWidget(btn, i // 3, i % 3)
        vbox.addLayout(grid)

        clear_btn = QPushButton("No Fill", panel)
        clear_btn.setObjectName("ghostButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(lambda: (menu.close(), self._editor.set_current_cell_shading(None)))
        vbox.addWidget(clear_btn)

        act = QWidgetAction(menu)
        act.setDefaultWidget(panel)
        menu.addAction(act)
        menu.exec(self._cell_color_btn.mapToGlobal(self._cell_color_btn.rect().bottomLeft()))

    # --- Popover Menus ---

    def _open_text_color_menu(self) -> None:
        menu = QMenu(self)
        panel = QWidget(menu)
        vbox = QVBoxLayout(panel)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        lbl = QLabel("TEXT COLOR", panel)
        lbl.setObjectName("sectionLabel")
        vbox.addWidget(lbl)

        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, hex_c) in enumerate(TEXT_COLOR_SWATCHES):
            btn = QPushButton(panel)
            btn.setFixedSize(24, 24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_c}; border: 1px solid {self._palette.border}; border-radius: 12px; }}"
                f"QPushButton:hover {{ border: 2px solid {self._palette.text_primary}; }}"
            )
            btn.clicked.connect(lambda _=False, c=hex_c, m=menu: self._apply_text_color(c, m))
            grid.addWidget(btn, i // 5, i % 5)
        vbox.addLayout(grid)

        row = QHBoxLayout()
        row.setSpacing(6)
        reset_btn = QPushButton("Default", panel)
        reset_btn.setObjectName("ghostButton")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.clicked.connect(lambda: self._apply_text_color(None, menu))
        row.addWidget(reset_btn)

        custom_btn = QPushButton("Custom…", panel)
        custom_btn.setObjectName("ghostButton")
        custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        custom_btn.clicked.connect(lambda: self._pick_custom_text_color(menu))
        row.addWidget(custom_btn)
        vbox.addLayout(row)

        act = QWidgetAction(menu)
        act.setDefaultWidget(panel)
        menu.addAction(act)
        menu.exec(self._text_color_btn.mapToGlobal(self._text_color_btn.rect().bottomLeft()))

    def _apply_text_color(self, color_hex: str | None, menu: QMenu) -> None:
        menu.close()
        if color_hex:
            self._active_text_color = color_hex
            self._text_color_btn.setIcon(text_color_icon(self._palette.text_secondary, color_hex, 18))
        self._editor.set_text_color(color_hex)

    def _pick_custom_text_color(self, menu: QMenu) -> None:
        menu.close()
        chosen = QColorDialog.getColor(QColor(self._active_text_color), self, "Choose Text Color")
        if chosen.isValid():
            hex_c = chosen.name()
            self._active_text_color = hex_c
            self._text_color_btn.setIcon(text_color_icon(self._palette.text_secondary, hex_c, 18))
            self._editor.set_text_color(hex_c)

    def _open_highlight_menu(self) -> None:
        menu = QMenu(self)
        panel = QWidget(menu)
        vbox = QVBoxLayout(panel)
        vbox.setContentsMargins(10, 10, 10, 10)
        vbox.setSpacing(8)

        lbl = QLabel("HIGHLIGHT", panel)
        lbl.setObjectName("sectionLabel")
        vbox.addWidget(lbl)

        swatches = HIGHLIGHT_SWATCHES_DARK if self._palette.name == "dark" else HIGHLIGHT_SWATCHES_LIGHT
        grid = QGridLayout()
        grid.setSpacing(6)
        for i, (name, hex_c) in enumerate(swatches):
            btn = QPushButton(panel)
            btn.setFixedSize(26, 22)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(name)
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_c}; border: 1px solid {self._palette.border}; border-radius: 5px; }}"
                f"QPushButton:hover {{ border: 2px solid {self._palette.text_primary}; }}"
            )
            btn.clicked.connect(lambda _=False, c=hex_c, m=menu: self._apply_highlight_color(c, m))
            grid.addWidget(btn, i // 3, i % 3)
        vbox.addLayout(grid)

        clear_btn = QPushButton("No Highlight", panel)
        clear_btn.setObjectName("ghostButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(lambda: self._apply_highlight_color(None, menu))
        vbox.addWidget(clear_btn)

        act = QWidgetAction(menu)
        act.setDefaultWidget(panel)
        menu.addAction(act)
        menu.exec(self._highlight_btn.mapToGlobal(self._highlight_btn.rect().bottomLeft()))

    def _apply_highlight_color(self, color_hex: str | None, menu: QMenu) -> None:
        menu.close()
        if color_hex:
            self._active_highlight_color = color_hex
            self._highlight_btn.setIcon(highlight_icon(self._palette.text_secondary, color_hex, 18))
        self._editor.set_highlight_color(color_hex)

    def _open_table_picker(self) -> None:
        menu = QMenu(self)
        picker = TableSizePickerWidget(self._palette, menu)

        def _on_pick(rows: int, cols: int) -> None:
            menu.close()
            self._editor.insert_styled_table(rows, cols)

        picker.table_chosen.connect(_on_pick)
        act = QWidgetAction(menu)
        act.setDefaultWidget(picker)
        menu.addAction(act)
        menu.exec(self._table_btn.mapToGlobal(self._table_btn.rect().bottomLeft()))

    def _set_alignment(self, flag: Qt.AlignmentFlag) -> None:
        self._editor.set_line_alignment(flag)
        self._sync_toolbar_state()
