"""Statistics dashboard."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from focus_exe.core.controller import AppController
from focus_exe.core.statistics import format_duration
from focus_exe.data.database import DatabaseError
from focus_exe.ui.theme import theme
from focus_exe.ui.widgets.charts import BarChart, Heatmap, minutes_label
from focus_exe.ui.widgets.controls import SegmentedControl
from focus_exe.ui.widgets.layout import Card, ResponsiveGrid, StatCard, label, page_header


class StatsPage(QWidget):
    RANGES = ["Daily", "Weekly", "Monthly"]

    def __init__(self, controller: AppController, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self._dirty = True

        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(32, 24, 32, 28)
        col.setSpacing(18)
        col.addWidget(page_header("Statistics", "Your focus, measured. Only completed focus sessions count."))

        self.cards = {
            "total": StatCard("Total focus", "clock"),
            "sessions": StatCard("Sessions", "target"),
            "average": StatCard("Average session", "timer"),
            "today": StatCard("Today", "sun"),
            "week": StatCard("This week", "calendar"),
            "month": StatCard("This month", "chart"),
            "streak": StatCard("Current streak", "flame"),
            "longest": StatCard("Longest streak", "crown"),
        }
        grid = ResponsiveGrid(min_column_width=190, max_columns=4)
        for card in self.cards.values():
            grid.add(card)
        col.addWidget(grid)

        # productivity chart
        chart_card = Card(spacing=14)
        head = QHBoxLayout()
        self.chart_title = label("Daily focus", "section")
        head.addWidget(self.chart_title)
        head.addStretch(1)
        self.range = SegmentedControl(self.RANGES)
        self.range.changed.connect(lambda _: self._refresh_chart())
        head.addWidget(self.range)
        chart_card.layout_.addLayout(head)
        self.chart_caption = label("", "muted")
        chart_card.layout_.addWidget(self.chart_caption)
        self.chart = BarChart()
        self.chart.setMinimumHeight(240)
        chart_card.layout_.addWidget(self.chart)
        col.addWidget(chart_card)

        # bottom row: heatmap + hours
        self.bottom = QHBoxLayout()
        self.bottom.setSpacing(14)
        heat_card = Card(spacing=10)
        heat_card.layout_.addWidget(label("Activity", "section"))
        heat_card.layout_.addWidget(label("Daily focus over the last 18 weeks", "muted"))
        self.heatmap = Heatmap()
        heat_card.layout_.addWidget(self.heatmap)
        hour_card = Card(spacing=10)
        hour_card.layout_.addWidget(label("Time of day", "section"))
        hour_card.layout_.addWidget(label("When your sessions start", "muted"))
        self.hours = BarChart()
        self.hours.highlight_last = False
        self.hours.setMinimumHeight(170)
        hour_card.layout_.addWidget(self.hours)
        self.bottom.addWidget(heat_card, 1)
        self.bottom.addWidget(hour_card, 1)
        self.bottom_widget = QWidget()
        self.bottom_widget.setLayout(self.bottom)
        self.bottom.setContentsMargins(0, 0, 0, 0)
        col.addWidget(self.bottom_widget)

        tasks_card = Card(spacing=10)
        tasks_card.layout_.addWidget(label("Top tasks", "section"))
        self.tasks_box = QVBoxLayout()
        self.tasks_box.setSpacing(8)
        tasks_card.layout_.addLayout(self.tasks_box)
        col.addWidget(tasks_card)
        col.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        controller.data_changed.connect(self.mark_dirty)
        controller.settings_changed.connect(lambda _: self.mark_dirty())
        theme().changed.connect(self._restyle)

    # ------------------------------------------------------------ refreshing
    def mark_dirty(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()
        else:
            self.chart.replay()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.bottom.setDirection(QHBoxLayout.Direction.LeftToRight if self.width() >= 900 else QHBoxLayout.Direction.TopToBottom)

    def _restyle(self) -> None:
        for card in self.cards.values():
            card.restyle()
        self.update()

    def refresh(self) -> None:
        self._dirty = False
        try:
            s = self.c.stats.summary()
            heat = self.c.stats.heatmap()
            hours = self.c.stats.hourly_distribution()
            top = self.c.stats.top_tasks()
        except DatabaseError as exc:
            self.c.toast.emit(f"Statistics unavailable: {exc}", "error")
            return
        plural = lambda n, w: f"{n} {w}{'s' * (n != 1)}"  # noqa: E731
        self.cards["total"].set(format_duration(s.total_focus_seconds, short=True), f"{s.total_focus_seconds / 3600:.1f} hours overall")
        self.cards["sessions"].set(str(s.total_sessions), f"{plural(s.today_sessions, 'session')} today")
        self.cards["average"].set(format_duration(s.average_session_seconds) if s.total_sessions else "-", "per completed session")
        goal = self.c.settings.daily_goal_minutes * 60
        pct = f"{round(100 * s.today_focus_seconds / goal)}% of daily goal" if goal else "no daily goal"
        self.cards["today"].set(format_duration(s.today_focus_seconds, short=True), pct)
        self.cards["week"].set(format_duration(s.week_focus_seconds, short=True), "since Monday")
        self.cards["month"].set(format_duration(s.month_focus_seconds, short=True), "since the 1st")
        self.cards["streak"].set(plural(s.current_streak, "day"), "keep it going!" if s.current_streak else "complete a session today")
        self.cards["longest"].set(plural(s.longest_streak, "day"), f"best day {format_duration(s.best_day_seconds)}" if s.best_day_seconds else "")

        self.heatmap.set_data(heat, self.c.settings.daily_goal_minutes)
        self.hours.set_data([p.label for p in hours], [p.value for p in hours],
                            [f"{int(p.key):02d}:00 - {int(p.key):02d}:59: {minutes_label(p.value)}" for p in hours])
        self._refresh_chart()

        while self.tasks_box.count():
            item = self.tasks_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not top:
            self.tasks_box.addWidget(label("Name your tasks on the timer page to see where your time goes.", "muted"))
        for name, seconds, count in top:
            row = QHBoxLayout()
            row.addWidget(label(name), 1)
            row.addWidget(label(f"{plural(count, 'session')}", "muted"))
            value = label(format_duration(seconds, short=True))
            value.setMinimumWidth(70)
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(value)
            w = QWidget()
            w.setLayout(row)
            row.setContentsMargins(0, 0, 0, 0)
            self.tasks_box.addWidget(w)

    def _refresh_chart(self) -> None:
        idx = self.range.current_index()
        stats = self.c.stats
        try:
            if idx == 0:
                points = stats.daily_series(14)
                self.chart.goal = self.c.settings.daily_goal_minutes or None
                title, caption = "Daily focus", "Last 14 days"
                tips = [f"{p.key}: {minutes_label(p.value)}" for p in points]
            elif idx == 1:
                points = stats.weekly_series(12)
                self.chart.goal = (self.c.settings.daily_goal_minutes * 7) or None
                title, caption = "Weekly focus", "Last 12 weeks (Monday to Sunday)"
                tips = [f"Week of {p.key}: {minutes_label(p.value)}" for p in points]
            else:
                points = stats.monthly_series(12)
                self.chart.goal = None
                title, caption = "Monthly focus", "Last 12 months"
                tips = [f"{p.key}: {minutes_label(p.value)}" for p in points]
        except DatabaseError as exc:
            self.c.toast.emit(f"Statistics unavailable: {exc}", "error")
            return
        total = sum(p.value for p in points)
        self.chart_title.setText(title)
        self.chart_caption.setText(f"{caption}  ·  {minutes_label(total)} total")
        self.chart.set_data([p.label for p in points], [p.value for p in points], tips)
