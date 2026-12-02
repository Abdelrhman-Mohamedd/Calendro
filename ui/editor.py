"""Unified Layout B modal editor with segmented pills, duration chips, and auto-shifted end times."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.models import Item, ItemKind, ScheduleKind
from core.validation import ValidationError, validate_item


class ItemEditorDialog(QDialog):
    """Editor shared by events, scheduled tasks, all-day entries, and unscheduled Inbox tasks."""

    def __init__(
        self,
        *,
        existing_item: Item | None = None,
        default_kind: ItemKind = ItemKind.EVENT,
        default_schedule: ScheduleKind = ScheduleKind.TIMED,
        default_date: date | None = None,
        default_hour: int = 9,
        use_24h: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._existing = existing_item
        self._use_24h = use_24h
        self._result_item: Item | None = None
        self._delete_requested = False
        self._last_start_qdate: QDate | None = None
        self._duration_minutes: int = 60
        self._updating_times: bool = False

        self.setWindowTitle("Edit Item" if existing_item else "New Item")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        # Validation error banner
        self._error_banner = QLabel()
        self._error_banner.setObjectName("errorBanner")
        self._error_banner.setWordWrap(True)
        self._error_banner.hide()
        root.addWidget(self._error_banner)

        form = QFormLayout()
        form.setSpacing(11)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Segmented Kind selector: [ Event | Task ]
        kind_track = QFrame(self)
        kind_track.setObjectName("segmentTrack")
        kind_track.setFixedHeight(32)
        kind_layout = QHBoxLayout(kind_track)
        kind_layout.setContentsMargins(3, 3, 3, 3)
        kind_layout.setSpacing(2)

        self._event_btn = QPushButton("Event", kind_track)
        self._event_btn.setObjectName("segmentItem")
        self._event_btn.setCheckable(True)
        self._event_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._task_btn = QPushButton("Task", kind_track)
        self._task_btn.setObjectName("segmentItem")
        self._task_btn.setCheckable(True)
        self._task_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._kind_group = QButtonGroup(self)
        self._kind_group.setExclusive(True)
        self._kind_group.addButton(self._event_btn)
        self._kind_group.addButton(self._task_btn)
        kind_layout.addWidget(self._event_btn, 1)
        kind_layout.addWidget(self._task_btn, 1)
        form.addRow("Type:", kind_track)

        # Title
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Title")
        form.addRow("Title:", self._title_edit)

        # Segmented Schedule selector: [ Timed | All day | Inbox ]
        sched_track = QFrame(self)
        sched_track.setObjectName("segmentTrack")
        sched_track.setFixedHeight(32)
        sched_layout = QHBoxLayout(sched_track)
        sched_layout.setContentsMargins(3, 3, 3, 3)
        sched_layout.setSpacing(2)

        self._timed_btn = QPushButton("Timed", sched_track)
        self._timed_btn.setObjectName("segmentItem")
        self._timed_btn.setCheckable(True)
        self._timed_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._all_day_btn = QPushButton("All day", sched_track)
        self._all_day_btn.setObjectName("segmentItem")
        self._all_day_btn.setCheckable(True)
        self._all_day_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        self._unscheduled_btn = QPushButton("Inbox", sched_track)
        self._unscheduled_btn.setObjectName("segmentItem")
        self._unscheduled_btn.setCheckable(True)
        self._unscheduled_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._unscheduled_btn.setToolTip("Keep unscheduled in Inbox (Tasks only)")

        self._sched_group = QButtonGroup(self)
        self._sched_group.setExclusive(True)
        self._sched_group.addButton(self._timed_btn)
        self._sched_group.addButton(self._all_day_btn)
        self._sched_group.addButton(self._unscheduled_btn)
        sched_layout.addWidget(self._timed_btn, 1)
        sched_layout.addWidget(self._all_day_btn, 1)
        sched_layout.addWidget(self._unscheduled_btn, 1)
        form.addRow("Schedule:", sched_track)

        # Date & time fields
        time_fmt = "HH:mm" if use_24h else "h:mm AP"

        self._start_date_edit = QDateEdit()
        self._start_date_edit.setCalendarPopup(True)
        self._start_date_edit.setDisplayFormat("yyyy-MM-dd")

        self._start_time_edit = QTimeEdit()
        self._start_time_edit.setDisplayFormat(time_fmt)

        start_row = QHBoxLayout()
        start_row.setContentsMargins(0, 0, 0, 0)
        start_row.setSpacing(8)
        start_row.addWidget(self._start_date_edit, 1)
        start_row.addWidget(self._start_time_edit, 1)
        self._start_row_widget = QWidget()
        self._start_row_widget.setLayout(start_row)
        self._start_label = QLabel("Starts:")
        form.addRow(self._start_label, self._start_row_widget)

        self._end_date_edit = QDateEdit()
        self._end_date_edit.setCalendarPopup(True)
        self._end_date_edit.setDisplayFormat("yyyy-MM-dd")

        self._end_time_edit = QTimeEdit()
        self._end_time_edit.setDisplayFormat(time_fmt)

        end_row = QHBoxLayout()
        end_row.setContentsMargins(0, 0, 0, 0)
        end_row.setSpacing(8)
        end_row.addWidget(self._end_date_edit, 1)
        end_row.addWidget(self._end_time_edit, 1)
        self._end_row_widget = QWidget()
        self._end_row_widget.setLayout(end_row)
        self._end_label = QLabel("Ends:")
        form.addRow(self._end_label, self._end_row_widget)

        # Quick duration chips (30m, 1h, 2h) for timed entries
        chips_layout = QHBoxLayout()
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(6)
        self._duration_chips: list[tuple[int, QPushButton]] = []
        for minutes, label in ((30, "30m"), (60, "1h"), (120, "2h")):
            chip = QPushButton(label)
            chip.setObjectName("durationChip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _checked=False, m=minutes: self.apply_duration_minutes(m))
            chips_layout.addWidget(chip)
            self._duration_chips.append((minutes, chip))
        chips_layout.addStretch(1)
        self._chips_widget = QWidget()
        self._chips_widget.setLayout(chips_layout)
        self._chips_label = QLabel("Duration:")
        form.addRow(self._chips_label, self._chips_widget)

        # Completion checkbox (Tasks only)
        self._completed_check = QCheckBox("Completed")
        self._completed_label = QLabel("Status:")
        form.addRow(self._completed_label, self._completed_check)

        # Notes
        self._notes_edit = QPlainTextEdit()
        self._notes_edit.setPlaceholderText("Optional description or notes…")
        self._notes_edit.setMaximumHeight(110)
        form.addRow("Notes:", self._notes_edit)

        root.addLayout(form)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        if existing_item is not None:
            delete_btn = QPushButton("Delete")
            delete_btn.setObjectName("dangerButton")
            delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            delete_btn.clicked.connect(self._handle_delete)
            btn_row.addWidget(delete_btn)

        btn_row.addStretch(1)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("ghostButton")
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save")
        save_btn.setObjectName("primaryButton")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._handle_save)
        btn_row.addWidget(save_btn)

        root.addLayout(btn_row)

        base_date = default_date or date.today()
        self._populate(
            existing_item=existing_item,
            default_kind=default_kind,
            default_schedule=default_schedule,
            base_date=base_date,
            default_hour=default_hour,
        )

        # Wire reactive transitions
        self._event_btn.toggled.connect(self._sync_field_states)
        self._task_btn.toggled.connect(self._sync_field_states)
        self._timed_btn.toggled.connect(self._sync_field_states)
        self._all_day_btn.toggled.connect(self._sync_field_states)
        self._unscheduled_btn.toggled.connect(self._sync_field_states)
        self._start_date_edit.dateChanged.connect(self._handle_start_date_changed)
        self._start_time_edit.timeChanged.connect(self._handle_start_time_changed)
        self._end_time_edit.timeChanged.connect(self._handle_end_time_changed)
        self._end_date_edit.dateChanged.connect(self._handle_end_time_changed)

        self._sync_field_states()
        self._title_edit.setFocus()

    @property
    def result_item(self) -> Item | None:
        return self._result_item

    @property
    def delete_requested(self) -> bool:
        return self._delete_requested

    def _current_start_dt(self) -> datetime:
        d = self._start_date_edit.date()
        t = self._start_time_edit.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute())

    def _current_end_dt(self) -> datetime:
        d = self._end_date_edit.date()
        t = self._end_time_edit.time()
        return datetime(d.year(), d.month(), d.day(), t.hour(), t.minute())

    def _set_end_dt(self, target: datetime) -> None:
        self._updating_times = True
        try:
            self._end_date_edit.setDate(QDate(target.year, target.month, target.day))
            self._end_time_edit.setTime(QTime(target.hour, target.minute))
        finally:
            self._updating_times = False

    def apply_duration_minutes(self, minutes: int) -> None:
        """Set end date-time to start + `minutes` and remember the chosen duration."""
        self._duration_minutes = max(15, minutes)
        self._set_end_dt(self._current_start_dt() + timedelta(minutes=self._duration_minutes))

    def _populate(
        self,
        *,
        existing_item: Item | None,
        default_kind: ItemKind,
        default_schedule: ScheduleKind,
        base_date: date,
        default_hour: int,
    ) -> None:
        if existing_item is not None:
            if existing_item.is_event:
                self._event_btn.setChecked(True)
            else:
                self._task_btn.setChecked(True)

            self._title_edit.setText(existing_item.title)
            self._notes_edit.setPlainText(existing_item.notes)
            self._completed_check.setChecked(existing_item.completed)

            if existing_item.schedule_kind == ScheduleKind.TIMED and existing_item.local_start and existing_item.local_end:
                self._timed_btn.setChecked(True)
                sd = existing_item.local_start.date()
                ed = existing_item.local_end.date()
                st = existing_item.local_start.time()
                et = existing_item.local_end.time()
                delta_min = int((existing_item.local_end - existing_item.local_start).total_seconds() // 60)
                self._duration_minutes = max(15, delta_min)
            elif existing_item.schedule_kind == ScheduleKind.ALL_DAY and existing_item.start_date and existing_item.end_date:
                self._all_day_btn.setChecked(True)
                sd = existing_item.start_date
                ed = existing_item.end_date - timedelta(days=1)
                st = time(9, 0)
                et = time(10, 0)
                self._duration_minutes = 60
            else:
                self._unscheduled_btn.setChecked(True)
                sd = base_date
                ed = base_date
                st = time(default_hour, 0)
                et = time((default_hour + 1) % 24, 0)
                self._duration_minutes = 60
        else:
            if default_kind == ItemKind.EVENT:
                self._event_btn.setChecked(True)
            else:
                self._task_btn.setChecked(True)

            if default_schedule == ScheduleKind.NONE and default_kind == ItemKind.TASK:
                self._unscheduled_btn.setChecked(True)
            elif default_schedule == ScheduleKind.ALL_DAY:
                self._all_day_btn.setChecked(True)
            else:
                self._timed_btn.setChecked(True)

            sd = base_date
            ed = base_date if default_hour < 23 else base_date + timedelta(days=1)
            st = time(default_hour, 0)
            et = time((default_hour + 1) % 24, 0)
            self._duration_minutes = 60

        start_qdate = QDate(sd.year, sd.month, sd.day)
        end_qdate = QDate(ed.year, ed.month, ed.day)
        self._last_start_qdate = start_qdate
        self._updating_times = True
        try:
            self._start_date_edit.setDate(start_qdate)
            self._end_date_edit.setDate(end_qdate)
            self._start_time_edit.setTime(QTime(st.hour, st.minute))
            self._end_time_edit.setTime(QTime(et.hour, et.minute))
        finally:
            self._updating_times = False

    def _handle_start_date_changed(self, new_qdate: QDate) -> None:
        if self._updating_times:
            return
        if self._timed_btn.isChecked():
            self._set_end_dt(self._current_start_dt() + timedelta(minutes=self._duration_minutes))
        else:
            if self._last_start_qdate is not None and self._end_date_edit.date() == self._last_start_qdate:
                self._end_date_edit.setDate(new_qdate)
            elif self._end_date_edit.date() < new_qdate:
                self._end_date_edit.setDate(new_qdate)
        self._last_start_qdate = new_qdate

    def _handle_start_time_changed(self, _new_time: QTime) -> None:
        if self._updating_times or not self._timed_btn.isChecked():
            return
        self._set_end_dt(self._current_start_dt() + timedelta(minutes=self._duration_minutes))

    def _handle_end_time_changed(self, _val) -> None:
        if self._updating_times or not self._timed_btn.isChecked():
            return
        diff = int((self._current_end_dt() - self._current_start_dt()).total_seconds() // 60)
        if diff > 0:
            self._duration_minutes = diff

    def _sync_field_states(self) -> None:
        is_event = self._event_btn.isChecked()
        self._unscheduled_btn.setEnabled(not is_event)
        if is_event and self._unscheduled_btn.isChecked():
            self._timed_btn.setChecked(True)

        self._completed_check.setVisible(not is_event)
        self._completed_label.setVisible(not is_event)
        if is_event:
            self._completed_check.setChecked(False)

        is_unscheduled = self._unscheduled_btn.isChecked()
        is_all_day = self._all_day_btn.isChecked()

        show_dates = not is_unscheduled
        show_times = not is_unscheduled and not is_all_day

        self._start_label.setVisible(show_dates)
        self._start_row_widget.setVisible(show_dates)
        self._end_label.setVisible(show_dates)
        self._end_row_widget.setVisible(show_dates)
        self._start_time_edit.setVisible(show_times)
        self._end_time_edit.setVisible(show_times)
        self._chips_label.setVisible(show_times)
        self._chips_widget.setVisible(show_times)

        self._error_banner.hide()

    def _handle_delete(self) -> None:
        if self._existing is None:
            return
        reply = QMessageBox.question(
            self,
            "Delete Item",
            f"Delete '{self._existing.title}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._delete_requested = True
            self.accept()

    def _handle_save(self) -> None:
        kind = ItemKind.EVENT if self._event_btn.isChecked() else ItemKind.TASK
        if self._unscheduled_btn.isChecked():
            schedule_kind = ScheduleKind.NONE
        elif self._all_day_btn.isChecked():
            schedule_kind = ScheduleKind.ALL_DAY
        else:
            schedule_kind = ScheduleKind.TIMED

        sd_q = self._start_date_edit.date()
        ed_q = self._end_date_edit.date()
        st_q = self._start_time_edit.time()
        et_q = self._end_time_edit.time()

        local_start: datetime | None = None
        local_end: datetime | None = None
        start_date: date | None = None
        end_date: date | None = None

        if schedule_kind == ScheduleKind.TIMED:
            local_start = datetime(sd_q.year(), sd_q.month(), sd_q.day(), st_q.hour(), st_q.minute())
            local_end = datetime(ed_q.year(), ed_q.month(), ed_q.day(), et_q.hour(), et_q.minute())
        elif schedule_kind == ScheduleKind.ALL_DAY:
            start_date = date(sd_q.year(), sd_q.month(), sd_q.day())
            inclusive_end = date(ed_q.year(), ed_q.month(), ed_q.day())
            end_date = inclusive_end + timedelta(days=1)

        candidate = Item(
            id=self._existing.id if self._existing else None,
            kind=kind,
            title=self._title_edit.text(),
            notes=self._notes_edit.toPlainText(),
            completed=self._completed_check.isChecked() if kind == ItemKind.TASK else False,
            schedule_kind=schedule_kind,
            local_start=local_start,
            local_end=local_end,
            start_date=start_date,
            end_date=end_date,
            created_at=self._existing.created_at if self._existing else "",
            updated_at=self._existing.updated_at if self._existing else "",
        )

        try:
            validated = validate_item(candidate)
        except ValidationError as exc:
            self._error_banner.setText(str(exc))
            self._error_banner.show()
            return

        self._result_item = validated
        self.accept()
