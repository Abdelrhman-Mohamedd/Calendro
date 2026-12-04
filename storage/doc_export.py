"""Zero-dependency exporters for Calendro rich Documents (PDF via QPdfWriter and GitHub-Flavored Markdown)."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QMarginsF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPageLayout,
    QPageSize,
    QPdfWriter,
    QTextBlock,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextListFormat,
    QTextTable,
)

from ui.rich_day_editor import (
    TABLE_DESIGNS,
    _EmojiHighlighter,
    _is_checklist_block,
    _is_divider_block,
    _is_quote_block,
    _resolve_working_emoji_font,
)
from ui.styles import LIGHT_THEME


def sanitize_export_filename(title: str, extension: str) -> str:
    """Turn a document title into a clean cross-platform filename."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", title).strip()
    cleaned = re.sub(r"\s+", "-", cleaned)
    cleaned = cleaned.strip(".-")[:60]
    stem = cleaned or "calendro-document"
    ext = extension.lstrip(".")
    return f"{stem}.{ext}"


_MONO_FAMILIES = (
    "jetbrains mono",
    "cascadia code",
    "consolas",
    "monospace",
    "courier",
    "fira code",
    "sf mono",
    "menlo",
)


def _is_code_char_format(cf: QTextCharFormat) -> bool:
    if cf.fontFixedPitch():
        return True
    families = [str(f).lower() for f in (cf.fontFamilies() or [])]
    if not families:
        fam = cf.font().family().lower()
        if fam:
            families.append(fam)
    return any(any(m in fam for m in _MONO_FAMILIES) for fam in families)


def _format_block_inline_markdown(
    block: QTextBlock,
    *,
    skip_checked_strike: bool = False,
    skip_quote_italic: bool = False,
) -> str:
    """Serialize a QTextBlock's text fragments into clean Markdown inline syntax."""
    parts: list[str] = []
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.isValid():
            cf = frag.charFormat()
            if cf.isImageFormat():
                img_name = cf.toImageFormat().name().strip()
                if img_name:
                    parts.append(f"![image]({img_name})")
                it += 1
                continue
            text = frag.text().replace("\u2028", "\n").replace("\ufffc", "")
            if text:
                is_code = _is_code_char_format(cf)
                is_bold = cf.fontWeight() >= QFont.Weight.DemiBold
                is_italic = cf.fontItalic() and not skip_quote_italic
                is_strike = cf.fontStrikeOut() and not skip_checked_strike

                # Keep surrounding whitespace outside Markdown delimiters
                lead = len(text) - len(text.lstrip(" "))
                trail = len(text) - len(text.rstrip(" "))
                core = text.strip(" ")
                if not core:
                    parts.append(text)
                else:
                    prefix = text[:lead]
                    suffix = text[len(text) - trail :] if trail > 0 else ""
                    if is_code:
                        core = f"`{core}`"
                    else:
                        if is_strike:
                            core = f"~~{core}~~"
                        if is_bold and is_italic:
                            core = f"***{core}***"
                        elif is_bold:
                            core = f"**{core}**"
                        elif is_italic:
                            core = f"*{core}*"
                    parts.append(f"{prefix}{core}{suffix}")
        it += 1
    return "".join(parts)


def _format_cell_markdown(table: QTextTable, row: int, col: int) -> str:
    cell = table.cellAt(row, col)
    block = cell.firstCursorPosition().block()
    end_block = cell.lastCursorPosition().block()
    lines: list[str] = []
    while block.isValid():
        # Header cells are auto-bolded by table styling; keep header text clean without redundant **
        if row == 0:
            txt = block.text().strip()
        else:
            txt = _format_block_inline_markdown(block).strip()
        if txt:
            lines.append(txt.replace("|", "\\|"))
        if block == end_block:
            break
        block = block.next()
    return " ".join(lines)


def qtextdocument_to_markdown(doc: QTextDocument) -> str:
    """Convert a QTextDocument (headings, checklists, lists, quotes, dividers, tables) into clean Markdown."""
    out_lines: list[str] = []
    emitted_tables: set[int] = set()
    numbered_counter = 0

    block = doc.begin()
    while block.isValid():
        cur = QTextCursor(block)
        table = cur.currentTable()
        if table is not None:
            numbered_counter = 0
            tid = id(table)
            if tid not in emitted_tables:
                emitted_tables.add(tid)
                rows = table.rows()
                cols = table.columns()
                if rows > 0 and cols > 0:
                    if out_lines and out_lines[-1] != "":
                        out_lines.append("")
                    header = [_format_cell_markdown(table, 0, c) for c in range(cols)]
                    out_lines.append("| " + " | ".join(header) + " |")
                    out_lines.append("| " + " | ".join("---" for _ in range(cols)) + " |")
                    for r in range(1, rows):
                        row_vals = [_format_cell_markdown(table, r, c) for c in range(cols)]
                        out_lines.append("| " + " | ".join(row_vals) + " |")
                    out_lines.append("")
            block = block.next()
            continue

        if _is_divider_block(block):
            numbered_counter = 0
            if out_lines and out_lines[-1] != "":
                out_lines.append("")
            out_lines.append("---")
            out_lines.append("")
            block = block.next()
            continue

        bf = block.blockFormat()
        heading_level = bf.headingLevel()
        if heading_level > 0:
            numbered_counter = 0
            text = block.text().strip()
            if text:
                if out_lines and out_lines[-1] != "":
                    out_lines.append("")
                out_lines.append(f"{'#' * min(3, heading_level)} {text}")
                out_lines.append("")
            block = block.next()
            continue

        if _is_checklist_block(block):
            numbered_counter = 0
            checked = bf.marker() == QTextBlockFormat.MarkerType.Checked
            mark = "x" if checked else " "
            body = _format_block_inline_markdown(block, skip_checked_strike=checked).strip()
            out_lines.append(f"- [{mark}] {body}")
            block = block.next()
            continue

        tlist = block.textList()
        if tlist is not None:
            body = _format_block_inline_markdown(block).strip()
            if tlist.format().style() == QTextListFormat.Style.ListDecimal:
                numbered_counter += 1
                out_lines.append(f"{numbered_counter}. {body}")
            else:
                numbered_counter = 0
                out_lines.append(f"- {body}")
            block = block.next()
            continue

        numbered_counter = 0
        if _is_quote_block(block):
            body = _format_block_inline_markdown(block, skip_quote_italic=True).strip()
            out_lines.append(f"> {body}")
            block = block.next()
            continue

        body = _format_block_inline_markdown(block).rstrip()
        if body:
            out_lines.append(body)
        elif out_lines and out_lines[-1] != "":
            out_lines.append("")
        block = block.next()

    # Trim leading/trailing blank lines
    while out_lines and out_lines[0] == "":
        out_lines.pop(0)
    while out_lines and out_lines[-1] == "":
        out_lines.pop()

    return "\n".join(out_lines) + ("\n" if out_lines else "")


def export_document_to_markdown(content_html: str, destination: Path | str) -> Path:
    """Export rich Document HTML to a clean UTF-8 .md file."""
    doc = QTextDocument()
    if content_html.strip():
        doc.setHtml(content_html)
    md_text = qtextdocument_to_markdown(doc)
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(md_text, encoding="utf-8")
    return dest


def _resolve_pdf_emoji_font() -> str | None:
    """Pick a vector-outline emoji font that QPdfWriter embeds cleanly as crisp PDF glyphs."""
    from PySide6.QtGui import QFontDatabase

    families = set(QFontDatabase.families())
    for candidate in ("Noto Emoji", "Symbola", "Segoe UI Symbol"):
        if candidate in families:
            return candidate
    return _resolve_working_emoji_font()


def _prepare_print_document(content_html: str) -> QTextDocument:
    """Build a crisp light-theme print QTextDocument with readable ink, tables, and emojis."""
    doc = QTextDocument()
    base_font = QFont()
    base_font.setFamilies(["Inter", "Segoe UI", "Cantarell", "Noto Sans", "sans-serif"])
    base_font.setPointSize(11)
    doc.setDefaultFont(base_font)
    doc.setDefaultStyleSheet(
        """
        li.unchecked::marker { content: "☐  "; }
        li.checked::marker { content: "☑  "; }
        hr { height: 1px; border: none; background-color: #D4D7DF; }
        a { color: #0BB5B5; }
        """
    )

    if content_html.strip():
        doc.setHtml(content_html)

    # Map dark-theme table fills/borders to crisp light print colors and heal white-on-white text
    known_dark_to_light = {}
    for _did, _lbl, dh, lh, ds, ls, db, lb, _bw in TABLE_DESIGNS:
        known_dark_to_light[dh.lower()] = lh
        if ds and ls:
            known_dark_to_light[ds.lower()] = ls
        known_dark_to_light[db.lower()] = lb
    clear_set = set(known_dark_to_light.keys()) | set(known_dark_to_light.values())

    for frame in doc.rootFrame().childFrames():
        if isinstance(frame, QTextTable):
            tfmt = frame.format()
            bhex = tfmt.borderBrush().color().name().lower()
            if bhex in known_dark_to_light:
                tfmt.setBorderBrush(QBrush(QColor(known_dark_to_light[bhex])))
            elif tfmt.border() > 0:
                tfmt.setBorderBrush(QBrush(QColor(LIGHT_THEME.border)))
            frame.setFormat(tfmt)

            for r in range(frame.rows()):
                for c in range(frame.columns()):
                    cell = frame.cellAt(r, c)
                    cfmt = cell.format().toTableCellFormat()
                    if cfmt.background().style() != Qt.BrushStyle.NoBrush:
                        bg_hex = cfmt.background().color().name().lower()
                        if bg_hex in known_dark_to_light:
                            cfmt.setBackground(QBrush(QColor(known_dark_to_light[bg_hex])))
                            cell.setFormat(cfmt)
                    elif r == 0:
                        cfmt.setBackground(QBrush(QColor("#F2F3F5")))
                        cell.setFormat(cfmt)

                    # Clear any baked dark block/fragment backgrounds inside table cells so the cell fill shows cleanly
                    blk = cell.firstCursorPosition().block()
                    end_blk = cell.lastCursorPosition().block()
                    while blk.isValid():
                        bbf = blk.blockFormat()
                        if bbf.background().style() != Qt.BrushStyle.NoBrush:
                            updated_bbf = QTextBlockFormat(bbf)
                            updated_bbf.clearBackground()
                            bcur = QTextCursor(blk)
                            bcur.setBlockFormat(updated_bbf)
                        if blk == end_blk:
                            break
                        blk = blk.next()

    # Heal neutral white/near-white text & dark highlight/code pills for clean white-paper printing
    healed_lists: set[int] = set()
    block = doc.begin()
    while block.isValid():
        tlist = block.textList()
        if tlist is not None and id(tlist) not in healed_lists:
            healed_lists.add(id(tlist))
            tlf = tlist.format()
            if tlf.foreground().style() != Qt.BrushStyle.NoBrush:
                lfg = tlf.foreground().color()
                if lfg.name().lower() == "#f2f2f4" or (lfg.hsvSaturation() <= 28 and lfg.value() >= 205):
                    tlf.setForeground(QBrush(QColor("#16171A")))
                    tlist.setFormat(tlf)

        bbf = block.blockFormat()
        if bbf.background().style() != Qt.BrushStyle.NoBrush:
            bbg = bbf.background().color()
            if bbg.name().lower() in clear_set or bbg.value() < 80:
                updated_bbf = QTextBlockFormat(bbf)
                updated_bbf.clearBackground()
                bcur = QTextCursor(block)
                bcur.setBlockFormat(updated_bbf)

        if block.blockFormat().marker() == QTextBlockFormat.MarkerType.Checked:
            cur = QTextCursor(block)
            cur.select(QTextCursor.SelectionType.BlockUnderCursor)
            cf = QTextCharFormat()
            cf.setForeground(QBrush(QColor("#7A7F8B")))
            cf.setFontStrikeOut(True)
            cur.mergeCharFormat(cf)
        else:
            bcf = block.charFormat()
            if bcf.foreground().style() != Qt.BrushStyle.NoBrush:
                bfg = bcf.foreground().color()
                if bfg.name().lower() == "#f2f2f4" or (bfg.hsvSaturation() <= 28 and bfg.value() >= 205):
                    updated_bcf = QTextCharFormat(bcf)
                    updated_bcf.setForeground(QBrush(QColor("#16171A")))
                    bcur = QTextCursor(block)
                    bcur.setBlockCharFormat(updated_bcf)

            it = block.begin()
            while not it.atEnd():
                frag = it.fragment()
                if frag.isValid():
                    fcf = frag.charFormat()
                    if fcf.isImageFormat():
                        img_fmt = fcf.toImageFormat()
                        w = img_fmt.width()
                        h = img_fmt.height()
                        max_pdf_w = 540.0
                        if w > max_pdf_w and h > 0:
                            scale = max_pdf_w / w
                            img_fmt.setWidth(max_pdf_w)
                            img_fmt.setHeight(h * scale)
                            fcur = QTextCursor(doc)
                            fcur.setPosition(frag.position())
                            fcur.setPosition(frag.position() + frag.length(), QTextCursor.MoveMode.KeepAnchor)
                            fcur.setCharFormat(img_fmt)
                        it += 1
                        continue
                    changed = False
                    updated = QTextCharFormat(fcf)
                    if fcf.foreground().style() != Qt.BrushStyle.NoBrush:
                        fg = fcf.foreground().color()
                        if fg.name().lower() == "#f2f2f4" or (fg.hsvSaturation() <= 28 and fg.value() >= 205):
                            updated.setForeground(QBrush(QColor("#16171A")))
                            changed = True
                        elif fg.name().lower() == "#12f3f3":
                            # Deepen bright neon cyan slightly so it reads sharply on white paper
                            updated.setForeground(QBrush(QColor("#098E8E")))
                            changed = True
                    if fcf.background().style() != Qt.BrushStyle.NoBrush:
                        bg = fcf.background().color()
                        if _is_code_char_format(fcf):
                            updated.setBackground(QBrush(QColor("#F2F3F5")))
                            changed = True
                        elif bg.name().lower() in clear_set or bg.value() < 80:
                            updated.clearBackground()
                            changed = True
                    if changed:
                        fcur = QTextCursor(doc)
                        fcur.setPosition(frag.position())
                        fcur.setPosition(frag.position() + frag.length(), QTextCursor.MoveMode.KeepAnchor)
                        fcur.setCharFormat(updated)
                it += 1
        block = block.next()

    emoji_family = _resolve_pdf_emoji_font()
    if emoji_family:
        # Keep highlighter parented to doc and rehighlight synchronously before print_()
        hl = _EmojiHighlighter(doc, emoji_family)
        hl.rehighlight()

    return doc


def export_document_to_pdf(
    content_html: str,
    title: str,
    destination: Path | str,
) -> Path:
    """Export rich Document HTML to a crisp A4 PDF using Qt's native QPdfWriter."""
    dest = Path(destination)
    dest.parent.mkdir(parents=True, exist_ok=True)

    doc = _prepare_print_document(content_html)
    pdf = QPdfWriter(str(dest))
    pdf.setTitle(title or "Calendro Document")
    pdf.setCreator("Calendro")
    pdf.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    pdf.setPageMargins(QMarginsF(16.0, 16.0, 16.0, 16.0), QPageLayout.Unit.Millimeter)
    doc.print_(pdf)
    return dest

