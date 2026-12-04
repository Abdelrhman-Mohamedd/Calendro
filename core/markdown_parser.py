"""Lightweight zero-dependency Markdown parser for live typing and rich paste in Calendro Docs."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

BlockKind = Literal[
    "paragraph",
    "heading",
    "checklist",
    "bullet",
    "numbered",
    "quote",
    "divider",
    "table",
]


@dataclass(slots=True)
class InlineSpan:
    text: str
    bold: bool = False
    italic: bool = False
    strike: bool = False
    code: bool = False


@dataclass(slots=True)
class MdBlock:
    kind: BlockKind
    spans: list[InlineSpan] = field(default_factory=list)
    level: int = 0  # 1..3 for headings
    checked: bool = False  # for checklist items
    table_rows: list[list[list[InlineSpan]]] = field(default_factory=list)  # row[col] -> inline spans


_INLINE_PATTERN = re.compile(
    r"(`[^`\n]+`)"  # 1: inline code
    r"|(\*\*[^*\n]+?\*\*)"  # 2: **bold**
    r"|(__[^_\n]+?__)"  # 3: __bold__
    r"|(~~[^~\n]+?~~)"  # 4: ~~strike~~
    r"|((?<!\*)\*[^*\s](?:[^*\n]*?[^*\s])?\*(?!\*))"  # 5: *italic*
    r"|((?<!\w)_[^_\s](?:[^_\n]*?[^_\s])?_(?!\w))"  # 6: _italic_
)

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
_CHECKLIST_RE = re.compile(r"^(?:[-*+]\s+)?\[([ xX])\]\s+(.*)$")
_BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
_NUMBERED_RE = re.compile(r"^\d+[.)]\s+(.*)$")
_QUOTE_RE = re.compile(r"^>\s?(.*)$")
_DIVIDER_RE = re.compile(r"^(?:---+|\*\*\*+|___+)\s*$")
_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)*\s*\|?$")


def parse_inline_markdown(text: str) -> list[InlineSpan]:
    """Parse inline Markdown (**bold**, *italic*, ~~strike~~, `code`) into styled spans."""
    if not text:
        return []

    spans: list[InlineSpan] = []
    pos = 0
    for match in _INLINE_PATTERN.finditer(text):
        start, end = match.span()
        if start > pos:
            spans.append(InlineSpan(text=text[pos:start]))

        if match.group(1):
            spans.append(InlineSpan(text=match.group(1)[1:-1], code=True))
        elif match.group(2):
            spans.append(InlineSpan(text=match.group(2)[2:-2], bold=True))
        elif match.group(3):
            spans.append(InlineSpan(text=match.group(3)[2:-2], bold=True))
        elif match.group(4):
            spans.append(InlineSpan(text=match.group(4)[2:-2], strike=True))
        elif match.group(5):
            spans.append(InlineSpan(text=match.group(5)[1:-1], italic=True))
        elif match.group(6):
            spans.append(InlineSpan(text=match.group(6)[1:-1], italic=True))
        pos = end

    if pos < len(text):
        spans.append(InlineSpan(text=text[pos:]))
    return spans


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def _is_table_header_pair(line: str, next_line: str) -> bool:
    return "|" in line and "|" in next_line and bool(_TABLE_SEP_RE.match(next_line.strip()))


def looks_like_markdown(text: str) -> bool:
    """Return True if plain text contains Markdown headings, checklists, lists, tables, dividers, or inline styles."""
    if not text or not text.strip():
        return False
    lines = text.splitlines()
    for i, raw in enumerate(lines):
        s = raw.strip()
        if not s:
            continue
        if (
            _HEADING_RE.match(s)
            or _CHECKLIST_RE.match(s)
            or _BULLET_RE.match(s)
            or _NUMBERED_RE.match(s)
            or _QUOTE_RE.match(s)
            or _DIVIDER_RE.match(s)
        ):
            return True
        if i + 1 < len(lines) and _is_table_header_pair(s, lines[i + 1].strip()):
            return True
        if _INLINE_PATTERN.search(raw):
            return True
    return False


def parse_markdown(text: str) -> list[MdBlock]:
    """Parse multi-line Markdown text into structured blocks + inline spans."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[MdBlock] = []
    i = 0
    n = len(lines)

    while i < n:
        raw = lines[i]
        stripped = raw.strip()

        if not stripped:
            # Preserve intentional blank lines between paragraphs (avoid collapsing everything)
            if blocks and blocks[-1].kind == "paragraph" and blocks[-1].spans:
                blocks.append(MdBlock(kind="paragraph", spans=[]))
            i += 1
            continue

        # Pipe Table: header row + separator row + body rows
        if i + 1 < n and _is_table_header_pair(stripped, lines[i + 1].strip()):
            header_cells = _split_table_row(stripped)
            col_count = max(1, len(header_cells))
            table_rows: list[list[list[InlineSpan]]] = [
                [parse_inline_markdown(c) for c in header_cells[:col_count]]
            ]
            i += 2
            while i < n and "|" in lines[i] and lines[i].strip():
                row_cells = _split_table_row(lines[i])
                while len(row_cells) < col_count:
                    row_cells.append("")
                table_rows.append([parse_inline_markdown(c) for c in row_cells[:col_count]])
                i += 1
            blocks.append(MdBlock(kind="table", table_rows=table_rows))
            continue

        if _DIVIDER_RE.match(stripped):
            blocks.append(MdBlock(kind="divider"))
            i += 1
            continue

        hm = _HEADING_RE.match(stripped)
        if hm:
            blocks.append(
                MdBlock(
                    kind="heading",
                    level=len(hm.group(1)),
                    spans=parse_inline_markdown(hm.group(2).strip()),
                )
            )
            i += 1
            continue

        cm = _CHECKLIST_RE.match(stripped)
        if cm:
            blocks.append(
                MdBlock(
                    kind="checklist",
                    checked=cm.group(1).lower() == "x",
                    spans=parse_inline_markdown(cm.group(2)),
                )
            )
            i += 1
            continue

        bm = _BULLET_RE.match(stripped)
        if bm:
            blocks.append(MdBlock(kind="bullet", spans=parse_inline_markdown(bm.group(1))))
            i += 1
            continue

        nm = _NUMBERED_RE.match(stripped)
        if nm:
            blocks.append(MdBlock(kind="numbered", spans=parse_inline_markdown(nm.group(1))))
            i += 1
            continue

        qm = _QUOTE_RE.match(stripped)
        if qm:
            blocks.append(MdBlock(kind="quote", spans=parse_inline_markdown(qm.group(1))))
            i += 1
            continue

        blocks.append(MdBlock(kind="paragraph", spans=parse_inline_markdown(raw)))
        i += 1

    # Strip trailing empty spacer paragraph
    while blocks and blocks[-1].kind == "paragraph" and not blocks[-1].spans:
        blocks.pop()

    return blocks

