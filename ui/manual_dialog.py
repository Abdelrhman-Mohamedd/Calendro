"""Interactive offline User Manual with live search, Try-It buttons, sandbox, shortcut tester, and tour."""

from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeyEvent, QKeySequence, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ui.styles import LIGHT_THEME, ThemePalette
from ui.week_view import _draw_task_checkbox

SHORTCUT_MAP: dict[str, str] = {
    "Ctrl+N": "Create a new Event",
    "Ctrl+Shift+N": "Create a new scheduled Task",
    "Ctrl+U": "Focus Inbox Quick Capture",
    "Ctrl+K": "Open Offline Quick Search",
    "Ctrl+F": "Find in Document (in Docs) / Quick Search",
    "Ctrl+H": "Find & Replace Inside Document (in Docs)",
    "Ctrl+1": "Switch to Month View",
    "Ctrl+2": "Switch to Week View",
    "Ctrl+W": "Switch to Week View",
    "Ctrl+3": "Switch to Day Focus View",
    "Ctrl+4": "Switch to Documents Workspace",
    "Ctrl+Shift+D": "Create New Inbox Document",
    "Alt+Left": "Previous Month, Week, or Day",
    "Alt+Right": "Next Month, Week, or Day",
    "Ctrl+T": "Jump to Today",
    "Ctrl+B": "Show / Hide Left Rail",
    "Ctrl+D": "Toggle Light / Dark Theme",
    "Ctrl+Z": "Undo Last Action",
    "F1": "Open Interactive User Manual",
}


@dataclass(slots=True)
class _ManualTopic:
    key: str
    title: str
    search_blob: str
    html_body: str
    actions: list[tuple[str, str]]  # (button_label, action_id)
    interactive_mode: str = ""  # "", "task_sandbox", "shortcut_tester"


class _InteractiveTaskSandbox(QFrame):
    """Hands-on mini task row inside the manual so users can try circular checkboxes safely."""

    def __init__(self, palette: ThemePalette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._completed = False
        self._hovered = False
        self._cb_rect = QRectF(14, 15, 16, 16)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(48)
        self.setToolTip("Click to toggle completion (safe sandbox — does not affect your calendar)")

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self.update()

    def toggle_demo(self) -> None:
        self._completed = not self._completed
        self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle_demo()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self._palette

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor(pal.now_line if self._hovered else pal.border), 1.0))
        p.setBrush(QColor(pal.hover_tint if self._hovered else pal.surface_alt_bg))
        p.drawRoundedRect(rect, 8.0, 8.0)

        _draw_task_checkbox(p, self._cb_rect, self._completed, pal)

        title_f = QFont(self.font())
        title_f.setPointSize(9)
        title_f.setWeight(QFont.Weight.DemiBold)
        title_f.setStrikeOut(self._completed)
        p.setFont(title_f)
        p.setPen(QColor(pal.completed_text if self._completed else pal.text_primary))
        p.drawText(
            QRectF(40, 6, self.width() - 160, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            "Try clicking me — Sample Task",
        )

        sub_f = QFont(self.font())
        sub_f.setPointSize(8)
        p.setFont(sub_f)
        p.setPen(QColor(pal.task_stripe if self._completed else pal.text_muted))
        status = (
            "Completed! Notice it stays visible in place with strikethrough."
            if self._completed
            else "Interactive sandbox: click anywhere on this row to toggle completion."
        )
        p.drawText(
            QRectF(40, 24, self.width() - 52, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            status,
        )


class _ShortcutTesterBox(QPushButton):
    """Focus-able key-catcher button that identifies any Calendro shortcut you press."""

    shortcut_detected = Signal(str, str)  # (combo, description)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Click here, then press any shortcut (e.g. Ctrl+K, Ctrl+2, Ctrl+D)…", parent)
        self.setObjectName("overdueBanner")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._listening = False
        self.clicked.connect(self._start_listening)

    def _start_listening(self) -> None:
        self._listening = True
        self.setFocus()
        self.setText("Listening… press any Calendro shortcut now")

    def focusOutEvent(self, event) -> None:
        self._listening = False
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_unknown,
        ):
            return
        if key == Qt.Key.Key_Escape:
            self._listening = False
            self.setText("Click here, then press any shortcut (e.g. Ctrl+K, Ctrl+2, Ctrl+D)…")
            self.clearFocus()
            return

        combo = QKeySequence(event.keyCombination()).toString(QKeySequence.SequenceFormat.PortableText)
        desc = SHORTCUT_MAP.get(combo)
        if desc:
            self.setText(f"{combo}  →  {desc}")
            self.shortcut_detected.emit(combo, desc)
        else:
            self.setText(f"{combo}  →  Not bound in Calendro (try Ctrl+K, Ctrl+1..3, Ctrl+D, Ctrl+Z)")
        event.accept()


def _build_topics() -> list[_ManualTopic]:
    return [
        _ManualTopic(
            key="views",
            title="Overview & Views",
            search_blob="welcome overview month week day focus document rich editor headers checklist tables colors split views switch navigate today offline",
            html_body="""
                <h2>Welcome to Calendro</h2>
                <p><b>Calendro</b> is a fast, 100% offline desktop calendar and task manager.
                Everything is stored locally with no account, cloud service, or background daemon.</p>

                <h3>Three Calendar Views</h3>
                <ul>
                    <li><b>Month View (<code>Ctrl+1</code>):</b> Traditional monthly grid with
                    continuous multi-day ribbons, compact daily items, task completion counters,
                    and <code>+N more</code> overflow.</li>
                    <li><b>Week View (<code>Ctrl+2</code>):</b> Seven clean daily columns listing
                    only your scheduled items with their times (no empty 24-hour ruler), all-day
                    ribbons, inline notes previews, and a live current-time line.</li>
                    <li><b>Day Focus View (<code>Ctrl+3</code>):</b> Spacious 1-day agenda for
                    <b>any day you choose</b>, showing referenced documents, all-day ribbons, a
                    dedicated time column, and multi-line notes.</li>
                    <li><b>Documents Workspace (<code>Ctrl+4</code>):</b> Full-page Word-style
                    editor for your Inbox Documents with headings (H1–H3), bold/italic/underline/strike,
                    text &amp; highlight colors, clickable circular checklists, lists, dashed dividers,
                    and tables.</li>
                </ul>

                <h3>Focusing Any Day</h3>
                <ul>
                    <li>Click any day cell (or <code>+N more</code>) in <b>Month View</b>.</li>
                    <li>Click any day header (e.g., <b>THU 3</b>) in <b>Week View</b>.</li>
                    <li>Double-click any date in the Left Rail <b>Mini Calendar</b>.</li>
                    <li>Use <code>&lt;</code> / <code>&gt;</code> (<code>Alt+Left</code> /
                    <code>Alt+Right</code>) in Day View to step day by day.</li>
                </ul>
            """,
            actions=[
                ("Try Month View", "switch_month"),
                ("Try Week View", "switch_week"),
                ("Try Day Focus", "switch_day"),
                ("Jump to Today", "go_today"),
            ],
        ),
        _ManualTopic(
            key="items",
            title="Events & Tasks",
            search_blob="events tasks checkbox complete strikethrough all-day overnight duration chips 30m 1h 2h editor notes",
            html_body="""
                <h2>Events &amp; Tasks</h2>
                <p>Events and tasks share the same calendar while staying clearly distinct without
                relying on color alone.</p>

                <h3>Events vs. Tasks</h3>
                <ul>
                    <li><b>Events</b> show a clean colored dot (or accent ribbon for all-day spans).</li>
                    <li><b>Tasks</b> show an interactive <b>circular checkbox</b>. Passing a task's
                    end time never auto-completes it, and completed tasks stay visible in place.</li>
                </ul>

                <h3>Fast Item Editor</h3>
                <ul>
                    <li>Switch seamlessly between <b>Event</b> / <b>Task</b> and <b>Timed</b> /
                    <b>All day</b> / <b>Inbox</b>.</li>
                    <li>Click <b>30m</b>, <b>1h</b>, or <b>2h</b> duration chips; changing the
                    start time automatically shifts the end time to keep your duration.</li>
                    <li>Overnight entries split automatically across days with <code>↓</code> and
                    <code>↑</code> markers.</li>
                </ul>
            """,
            actions=[
                ("Open New Event", "new_event"),
                ("Open New Task", "new_task"),
            ],
            interactive_mode="task_sandbox",
        ),
        _ManualTopic(
            key="inbox",
            title="Inbox & Overdue",
            search_blob="inbox unscheduled capture task overdue move to today rollover left rail",
            html_body="""
                <h2>Unscheduled Inbox &amp; Overdue Rollover</h2>
                <p>The Left Rail keeps your <b>Mini Calendar</b> above your unscheduled
                <b>Inbox</b> so daily planning is always within reach.</p>

                <h3>Quick Capture &amp; Inbox Documents</h3>
                <ul>
                    <li>Press <code>Ctrl+U</code> (or click <b>Capture a task…</b>), type a title,
                    and press <code>Enter</code> to save immediately.</li>
                    <li>Click the <b>New Document</b> page icon (or press <code>Ctrl+Shift+D</code>)
                    to create a rich Word-style Document directly in your Inbox.</li>
                    <li>Drag any Document from Inbox onto one or more days in Week or Month view to
                    pin it as a clickable <b>reference</b> — the Document stays in Inbox until you
                    check it off as completed or delete it.</li>
                    <li>Finished Documents tuck neatly into a collapsible <b>Completed Docs (N)</b>
                    section at the bottom of Inbox so you can browse or reopen them anytime.</li>
                </ul>

                <h3>Manual Overdue Rollover</h3>
                <div class="callout">
                    Whenever unfinished tasks remain from past days, a quiet
                    <b>N overdue • Move to Today</b> button appears automatically above your Inbox.
                </div>
                <p>One click moves all past unfinished tasks onto today while keeping their
                original times and durations — and <code>Ctrl+Z</code> undoes the entire batch.</p>
            """,
            actions=[
                ("Focus Inbox Capture", "focus_inbox"),
                ("Open Unscheduled Editor", "new_unscheduled"),
                ("Toggle Left Rail", "toggle_sidebar"),
            ],
        ),
        _ManualTopic(
            key="dnd",
            title="Drag & Drop & Menus",
            search_blob="drag drop reschedule context menu right click duplicate move tomorrow unschedule delete hover add",
            html_body="""
                <h2>Drag &amp; Drop &amp; Quick Actions</h2>

                <h3>Drag &amp; Drop</h3>
                <ul>
                    <li><b>Inbox → Day:</b> Drag any Inbox task onto a day column in Week View or a
                    day cell in Month View to schedule it.</li>
                    <li><b>Day → Day:</b> Drag any scheduled event or task to another day to
                    reschedule while keeping its time and duration.</li>
                    <li><b>Calendar → Inbox:</b> Drag a scheduled task back onto the Left Rail to
                    unschedule it.</li>
                </ul>

                <h3>Right-Click Context Menu &amp; Hover +Add</h3>
                <ul>
                    <li>Right-click any event, task, ribbon, or Inbox row for <b>Edit</b>,
                    <b>Mark Completed</b>, <b>Move to Tomorrow</b>, <b>Unschedule</b>,
                    <b>Duplicate</b>, or <b>Delete</b>.</li>
                    <li>Hover over any day column in Week View to reveal the quick <b>+ Add</b>
                    button at the bottom of that day.</li>
                </ul>
            """,
            actions=[
                ("Open Week View to Try DnD", "switch_week"),
                ("Open Month View to Try DnD", "switch_month"),
            ],
        ),
        _ManualTopic(
            key="search",
            title="Search & Undo",
            search_blob="search find ctrl+k ctrl+f jumper mini calendar dots undo ctrl+z toast revert",
            html_body="""
                <h2>Quick Search, Navigation &amp; Undo</h2>

                <h3>Offline Quick Search (<code>Ctrl+K</code> / <code>Ctrl+F</code>)</h3>
                <ul>
                    <li>Searches instantaneously across <b>all titles and notes</b> across every
                    month, week, and Inbox task.</li>
                    <li>Use <code>↑</code> / <code>↓</code> and press <code>Enter</code> to jump
                    straight to that item's date and open it.</li>
                </ul>

                <h3>Date Jumper &amp; Mini Calendar</h3>
                <ul>
                    <li>Click the header date title (e.g., <b>Nov 29 – Dec 5</b>) to jump to any
                    date with the popup calendar.</li>
                    <li>Tiny dots in the Left Rail Mini Calendar mark days with scheduled items.</li>
                </ul>

                <h3>Non-Blocking Undo (<code>Ctrl+Z</code>)</h3>
                <p>Deletes, edits, drags, moves, unscheduling, completion toggles, duplicates, and
                overdue rollovers can all be reverted via the bottom <b>Undo</b> toast or
                <code>Ctrl+Z</code>.</p>
            """,
            actions=[
                ("Open Quick Search", "open_search"),
                ("Open Date Jumper", "open_jumper"),
                ("Trigger Undo (Ctrl+Z)", "undo"),
            ],
        ),
        _ManualTopic(
            key="data",
            title="Themes & Data",
            search_blob="theme dark light system 24h 12h clock saturday sunday monday friday week start backup restore export ics sqlite database privacy",
            html_body="""
                <h2>Themes, Preferences &amp; Offline Data</h2>

                <h3>Display Preferences</h3>
                <ul>
                    <li>Use the bottom-left <b>Sun / Moon</b> icon (<code>Ctrl+D</code>) to flip
                    between Dark and Light themes immediately.</li>
                    <li>Use the <b>Settings</b> sliders icon for <b>System (Auto)</b> theme,
                    <b>24-Hour / 12-Hour</b> clock, and <b>Start Week On</b>
                    (<b>Saturday – Friday</b> by default, plus Sunday – Saturday or Monday – Sunday).</li>
                </ul>

                <h3>100% Local Storage, Export &amp; Backups</h3>
                <ul>
                    <li><b>Linux:</b> <code>~/.local/share/calendro/calendro.db</code></li>
                    <li><b>Windows:</b> <code>%LOCALAPPDATA%\\calendro\\calendro.db</code></li>
                    <li>Export any Document to clean print-ready <b>.pdf</b> or GitHub-flavored
                    <b>.md</b> via <b>Export ▾</b> in Docs, or import local <b>.md</b> files via
                    <b>Settings → Data</b> / drag-and-drop.</li>
                    <li>Use the top-bar <b>Focus</b> pill for quiet 25m / 50m / custom Pomodoro
                    sessions, and the <b>All ▾</b> pill to filter by color category (Study, Work,
                    Personal, Health, Deadline).</li>
                    <li>Import or export standard <b>.ics</b> calendars (including recurring timetables)
                    or create/restore safe online SQLite <b>.db</b> backups anytime via <b>Settings → Data</b>.</li>
                </ul>
            """,
            actions=[
                ("Toggle Light / Dark", "toggle_theme"),
                ("Export .ics…", "export_ics"),
                ("Backup Database…", "backup_db"),
            ],
        ),
        _ManualTopic(
            key="shortcuts",
            title="Keyboard Shortcuts",
            search_blob="keyboard shortcuts hotkeys keys ctrl alt f1 tester",
            html_body="""
                <h2>Keyboard Shortcuts</h2>
                <p>Use the live <b>Shortcut Tester</b> below to press any key combination and verify
                what it triggers in Calendro.</p>
                <table>
                    <tr><th>Shortcut</th><th>Action</th></tr>
                    <tr><td class="key"><code>Ctrl+N</code></td><td>New Event</td></tr>
                    <tr><td class="key"><code>Ctrl+Shift+N</code></td><td>New Scheduled Task</td></tr>
                    <tr><td class="key"><code>Ctrl+U</code></td><td>Focus Inbox Quick Capture</td></tr>
                    <tr><td class="key"><code>Ctrl+K</code></td><td>Offline Quick Search</td></tr>
                    <tr><td class="key"><code>Ctrl+F</code> / <code>Ctrl+H</code></td><td>Find / Find &amp; Replace in Docs (or Quick Search)</td></tr>
                    <tr><td class="key"><code>Ctrl+1</code> / <code>2</code> / <code>3</code> / <code>4</code></td><td>Month / Week / Day Focus / Docs View</td></tr>
                    <tr><td class="key"><code>Ctrl+W</code></td><td>Jump to Week View</td></tr>
                    <tr><td class="key"><code>Ctrl+Shift+D</code></td><td>New Inbox Document</td></tr>
                    <tr><td class="key"><code>Esc</code></td><td>Close Document &amp; Return to Calendar</td></tr>
                    <tr><td class="key"><code>Alt+Left</code> / <code>Alt+Right</code></td><td>Previous / Next Month, Week, or Day</td></tr>
                    <tr><td class="key"><code>Ctrl+T</code></td><td>Jump to Today</td></tr>
                    <tr><td class="key"><code>Ctrl+B</code></td><td>Show / Hide Left Rail</td></tr>
                    <tr><td class="key"><code>Ctrl+D</code></td><td>Toggle Light / Dark Theme</td></tr>
                    <tr><td class="key"><code>Ctrl+Z</code></td><td>Undo Last Action</td></tr>
                    <tr><td class="key"><code>F1</code></td><td>Open Interactive User Manual</td></tr>
                </table>
            """,
            actions=[],
            interactive_mode="shortcut_tester",
        ),
    ]


class ManualDialog(QDialog):
    """Non-modal interactive User Manual with search, live Try-It buttons, sandbox, and guided tour."""

    action_requested = Signal(str)
    start_tour_requested = Signal()

    def __init__(
        self,
        palette: ThemePalette = LIGHT_THEME,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self._all_topics = _build_topics()
        self._visible_topics: list[_ManualTopic] = list(self._all_topics)
        self._current_query = ""

        self.setWindowTitle("Calendro — Interactive User Manual")
        self.setModal(False)
        self.resize(780, 600)
        self.setMinimumSize(620, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        # Top search bar + Guided Tour CTA
        top_bar = QHBoxLayout()
        top_bar.setSpacing(10)

        self._search_input = QLineEdit(self)
        self._search_input.setPlaceholderText("Search manual topics, features, or shortcuts…")
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._filter_topics)
        top_bar.addWidget(self._search_input, 1)

        tour_btn = QPushButton("Start Guided Tour →", self)
        tour_btn.setObjectName("primaryButton")
        tour_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        tour_btn.setToolTip("Launch a 6-step interactive spotlight walkthrough on the main window")
        tour_btn.clicked.connect(self.start_tour_requested.emit)
        top_bar.addWidget(tour_btn)
        root.addLayout(top_bar)

        # Main two-pane body
        body = QHBoxLayout()
        body.setSpacing(14)

        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        heading = QLabel("TOPICS")
        heading.setObjectName("sectionLabel")
        left_col.addWidget(heading)

        self._toc = QListWidget(self)
        self._toc.setObjectName("searchResultsList")
        self._toc.setFixedWidth(190)
        self._toc.currentRowChanged.connect(self._render_current_topic)
        left_col.addWidget(self._toc, 1)
        body.addLayout(left_col)

        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        self._viewer = QTextBrowser(self)
        self._viewer.setReadOnly(True)
        self._viewer.setOpenExternalLinks(False)
        right_col.addWidget(self._viewer, 1)

        # Interactive sandbox strip (shown for Events & Tasks)
        self._task_sandbox = _InteractiveTaskSandbox(palette, self)
        self._task_sandbox.hide()
        right_col.addWidget(self._task_sandbox)

        # Interactive shortcut tester (shown for Keyboard Shortcuts)
        self._shortcut_tester = _ShortcutTesterBox(self)
        self._shortcut_tester.hide()
        right_col.addWidget(self._shortcut_tester)

        # Per-topic live "Try It Now" action bar
        self._actions_frame = QFrame(self)
        self._actions_layout = QHBoxLayout(self._actions_frame)
        self._actions_layout.setContentsMargins(0, 2, 0, 0)
        self._actions_layout.setSpacing(8)
        self._try_label = QLabel("TRY IT LIVE:")
        self._try_label.setObjectName("sectionLabel")
        right_col.addWidget(self._actions_frame)

        body.addLayout(right_col, 1)
        root.addLayout(body, 1)

        # Footer
        footer = QHBoxLayout()
        tip = QLabel("Keep this window open while testing — buttons above act directly on Calendro.")
        tip.setObjectName("mutedLabel")
        footer.addWidget(tip)
        footer.addStretch(1)

        close_btn = QPushButton("Close", self)
        close_btn.setObjectName("ghostButton")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.close)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._apply_viewer_style()
        self._populate_toc()

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._apply_viewer_style()
        self._task_sandbox.apply_palette(palette)
        self._render_current_topic(self._toc.currentRow())

    def _apply_viewer_style(self) -> None:
        p = self._palette
        self._viewer.setStyleSheet(
            f"QTextBrowser {{ background-color: {p.window_bg}; "
            f"border: 1px solid {p.border}; border-radius: 8px; padding: 14px; }}"
        )

    def _populate_toc(self) -> None:
        self._toc.blockSignals(True)
        self._toc.clear()
        for topic in self._visible_topics:
            item = QListWidgetItem(topic.title)
            item.setData(Qt.ItemDataRole.UserRole, topic.key)
            self._toc.addItem(item)
        self._toc.blockSignals(False)

        if self._visible_topics:
            self._toc.setCurrentRow(0)
            self._render_current_topic(0)
        else:
            self._viewer.setHtml(self._wrap_html("<p>No manual topics match your search.</p>"))
            self._task_sandbox.hide()
            self._shortcut_tester.hide()
            self._actions_frame.hide()

    def _filter_topics(self, query: str) -> None:
        self._current_query = query.strip()
        if not self._current_query:
            self._visible_topics = list(self._all_topics)
        else:
            q_low = self._current_query.lower()
            self._visible_topics = [
                t
                for t in self._all_topics
                if q_low in t.title.lower()
                or q_low in t.search_blob.lower()
                or q_low in re.sub(r"<[^>]+>", " ", t.html_body).lower()
            ]
        self._populate_toc()

    def _wrap_html(self, body_html: str) -> str:
        p = self._palette
        highlight_bg = p.today_badge_bg
        highlight_fg = p.today_badge_text

        content = body_html
        if self._current_query:
            pattern = re.compile(re.escape(self._current_query), re.IGNORECASE)
            # Highlight only text outside HTML tags
            parts = re.split(r"(<[^>]+>)", content)
            for i in range(0, len(parts), 2):
                parts[i] = pattern.sub(
                    lambda m: f'<span style="background:{highlight_bg};color:{highlight_fg};padding:0 2px;border-radius:3px;">{m.group(0)}</span>',
                    parts[i],
                )
            content = "".join(parts)

        css = f"""
        <style>
            body {{
                color: {p.text_primary};
                font-family: "Inter", "Segoe UI", "Cantarell", "Noto Sans", sans-serif;
                font-size: 13px;
                line-height: 1.55;
            }}
            h2 {{
                color: {p.text_primary};
                font-size: 17px;
                font-weight: 700;
                margin-top: 2px;
                margin-bottom: 10px;
            }}
            h3 {{
                color: {p.now_line};
                font-size: 13px;
                font-weight: 600;
                margin-top: 14px;
                margin-bottom: 5px;
            }}
            p {{ color: {p.text_secondary}; margin-top: 4px; margin-bottom: 8px; }}
            ul {{ margin-top: 4px; margin-bottom: 10px; padding-left: 18px; color: {p.text_secondary}; }}
            li {{ margin-bottom: 5px; }}
            b, strong {{ color: {p.text_primary}; }}
            code {{
                background-color: {p.surface_alt_bg};
                color: {p.text_primary};
                padding: 1px 5px;
                border-radius: 4px;
                font-family: "JetBrains Mono", "Consolas", monospace;
                font-size: 12px;
            }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th {{
                text-align: left;
                color: {p.text_muted};
                font-size: 11px;
                text-transform: uppercase;
                padding: 6px 8px;
                border-bottom: 1px solid {p.border};
            }}
            td {{
                padding: 6px 8px;
                border-bottom: 1px solid {p.grid_hour_line};
                color: {p.text_secondary};
            }}
            td.key {{ color: {p.text_primary}; font-weight: 600; white-space: nowrap; width: 38%; }}
            .callout {{
                background-color: {p.surface_alt_bg};
                border-left: 3px solid {p.now_line};
                padding: 8px 12px;
                margin: 10px 0;
                color: {p.text_primary};
            }}
        </style>
        """
        return f"<html><head>{css}</head><body>{content}</body></html>"

    def _render_current_topic(self, index: int) -> None:
        if not (0 <= index < len(self._visible_topics)):
            return
        topic = self._visible_topics[index]
        self._viewer.setHtml(self._wrap_html(topic.html_body))

        self._task_sandbox.setVisible(topic.interactive_mode == "task_sandbox")
        self._shortcut_tester.setVisible(topic.interactive_mode == "shortcut_tester")

        # Rebuild per-topic "Try It Live" action buttons
        while self._actions_layout.count() > 0:
            child = self._actions_layout.takeAt(0)
            w = child.widget()
            if w is not None and w is not self._try_label:
                w.hide()
                w.setParent(None)
                w.deleteLater()

        if topic.actions:
            self._actions_frame.show()
            self._actions_layout.addWidget(self._try_label)
            for label, action_id in topic.actions:
                btn = QPushButton(label, self._actions_frame)
                btn.setObjectName("durationChip")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _c=False, aid=action_id: self.action_requested.emit(aid))
                self._actions_layout.addWidget(btn)
            self._actions_layout.addStretch(1)
        else:
            self._actions_frame.hide()
