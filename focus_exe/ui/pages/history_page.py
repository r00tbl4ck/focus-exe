"""Session history with search, filters and CSV export."""

from __future__ import annotations

import csv
from datetime import date, timedelta

from PySide6.QtCore import QAbstractTableModel, QDate, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from focus_exe.core.controller import AppController
from focus_exe.core.models import Phase, SessionRecord, SessionStatus
from focus_exe.core.statistics import format_duration
from focus_exe.data.database import DatabaseError, HistoryFilter
from focus_exe.ui import icons
from focus_exe.ui.theme import theme, with_alpha
from focus_exe.ui.widgets.controls import make_button
from focus_exe.ui.widgets.layout import label, page_header

COLUMNS = ["Date", "Start", "Finish", "Duration", "Type", "Task", "Status"]
STATUS_COL = 6


class HistoryModel(QAbstractTableModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.rows: list[SessionRecord] = []

    def set_rows(self, rows: list[SessionRecord]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section].upper()
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return [
                r.started_at.strftime("%a %d %b %Y"),
                r.started_at.strftime("%H:%M"),
                r.ended_at.strftime("%H:%M"),
                format_duration(r.actual_seconds),
                r.phase.label,
                r.task_name or ("-" if r.phase is Phase.FOCUS else ""),
                r.status.label,
            ][col]
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 5 and (r.task_name or r.description):
                return f"<b>{r.task_name or 'Untitled'}</b><br>{r.description}".replace("\n", "<br>")
            if col == 3:
                return f"Planned {format_duration(r.planned_seconds)}, paused {r.pause_count}×"
        if role == Qt.ItemDataRole.ForegroundRole and col in (1, 2, 4):
            return QColor(theme().palette.muted)
        if role == Qt.ItemDataRole.UserRole:
            return r
        return None


class StatusDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option, index) -> None:
        record: SessionRecord = index.data(Qt.ItemDataRole.UserRole)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""  # draw the cell background/selection only; the pill is painted below
        opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        t = theme()
        color = {
            SessionStatus.COMPLETED: QColor(t.palette.success),
            SessionStatus.SKIPPED: QColor(t.palette.muted),
            SessionStatus.INTERRUPTED: QColor(t.palette.warning),
        }[record.status]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = record.status.label
        fm = option.fontMetrics
        w = fm.horizontalAdvance(text) + 20
        h = 22
        r = QRectF(option.rect.left() + 8, option.rect.center().y() - h / 2, w, h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(with_alpha(color, 0.16))
        painter.drawRoundedRect(r, h / 2, h / 2)
        painter.setPen(color)
        painter.drawText(r, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class HistoryPage(QWidget):
    RANGES = ["All time", "Today", "Last 7 days", "Last 30 days", "This month", "Custom range"]

    def __init__(self, controller: AppController, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self._dirty = True

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 24, 32, 24)
        root.setSpacing(16)
        header = QHBoxLayout()
        header.addWidget(page_header("History", "Every session you have run, newest first."), 1)
        self.export_btn = make_button("Export CSV", "download", tooltip="Export the filtered sessions")
        self.export_btn.clicked.connect(self._export)
        header.addWidget(self.export_btn, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(header)

        bar = QHBoxLayout()
        bar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search tasks and notes")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", theme().palette.muted, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.kind = QComboBox()
        self.kind.addItem("All types", None)
        for phase in Phase:
            self.kind.addItem(phase.label, phase.value)
        self.status = QComboBox()
        self.status.addItem("Any status", None)
        for st in SessionStatus:
            self.status.addItem(st.label, st.value)
        self.range = QComboBox()
        self.range.addItems(self.RANGES)
        self.date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self.date_to = QDateEdit(QDate.currentDate())
        for d in (self.date_from, self.date_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd MMM yyyy")
            d.setVisible(False)
        bar.addWidget(self.search, 2)
        bar.addWidget(self.kind)
        bar.addWidget(self.status)
        bar.addWidget(self.range)
        bar.addWidget(self.date_from)
        bar.addWidget(self.date_to)
        root.addLayout(bar)

        self.model = HistoryModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setItemDelegateForColumn(STATUS_COL, StatusDelegate(self.table))
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col in range(len(COLUMNS)):
            hh.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)
        self.empty = label("No sessions match these filters.", "muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.empty)
        self.summary = label("", "muted")
        root.addWidget(self.summary)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)
        self.search.textChanged.connect(lambda _: self._debounce.start())
        for combo in (self.kind, self.status):
            combo.currentIndexChanged.connect(lambda _: self.refresh())
        self.range.currentIndexChanged.connect(self._on_range)
        self.date_from.dateChanged.connect(lambda _: self.refresh())
        self.date_to.dateChanged.connect(lambda _: self.refresh())
        controller.data_changed.connect(self.mark_dirty)
        theme().changed.connect(self.table.viewport().update)

    def mark_dirty(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def _on_range(self, index: int) -> None:
        custom = index == len(self.RANGES) - 1
        self.date_from.setVisible(custom)
        self.date_to.setVisible(custom)
        self.refresh()

    def current_filter(self) -> HistoryFilter:
        today = date.today()
        idx = self.range.currentIndex()
        start = end = None
        if idx == 1:
            start = end = today
        elif idx == 2:
            start, end = today - timedelta(days=6), today
        elif idx == 3:
            start, end = today - timedelta(days=29), today
        elif idx == 4:
            start, end = today.replace(day=1), today
        elif idx == 5:
            start, end = self.date_from.date().toPython(), self.date_to.date().toPython()
            if start > end:
                start, end = end, start
        return HistoryFilter(
            search=self.search.text(),
            kind=self.kind.currentData(),
            status=self.status.currentData(),
            date_from=start,
            date_to=end,
        )

    def refresh(self) -> None:
        self._dirty = False
        try:
            rows = self.c.db.history(self.current_filter())
        except DatabaseError as exc:
            self.c.toast.emit(f"Could not load history: {exc}", "error")
            return
        self.model.set_rows(rows)
        self.empty.setVisible(not rows)
        focus = sum(r.actual_seconds for r in rows if r.phase is Phase.FOCUS and r.status is SessionStatus.COMPLETED)
        completed = sum(1 for r in rows if r.status is SessionStatus.COMPLETED)
        self.summary.setText(
            f"{len(rows)} session{'s' * (len(rows) != 1)}  ·  {completed} completed  ·  "
            f"{format_duration(focus)} of completed focus"
        )
        self.export_btn.setEnabled(bool(rows))

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export history", f"focus-history-{date.today()}.csv", "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["date", "start", "finish", "type", "status", "planned_minutes",
                                 "actual_minutes", "pauses", "task", "description"])
                for r in self.model.rows:
                    writer.writerow([
                        r.started_at.date().isoformat(), r.started_at.strftime("%H:%M:%S"),
                        r.ended_at.strftime("%H:%M:%S"), r.phase.value, r.status.value,
                        round(r.planned_seconds / 60, 2), round(r.actual_seconds / 60, 2),
                        r.pause_count, r.task_name, r.description,
                    ])
        except OSError as exc:
            self.c.toast.emit(f"Export failed: {exc}", "error")
            return
        self.c.toast.emit(f"Exported {len(self.model.rows)} sessions.", "success")
