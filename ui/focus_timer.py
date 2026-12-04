"""Quiet offline Focus / Pomodoro countdown pill for Calendro's top header bar."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QHBoxLayout, QInputDialog, QMenu, QPushButton, QWidget

from ui.icons import timer_icon
from ui.styles import LIGHT_THEME, ThemePalette

FOCUS_PRESETS: tuple[tuple[int, str], ...] = (
    (25, "25m Pomodoro"),
    (50, "50m Deep Work"),
    (15, "15m Sprint"),
    (5, "5m Short Break"),
)


class FocusTimerWidget(QWidget):
    """Minimal header Focus/Pomodoro pill: 1-click presets, pause/resume, custom duration, finish signal."""

    session_completed = Signal(str)  # (preset_label,)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette: ThemePalette = LIGHT_THEME
        self._total_seconds: int = 25 * 60
        self._remaining_seconds: int = 25 * 60
        self._running: bool = False
        self._started: bool = False
        self._session_label: str = "25m Pomodoro"

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._on_tick)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._btn = QPushButton("Focus", self)
        self._btn.setObjectName("docActionPill")
        self._btn.setCheckable(True)
        self._btn.setIconSize(QSize(14, 14))
        self._btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn.setToolTip("Quiet Focus / Pomodoro timer — click to start or pick duration")
        self._btn.clicked.connect(self._on_clicked)
        self._btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._btn.customContextMenuRequested.connect(lambda _pos: self._open_menu())
        layout.addWidget(self._btn)

        self.apply_palette(LIGHT_THEME)

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def remaining_seconds(self) -> int:
        return self._remaining_seconds

    def apply_palette(self, palette: ThemePalette) -> None:
        self._palette = palette
        self._sync_visuals()

    def start_preset(self, minutes: int, label: str | None = None) -> None:
        mins = max(1, min(180, int(minutes)))
        self._total_seconds = mins * 60
        self._remaining_seconds = self._total_seconds
        self._session_label = label or f"{mins}m Focus"
        self._started = True
        self._running = True
        self._tick_timer.start()
        self._sync_visuals()

    def pause(self) -> None:
        if not self._started:
            return
        self._running = False
        self._tick_timer.stop()
        self._sync_visuals()

    def resume(self) -> None:
        if not self._started or self._remaining_seconds <= 0:
            return
        self._running = True
        self._tick_timer.start()
        self._sync_visuals()

    def reset(self) -> None:
        self._tick_timer.stop()
        self._running = False
        self._started = False
        self._remaining_seconds = self._total_seconds
        self._sync_visuals()

    def _on_clicked(self) -> None:
        if not self._started:
            self._open_menu()
            self._sync_visuals()
            return
        if self._running:
            self.pause()
        else:
            self.resume()

    def _open_menu(self) -> None:
        menu = QMenu(self)
        if self._started:
            toggle_lbl = "Pause Timer" if self._running else "Resume Timer"
            toggle_act = menu.addAction(toggle_lbl)
            toggle_act.triggered.connect(self.pause if self._running else self.resume)
            reset_act = menu.addAction("Reset / Stop")
            reset_act.triggered.connect(self.reset)
            menu.addSeparator()

        for mins, label in FOCUS_PRESETS:
            act = menu.addAction(f"Start {label}")
            act.triggered.connect(lambda _=False, m=mins, lbl=label: self.start_preset(m, lbl))

        menu.addSeparator()
        custom_act = menu.addAction("Custom Minutes…")
        custom_act.triggered.connect(self._prompt_custom_minutes)
        menu.exec(self._btn.mapToGlobal(self._btn.rect().bottomLeft()))

    def _prompt_custom_minutes(self) -> None:
        mins, ok = QInputDialog.getInt(
            self,
            "Custom Focus Timer",
            "Duration (minutes):",
            25,
            1,
            180,
            5,
        )
        if ok:
            self.start_preset(mins, f"{mins}m Focus")

    def _on_tick(self) -> None:
        if not self._running:
            return
        self._remaining_seconds = max(0, self._remaining_seconds - 1)
        if self._remaining_seconds == 0:
            finished_label = self._session_label
            self._tick_timer.stop()
            self._running = False
            self._started = False
            self._remaining_seconds = self._total_seconds
            self._sync_visuals()
            QApplication.beep()
            self.session_completed.emit(finished_label)
            return
        self._sync_visuals()

    def _sync_visuals(self) -> None:
        mins, secs = divmod(self._remaining_seconds, 60)
        if self._running:
            self._btn.setChecked(True)
            self._btn.setText(f"{mins:02d}:{secs:02d}")
            self._btn.setIcon(timer_icon(self._palette.now_line, 14))
            self._btn.setToolTip(f"{self._session_label} running — click to pause, right-click for options")
        elif self._started:
            self._btn.setChecked(False)
            self._btn.setText(f"⏸ {mins:02d}:{secs:02d}")
            self._btn.setIcon(timer_icon(self._palette.text_secondary, 14))
            self._btn.setToolTip(f"{self._session_label} paused — click to resume, right-click to reset")
        else:
            self._btn.setChecked(False)
            self._btn.setText("Focus")
            self._btn.setIcon(timer_icon(self._palette.text_secondary, 14))
            self._btn.setToolTip("Quiet Focus / Pomodoro timer (25m / 50m / custom)")

