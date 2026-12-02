"""Non-blocking bottom toast widget with Undo action."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class UndoToast(QFrame):
    """Floating bottom-center toast notification offering a 1-click Undo button."""

    undo_clicked = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("undoToast")
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 10, 8)
        layout.setSpacing(10)

        self._message = QLabel(self)
        self._message.setObjectName("toastMessage")
        layout.addWidget(self._message)

        self._undo_btn = QPushButton("Undo", self)
        self._undo_btn.setObjectName("toastUndoButton")
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.setToolTip("Undo (Ctrl+Z)")
        self._undo_btn.clicked.connect(self._handle_undo)
        layout.addWidget(self._undo_btn)

        close_btn = QPushButton("×", self)
        close_btn.setObjectName("toastCloseButton")
        close_btn.setFixedSize(22, 22)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        layout.addWidget(close_btn)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, *, show_undo: bool = True, duration_ms: int = 6000) -> None:
        self._message.setText(text)
        self._undo_btn.setVisible(show_undo)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(duration_ms)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        self.adjustSize()
        x = max(12, (parent.width() - self.width()) // 2)
        y = max(12, parent.height() - self.height() - 18)
        self.move(x, y)

    def _handle_undo(self) -> None:
        self._timer.stop()
        self.hide()
        self.undo_clicked.emit()

