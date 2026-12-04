"""Tests for zero-dependency Markdown parsing and rich editor Markdown conversion."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QFont, QKeyEvent, QTextBlockFormat, QTextTable
from PySide6.QtWidgets import QApplication

from core.markdown_parser import looks_like_markdown, parse_inline_markdown, parse_markdown
from ui.rich_day_editor import RichTextEdit


def test_markdown_parser_blocks_and_inline_spans() -> None:
    sample = """# Things to Deal With
1. Security+ Exam
2. Graduation Project
---
## 1. Security+ Exam
- [ ] Finish all 26 sections
- [x] Complete **SRS** *reports* ~~old~~ `v1`
> Remember to sleep

| Date | Task |
| --- | --- |
| Saturday 5/12 | Blockchain Exam |
| Tuesday 8/12 | CPS Project Discussion |
"""
    assert looks_like_markdown(sample) is True
    assert looks_like_markdown("Just a plain sentence with snake_case_name.") is False

    blocks = parse_markdown(sample)
    kinds = [b.kind for b in blocks]
    assert kinds == [
        "heading",
        "numbered",
        "numbered",
        "divider",
        "heading",
        "checklist",
        "checklist",
        "quote",
        "table",
    ]
    assert blocks[0].level == 1
    assert blocks[4].level == 2
    assert blocks[5].checked is False
    assert blocks[6].checked is True

    # Inline formatting on the checked item
    spans = blocks[6].spans
    assert any(s.text == "SRS" and s.bold for s in spans)
    assert any(s.text == "reports" and s.italic for s in spans)
    assert any(s.text == "old" and s.strike for s in spans)
    assert any(s.text == "v1" and s.code for s in spans)

    # Table structure
    table_block = blocks[-1]
    assert len(table_block.table_rows) == 3
    assert table_block.table_rows[0][0][0].text == "Date"
    assert table_block.table_rows[2][1][0].text == "CPS Project Discussion"


def test_parse_inline_markdown_does_not_trigger_on_snake_case() -> None:
    spans = parse_inline_markdown("my_var_name and **bold** and *italics*")
    assert spans[0].text == "my_var_name and "
    assert spans[0].italic is False
    assert spans[1].text == "bold" and spans[1].bold is True
    assert spans[3].text == "italics" and spans[3].italic is True


def test_rich_editor_live_markdown_typing_and_paste() -> None:
    app = QApplication.instance() or QApplication([])
    ed = RichTextEdit()
    ed.show()
    app.processEvents()

    def _type_text(s: str) -> None:
        for ch in s:
            key = Qt.Key.Key_Space if ch == " " else Qt.Key.Key_unknown
            ev = QKeyEvent(QKeyEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, ch)
            ed.keyPressEvent(ev)

    # 1. Live H1 heading via "# "
    _type_text("# Hello World")
    b0 = ed.document().begin()
    assert b0.text() == "Hello World"
    assert b0.blockFormat().headingLevel() == 1

    # Enter drops back to normal, then live inline **bold**, *italic*, ~~strike~~, `code`
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))
    _type_text("Normal **bold** and *italic* and ~~gone~~ and `code` tail")
    b1 = b0.next()
    assert b1.text() == "Normal bold and italic and gone and code tail"

    # Verify character formats along b1
    cur = ed.textCursor()
    cur.setPosition(b1.position() + len("Normal ") + 2)
    assert cur.charFormat().fontWeight() >= QFont.Weight.Bold
    cur.setPosition(b1.position() + len("Normal bold and ") + 2)
    assert cur.charFormat().fontItalic() is True
    cur.setPosition(b1.position() + len("Normal bold and italic and ") + 2)
    assert cur.charFormat().fontStrikeOut() is True
    cur.setPosition(b1.position() + len("Normal bold and italic and gone and ") + 2)
    assert cur.charFormat().fontFixedPitch() is True
    cur.setPosition(b1.position() + len(b1.text()) - 1)
    assert cur.charFormat().fontFixedPitch() is False

    # 2. Live checklist via "- [ ] " and "- [x] "
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))
    _type_text("- [ ] Open item")
    b_open = ed.textCursor().block()
    assert b_open.text() == "Open item"
    assert b_open.blockFormat().marker() == QTextBlockFormat.MarkerType.Unchecked

    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))
    # Exit checklist and test [x] checked shortcut directly
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier, "\r"))
    _type_text("[x] Done item")
    b_done = ed.textCursor().block()
    assert b_done.text() == "Done item"
    assert b_done.blockFormat().marker() == QTextBlockFormat.MarkerType.Checked

    # 3. Paste full Markdown document via QMimeData -> converts headings, checkboxes, divider, table!
    ed2 = RichTextEdit()
    mime = QMimeData()
    mime.setText(
        "# Study Plan\n"
        "- [ ] Section 1\n"
        "- [x] **Done** item\n"
        "---\n"
        "| Date | Exam |\n"
        "| --- | --- |\n"
        "| Sat 5/12 | Blockchain |\n"
    )
    ed2.insertFromMimeData(mime)

    doc = ed2.document()
    assert doc.begin().text() == "Study Plan"
    assert doc.begin().blockFormat().headingLevel() == 1

    markers = []
    blk = doc.begin()
    while blk.isValid():
        if blk.blockFormat().marker() != QTextBlockFormat.MarkerType.NoMarker:
            markers.append((blk.text(), blk.blockFormat().marker()))
        blk = blk.next()
    assert markers == [
        ("Section 1", QTextBlockFormat.MarkerType.Unchecked),
        ("Done item", QTextBlockFormat.MarkerType.Checked),
    ]

    tables = [f for f in doc.rootFrame().childFrames() if isinstance(f, QTextTable)]
    assert len(tables) == 1
    assert tables[0].rows() == 2
    assert tables[0].columns() == 2
    assert tables[0].cellAt(1, 1).firstCursorPosition().block().text() == "Blockchain"


def test_rich_editor_line_alignment_buttons_and_shortcuts() -> None:
    from ui.rich_day_editor import RichDayDocumentWidget

    app = QApplication.instance() or QApplication([])
    doc_w = RichDayDocumentWidget()
    ed = doc_w.editor
    doc_w.show()
    app.processEvents()

    ed.insertPlainText("Centered Title")
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier))
    assert bool(ed.alignment() & Qt.AlignmentFlag.AlignHCenter)
    assert doc_w._align_center_btn.isChecked() is True
    assert doc_w._align_left_btn.isChecked() is False

    # Applying H1 preserves Center alignment
    ed.apply_block_style("h1")
    assert bool(ed.textCursor().blockFormat().alignment() & Qt.AlignmentFlag.AlignHCenter)

    # New line -> Right align via Ctrl+R
    ed.textCursor().insertBlock()
    ed.insertPlainText("Right aligned line")
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_R, Qt.KeyboardModifier.ControlModifier))
    assert bool(ed.alignment() & Qt.AlignmentFlag.AlignRight)
    assert doc_w._align_right_btn.isChecked() is True

    # New line -> Left align via Ctrl+L
    ed.textCursor().insertBlock()
    ed.insertPlainText("Left aligned line")
    ed.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier))
    assert bool(ed.alignment() & Qt.AlignmentFlag.AlignLeft)
    assert doc_w._align_left_btn.isChecked() is True


def test_rich_editor_resolves_working_emoji_font_and_preserves_emoji_text() -> None:
    from ui.rich_day_editor import _resolve_working_emoji_font

    app = QApplication.instance() or QApplication([])
    fam = _resolve_working_emoji_font()
    assert fam is not None

    ed = RichTextEdit()
    ed.show()
    ed.insert_markdown("## 1. 🔐 Security+ Exam\n- [ ] 🎓 Graduation Project")
    app.processEvents()
    assert "🔐" in ed.toPlainText()
    assert "🎓" in ed.toPlainText()
    assert ed._emoji_highlighter is not None


def test_table_designs_sizing_column_widths_and_contextual_bar() -> None:
    from PySide6.QtGui import QTextCursor
    from ui.rich_day_editor import RichDayDocumentWidget
    from ui.styles import DARK_THEME, LIGHT_THEME

    app = QApplication.instance() or QApplication([])
    doc_w = RichDayDocumentWidget()
    doc_w.apply_palette(DARK_THEME)
    doc_w.show()
    ed = doc_w.editor
    app.processEvents()

    # Outside a table, contextual Table Tools bar stays hidden
    assert doc_w._table_bar.isHidden() is True

    tbl = ed.insert_styled_table(3, 2)
    app.processEvents()
    assert doc_w._table_bar.isHidden() is False

    # Apply Cyan Accent design, 65% table width, Spacious cell padding, 30/70 column widths
    ed.apply_table_design("cyan", tbl)
    assert ed.detect_table_design(tbl) == "cyan"

    ed.set_table_width_percent(tbl, 65.0)
    assert abs(ed.get_table_width_percent(tbl) - 65.0) < 0.5

    ed.set_table_density(13.0, tbl)
    assert abs(ed.get_table_density(tbl) - 13.0) < 0.1

    ed.set_table_column_widths(tbl, [30.0, 70.0])
    pcts = ed._table_column_percents(tbl)
    assert abs(pcts[0] - 30.0) < 0.5 and abs(pcts[1] - 70.0) < 0.5

    # Equalize snaps back to 50/50
    ed.equalize_table_columns(tbl)
    eq = ed._table_column_percents(tbl)
    assert abs(eq[0] - 50.0) < 0.5 and abs(eq[1] - 50.0) < 0.5

    # Add/delete rows and columns preserve design
    ed.apply_table_design("striped", tbl)
    ed.add_table_row()
    assert tbl.rows() == 4
    assert ed.detect_table_design(tbl) == "striped"
    ed.add_table_column()
    assert tbl.columns() == 3
    ed.delete_table_column()
    assert tbl.columns() == 2
    ed.delete_table_row()
    assert tbl.rows() == 3

    # Switching Light <-> Dark keeps design intact
    doc_w.apply_palette(LIGHT_THEME)
    assert ed.detect_table_design(tbl) == "striped"
    ed.apply_table_design("borderless", tbl)
    assert ed.detect_table_design(tbl) == "borderless"
    assert tbl.format().border() == 0.0

    # Moving cursor outside table hides the contextual bar
    cur = QTextCursor(ed.document().lastBlock())
    cur.movePosition(QTextCursor.MoveOperation.EndOfBlock)
    ed.setTextCursor(cur)
    app.processEvents()
    assert doc_w._table_bar.isHidden() is True


def test_dark_saved_docs_do_not_stay_white_in_light_theme() -> None:
    from PySide6.QtCore import Qt
    from ui.styles import DARK_THEME, LIGHT_THEME

    app = QApplication.instance() or QApplication([])
    ed = RichTextEdit()
    ed.apply_palette(DARK_THEME)
    ed.insertPlainText("Normal dark text")
    saved_dark = ed.toHtml()
    # Reload in dark mode and save again -> must NOT bake #f2f2f4 into HTML
    ed.setHtml(saved_dark)
    ed.apply_palette(DARK_THEME)
    resaved_dark = ed.toHtml()
    assert "#f2f2f4" not in resaved_dark.lower()

    # Even legacy HTML with baked white #f2f2f4 heals automatically on Light theme,
    # while deliberate accent colors (e.g. #f87171 Rose) stay preserved!
    legacy_html = (
        '<p><span style="color:#f2f2f4;">Legacy white text</span> '
        '<span style="color:#f87171;">Accent rose</span></p>'
    )
    ed.setHtml(legacy_html)
    ed.apply_palette(LIGHT_THEME)
    b = ed.document().begin()
    frags = []
    it = b.begin()
    while not it.atEnd():
        f = it.fragment()
        if f.isValid():
            frags.append((f.text(), f.charFormat().foreground().style(), f.charFormat().foreground().color().name().lower()))
        it += 1
    assert any("Legacy white text" in t and st == Qt.BrushStyle.NoBrush for t, st, _c in frags)
    assert any("Accent rose" in t and c == "#f87171" for t, _st, c in frags)

    # Numbered and bulleted lists with baked dark-mode white markers (<ol>/<li style="color:#f2f2f4;">)
    # must also heal their listFormat and blockCharFormat in Light Mode so "1.", "2.", "•" stay dark!
    legacy_list_html = (
        '<ol style="color:#f2f2f4;">'
        '<li style="color:#f2f2f4;"><span style="color:#f2f2f4;">Item one</span></li>'
        '<li style="color:#f2f2f4;"><span style="color:#f2f2f4;">Item two</span></li>'
        '</ol>'
    )
    ed.setHtml(legacy_list_html)
    ed.apply_palette(LIGHT_THEME)
    blk = ed.document().begin()
    while blk.isValid():
        assert blk.charFormat().foreground().style() == Qt.BrushStyle.NoBrush
        if blk.textList() is not None:
            assert blk.textList().format().foreground().style() == Qt.BrushStyle.NoBrush
        blk = blk.next()


def test_docs_image_paste_find_replace_and_footer_stats(tmp_path) -> None:
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QColor, QImage

    from storage.doc_export import export_document_to_markdown, export_document_to_pdf
    from ui.rich_day_editor import MAX_EMBED_IMAGE_WIDTH, RichDayDocumentWidget

    app = QApplication.instance() or QApplication([])
    doc_w = RichDayDocumentWidget()
    doc_w.show()
    ed = doc_w.editor

    # Insert rich content with checklists and repeated words for Find & Replace
    ed.insert_markdown(
        "# Study Notes\n"
        "Review cipher modes and Cipher padding rules.\n"
        "- [x] First task\n"
        "- [ ] Second task\n"
    )
    app.processEvents()
    doc_w._update_footer_stats()

    # Subtle Document Footer shows checklist progress + word count + reading time
    assert doc_w._footer_check_label.isHidden() is False
    assert doc_w._footer_check_label.text() == "1 / 2 checked"
    assert "words" in doc_w._footer_stats_label.text()
    assert "min read" in doc_w._footer_stats_label.text()

    # Find & Replace (Ctrl+H) highlights matches, navigates, respects case, and replaces cleanly
    doc_w.open_find_bar(show_replace=True)
    assert doc_w.is_find_bar_open is True
    doc_w._find_input.setText("cipher")
    assert doc_w._find_count_label.text() == "1 / 2"
    doc_w.find_next()
    assert doc_w._find_count_label.text() == "2 / 2"
    doc_w._find_case_btn.setChecked(True)
    assert doc_w._find_count_label.text() == "1 / 1"
    doc_w._find_case_btn.setChecked(False)
    doc_w._replace_input.setText("AES")
    replaced = doc_w.replace_all()
    assert replaced == 2
    assert "AES modes and AES padding" in ed.toPlainText()

    # Esc closes Find bar first without emitting close_requested
    closed_doc = []
    doc_w.close_requested.connect(lambda: closed_doc.append(True))
    doc_w._handle_editor_escape()
    assert doc_w.is_find_bar_open is False
    assert closed_doc == []

    # Paste oversized clipboard screenshot -> auto-fits width, embeds data URI, exports to MD & PDF
    big_img = QImage(1200, 600, QImage.Format.Format_ARGB32)
    big_img.fill(QColor("#12F3F3"))
    mime = QMimeData()
    mime.setImageData(big_img)
    assert ed.canInsertFromMimeData(mime) is True
    ed.insertFromMimeData(mime)
    assert ed.has_rich_structure() is True

    html = ed.toHtml()
    assert "data:image/png;base64," in html
    assert f'width="{MAX_EMBED_IMAGE_WIDTH}"' in html

    md_out = tmp_path / "with_img.md"
    export_document_to_markdown(html, md_out)
    assert "![image](data:image/png;base64," in md_out.read_text(encoding="utf-8")

    pdf_out = tmp_path / "with_img.pdf"
    export_document_to_pdf(html, "Study Notes", pdf_out)
    assert pdf_out.read_bytes().startswith(b"%PDF-")
    doc_w.close()





