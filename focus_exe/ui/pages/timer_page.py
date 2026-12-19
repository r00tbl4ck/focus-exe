"""Main timer page: ring, controls, current task and daily goal."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QSize, QStringListModel, Qt, QTimer
from PySide6.QtWidgets import (
    QBoxLayout,
    QCompleter,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from focus_exe.core import motivation
from focus_exe.core.controller import AppController
from focus_exe.core.models import Phase, TimerState
from focus_exe.core.statistics import format_clock, format_duration
from focus_exe.data.database import DatabaseError
from focus_exe.ui.theme import theme
from focus_exe.ui.widgets.charts import GoalBar
from focus_exe.ui.widgets.controls import SegmentedControl, make_button, refresh_button_icon
from focus_exe.ui.widgets.layout import Card, label
from focus_exe.ui.widgets.progress_ring import ProgressRing

PHASES = [Phase.FOCUS, Phase.SHORT_BREAK, Phase.LONG_BREAK]


class TimerPage(QWidget):
    def __init__(self, controller: AppController, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self.engine = controller.engine

        # ---- left: timer
        self.phase_selector = SegmentedControl([p.label for p in PHASES])
        self.phase_selector.changed.connect(lambda i: self.c.select_phase(PHASES[i]))
        self.ring = ProgressRing()

        self.reset_btn = make_button(icon_name="reset", variant="round", tooltip="Reset session (Ctrl+R)", icon_px=20)
        self.start_btn = make_button("Start", icon_name="play", variant="primary", tooltip="Start / pause (Space)", icon_px=18)
        self.start_btn.setMinimumSize(QSize(150, 52))
        self.start_btn.setStyleSheet("QPushButton { border-radius: 26px; font-size: 12pt; padding: 0 26px; }")
        self.skip_btn = make_button(icon_name="skip", variant="round", tooltip="Skip to next session (Ctrl+N)", icon_px=20)
        self.reset_btn.clicked.connect(self.c.reset)
        self.start_btn.clicked.connect(self.c.toggle)
        self.skip_btn.clicked.connect(self.c.skip)

        controls = QHBoxLayout()
        controls.setSpacing(18)
        controls.addStretch(1)
        controls.addWidget(self.reset_btn)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.skip_btn)
        controls.addStretch(1)

        self.next_label = label("", "muted")
        self.next_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        timer_col = QVBoxLayout()
        timer_col.setSpacing(14)
        selector_row = QHBoxLayout()
        selector_row.addStretch(1)
        selector_row.addWidget(self.phase_selector)
        selector_row.addStretch(1)
        timer_col.addLayout(selector_row)
        timer_col.addWidget(self.ring, 1)
        timer_col.addLayout(controls)
        timer_col.addWidget(self.next_label)
        timer_widget = QWidget()
        timer_widget.setLayout(timer_col)

        # ---- right: task + goal
        task_card = Card(spacing=8)
        task_card.layout_.addWidget(label("CURRENT TASK", "caption"))
        self.task_edit = QLineEdit()
        self.task_edit.setProperty("flat", True)
        self.task_edit.setPlaceholderText("What are you working on?")
        self.task_edit.setMaxLength(200)
        self._completer_model = QStringListModel(self)
        completer = QCompleter(self._completer_model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.task_edit.setCompleter(completer)
        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText("Notes or description (optional)")
        self.desc_edit.setFixedHeight(84)
        task_card.layout_.addWidget(self.task_edit)
        task_card.layout_.addWidget(self.desc_edit)
        self._task_timer = QTimer(self)
        self._task_timer.setSingleShot(True)
        self._task_timer.setInterval(400)
        self._task_timer.timeout.connect(self._commit_task)
        self.task_edit.textChanged.connect(lambda _: self._task_timer.start())
        self.desc_edit.textChanged.connect(self._task_timer.start)
        self.task_edit.editingFinished.connect(self._commit_task)

        goal_card = Card(spacing=10)
        head = QHBoxLayout()
        head.addWidget(label("TODAY", "caption"))
        head.addStretch(1)
        self.goal_pct = label("", "muted")
        head.addWidget(self.goal_pct)
        goal_card.layout_.addLayout(head)
        self.goal_value = label("")
        self.goal_value.setFont(theme().font(16, tabular=True))
        goal_card.layout_.addWidget(self.goal_value)
        self.goal_bar = GoalBar()
        goal_card.layout_.addWidget(self.goal_bar)
        self.goal_detail = label("", "muted")
        goal_card.layout_.addWidget(self.goal_detail)

        self.motivation = label("", "motivation", wrap=True)
        self.motivation.setAlignment(Qt.AlignmentFlag.AlignCenter)

        side_col = QVBoxLayout()
        side_col.setSpacing(14)
        side_col.addWidget(task_card)
        side_col.addWidget(goal_card)
        side_col.addStretch(1)
        self.side_widget = QWidget()
        self.side_widget.setLayout(side_col)

        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.body.setSpacing(28)
        self.body.addWidget(timer_widget, 3)
        self.body.addWidget(self.side_widget, 2)

        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(32, 24, 32, 20)
        root.setSpacing(12)
        root.addLayout(self.body, 1)
        root.addWidget(self.motivation)
        scroll = QScrollArea()  # lets the stacked (narrow) layout scroll on small screens
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.engine.tick.connect(self._on_tick)
        self.engine.state_changed.connect(self._on_state)
        self.engine.phase_changed.connect(self._on_phase)
        self.c.data_changed.connect(self.refresh_today)
        self.c.settings_changed.connect(self._on_settings)
        self.c.task_changed.connect(self._on_task_changed)
        theme().changed.connect(self.restyle)

        self._on_phase(self.engine.phase)
        self._on_state(self.engine.state)
        self._on_settings(self.c.settings)
        self.refresh_today()
        self.refresh_tasks()

    # --------------------------------------------------------------- layout
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        wide = self.width() >= 860
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self.body.direction() != direction:
            self.body.setDirection(direction)
            self.body.setStretch(0, 3 if wide else 1)
            self.body.setStretch(1, 2 if wide else 0)
            self.ring.setMinimumSize(QSize(220, 220) if wide else QSize(320, 320))

    # ------------------------------------------------------------- handlers
    def _on_tick(self, remaining: float, planned: float) -> None:
        self.ring.time_text = format_clock(remaining)
        self.ring.set_progress(1.0 - remaining / planned if planned else 1.0)
        self.ring.update()

    def _on_state(self, state: TimerState) -> None:
        running = state is TimerState.RUNNING
        self.start_btn.setText("Pause" if running else ("Resume" if state is TimerState.PAUSED else "Start"))
        self.start_btn.setProperty("icon_name", "pause" if running else "play")
        refresh_button_icon(self.start_btn)
        self.phase_selector.setEnabled(state is TimerState.IDLE)
        self.reset_btn.setEnabled(self.engine.core.has_started)
        self.ring.set_paused(state is TimerState.PAUSED)
        self._update_next_label()

    def _on_phase(self, phase: Phase) -> None:
        self.phase_selector.set_current_index(PHASES.index(phase))
        color = theme().phase_color(phase)
        self.phase_selector.color = color
        self.ring.set_color(color)
        self.ring.label = phase.label
        self._update_dots()
        self._update_next_label()

    def _on_settings(self, settings) -> None:
        self.motivation.setVisible(settings.show_motivation)
        self.motivation.setText(f"“{motivation.message_for()}”")
        self._update_dots()
        self.refresh_today()

    def _on_task_changed(self, name: str, description: str) -> None:
        if self.task_edit.text().strip() != name:
            self.task_edit.blockSignals(True)
            self.task_edit.setText(name)
            self.task_edit.blockSignals(False)
        if self.desc_edit.toPlainText().strip() != description:
            self.desc_edit.blockSignals(True)
            self.desc_edit.setPlainText(description)
            self.desc_edit.blockSignals(False)
        self.ring.sublabel = name
        self.ring.update()

    def _commit_task(self) -> None:
        self._task_timer.stop()
        self.c.set_task(self.task_edit.text(), self.desc_edit.toPlainText())
        self.ring.sublabel = self.task_edit.text().strip()
        self.ring.update()

    def _update_dots(self) -> None:
        core = self.engine.core
        self.ring.dots_total = core.durations.sessions_before_long
        self.ring.dots_done = core.cycle_position
        self.ring.update()

    def _update_next_label(self) -> None:
        core = self.engine.core
        nxt = core.next_phase()
        n = core.durations.sessions_before_long
        if core.phase is Phase.FOCUS:
            text = f"Session {min(core.cycle_position + 1, n)} of {n}  ·  Next: {nxt.label}"
        else:
            text = f"Next: {nxt.label}"
        self.next_label.setText(text)

    def refresh_today(self) -> None:
        done, goal = self.c.today_progress()
        try:
            sessions = self.c.stats.summary().today_sessions
        except DatabaseError:
            sessions = 0
        self.goal_value.setText(format_duration(done, short=True) if done else "0m")
        if goal:
            ratio = done / goal
            self.goal_bar.set_value(ratio)
            self.goal_pct.setText(f"{min(999, round(ratio * 100))}%")
            left = max(0, goal - done)
            tail = "Goal reached!" if left == 0 else f"{format_duration(left)} to go"
            self.goal_detail.setText(f"Goal {format_duration(goal)}  ·  {tail}  ·  {sessions} session{'s' * (sessions != 1)}")
        else:
            self.goal_bar.set_value(0)
            self.goal_pct.setText("")
            self.goal_detail.setText(f"No daily goal set  ·  {sessions} session{'s' * (sessions != 1)}")
        self.motivation.setText(f"“{motivation.message_for(date.today())}”")
        self._update_dots()
        self._update_next_label()

    def refresh_tasks(self) -> None:
        try:
            self._completer_model.setStringList(self.c.db.recent_task_names())
        except DatabaseError:
            pass

    def restyle(self) -> None:
        for btn in (self.reset_btn, self.start_btn, self.skip_btn):
            refresh_button_icon(btn)
        self._on_phase(self.engine.phase)
        self.goal_value.setFont(theme().font(16, tabular=True))
        self.goal_bar.update()

    def focus_task(self) -> None:
        self.task_edit.setFocus()
        self.task_edit.selectAll()

