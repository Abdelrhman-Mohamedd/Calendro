"""Offline quick-search dialog (Ctrl+K / Ctrl+F) across all events, tasks, and notes."""

from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import Document, Item, ScheduleKind
from storage.repository import ItemRepository


def _format_document_summary(doc: Document) -> str:
    prefix = "☑" if doc.completed else "▤"
    if doc.ref_dates:
        dates_str = ", ".join(d.strftime("%b %d").replace(" 0", " ") for d in doc.ref_dates[:3])
        when = f"Document • Linked: {dates_str}"
    else:
        when = "Document • Inbox"
    if doc.completed:
        when += " (Completed)"
    line = f"{prefix}  {doc.display_title}\n    {when}"
    if doc.preview_snippet:
        snippet = doc.preview_snippet
        if len(snippet) > 72:
            snippet = snippet[:69] + "..."
        line += f"  •  {snippet}"
    return line


def _format_item_summary(item: Item, use_24h: bool) -> str:
    prefix = "●" if item.is_event else ("☑" if item.completed else "☐")
    if item.schedule_kind == ScheduleKind.TIMED and item.local_start and item.local_end:
        if use_24h:
            t1 = item.local_start.strftime("%H:%M")
            t2 = item.local_end.strftime("%H:%M")
        else:
            t1 = item.local_start.strftime("%I:%M %p").lstrip("0")
            t2 = item.local_end.strftime("%I:%M %p").lstrip("0")
        when = f"{item.local_start.strftime('%a, %b %d, %Y')} • {t1} – {t2}"
    elif item.schedule_kind == ScheduleKind.ALL_DAY and item.start_date and item.end_date:
        inclusive_end = item.end_date - timedelta(days=1)
        if inclusive_end == item.start_date:
            when = f"All day • {item.start_date.strftime('%a, %b %d, %Y')}"
        else:
            when = f"All day • {item.start_date.strftime('%b %d')} – {inclusive_end.strftime('%b %d, %Y')}"
    else:
        when = "Unscheduled task"

    line = f"{prefix}  {item.title}\n    {when}"
    if item.notes:
        snippet = item.notes.replace("\n", " ")
        if len(snippet) > 72:
            snippet = snippet[:69] + "..."
        line += f"  •  {snippet}"
    return line


class SearchDialog(QDialog):
    """Keyboard-friendly quick search across titles and notes."""

    def __init__(
        self,
        repository: ItemRepository,
        *,
        use_24h: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo = repository
        self._use_24h = use_24h
        self._selected_item: Item | None = None
        self._selected_document: Document | None = None

        self.setWindowTitle("Quick Search")
        self.setModal(True)
        self.resize(520, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self._query_input = QLineEdit(self)
        self._query_input.setPlaceholderText("Search events, tasks, notes, and documents…")
        self._query_input.setClearButtonEnabled(True)
        self._query_input.textChanged.connect(self._run_search)
        self._query_input.returnPressed.connect(self._accept_current)
        self._query_input.installEventFilter(self)
        layout.addWidget(self._query_input)

        self._status_label = QLabel(self)
        self._status_label.setObjectName("mutedLabel")
        layout.addWidget(self._status_label)

        self._results_list = QListWidget(self)
        self._results_list.setObjectName("searchResultsList")
        self._results_list.itemActivated.connect(self._accept_list_item)
        self._results_list.itemClicked.connect(self._accept_list_item)
        layout.addWidget(self._results_list, 1)

        hint = QLabel("↑/↓ Navigate   •   Enter Open & jump to week   •   Esc Close")
        hint.setObjectName("mutedLabel")
        layout.addWidget(hint)

        self._run_search("")
        self._query_input.setFocus()

    @property
    def selected_item(self) -> Item | None:
        return self._selected_item

    @property
    def selected_document(self) -> Document | None:
        return self._selected_document

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._query_input and event.type() == QEvent.Type.KeyPress:
            key_event = event
            if isinstance(key_event, QKeyEvent):
                if key_event.key() == Qt.Key.Key_Down and self._results_list.count() > 0:
                    row = min(self._results_list.count() - 1, self._results_list.currentRow() + 1)
                    self._results_list.setCurrentRow(row)
                    return True
                if key_event.key() == Qt.Key.Key_Up and self._results_list.count() > 0:
                    row = max(0, self._results_list.currentRow() - 1)
                    self._results_list.setCurrentRow(row)
                    return True
        return super().eventFilter(watched, event)

    def _run_search(self, query: str) -> None:
        matches = self._repo.search(query, limit=50)
        doc_matches = self._repo.search_documents(query, limit=25)
        self._results_list.clear()

        for doc in doc_matches:
            list_item = QListWidgetItem(_format_document_summary(doc))
            list_item.setData(Qt.ItemDataRole.UserRole, doc)
            self._results_list.addItem(list_item)

        for item in matches:
            list_item = QListWidgetItem(_format_item_summary(item, self._use_24h))
            list_item.setData(Qt.ItemDataRole.UserRole, item)
            self._results_list.addItem(list_item)

        total = len(matches) + len(doc_matches)
        if total:
            self._results_list.setCurrentRow(0)
            if query.strip():
                self._status_label.setText(f"{total} matching result{'s' if total != 1 else ''}")
            else:
                self._status_label.setText(f"Recent items & documents ({total})")
        else:
            self._status_label.setText("No matching events, tasks, or documents found.")

    def _accept_current(self) -> None:
        current = self._results_list.currentItem()
        if current is not None:
            self._accept_list_item(current)

    def _accept_list_item(self, list_item: QListWidgetItem) -> None:
        data = list_item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, Document):
            self._selected_document = data
            self._selected_item = None
            self.accept()
        elif isinstance(data, Item):
            self._selected_item = data
            self._selected_document = None
            self.accept()

