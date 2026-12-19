"""Compact, frameless, always-on-top timer window."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QMenu, QVBoxLayout, QWidget

from focus_exe.core.controller import AppController
from focus_exe.core.models import Phase, TimerState
from focus_exe.core.statistics import format_clock
from focus_exe.ui.theme import theme
from focus_exe.ui.widgets.controls import make_button, refresh_button_icon
from focus_exe.ui.widgets.layout import label
from focus_exe.ui.widgets.progress_ring import ProgressRing


class MiniTimer(QWidget):
    restore_requested = Signal()

    def __init__(self, controller: AppController) -> None:
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.c = controller
        self.engine = controller.engine
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Focus.exe mini timer")
        self.setFixedSize(330, 92)

        self.ring = ProgressRing(compact=True)
        self.ring.setFixedSize(60, 60)
        self.time = label("25:00")
        self.phase = label("FOCUS", "caption")
        self.task = label("", "muted")
        self.task.setFixedWidth(130)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addStretch(1)
        text.addWidget(self.phase)
        text.addWidget(self.time)
        text.addWidget(self.task)
        text.addStretch(1)

        self.toggle_btn = make_button(icon_name="play", variant="icon", tooltip="Start / pause", icon_px=18)
        self.skip_btn = make_button(icon_name="skip", variant="icon", tooltip="Skip", icon_px=16)
        self.expand_btn = make_button(icon_name="expand", variant="icon", tooltip="Open the full window", icon_px=16)
        self.toggle_btn.clicked.connect(self.c.toggle)
        self.skip_btn.clicked.connect(self.c.skip)
        self.expand_btn.clicked.connect(self.restore_requested.emit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 12)
        layout.setSpacing(12)
        layout.addWidget(self.ring)
        layout.addLayout(text, 1)
        layout.addWidget(self.toggle_btn)
        layout.addWidget(self.skip_btn)
        layout.addWidget(self.expand_btn)

        self.engine.tick.connect(self._on_tick)
        self.engine.state_changed.connect(self._on_state)
        self.engine.phase_changed.connect(self._on_phase)
        self.c.task_changed.connect(lambda n, _d: self._set_task(n))
        theme().changed.connect(self.restyle)
        self.restyle()
        self._on_phase(self.engine.phase)
        self._on_state(self.engine.state)
        self._set_task(self.engine.task_name)
        self._on_tick(self.engine.remaining(), float(self.engine.core.planned))

    def restyle(self) -> None:
        f = theme().font(17, QFont.Weight.Bold, tabular=True)
        self.time.setFont(f)
        for b in (self.toggle_btn, self.skip_btn, self.expand_btn):
            refresh_button_icon(b)
        self._on_phase(self.engine.phase)
        self.update()

    def _set_task(self, name: str) -> None:
        self.task.setText(self.task.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 128))
        self.task.setVisible(bool(name))

    def _on_tick(self, remaining: float, planned: float) -> None:
        self.time.setText(format_clock(remaining))
        self.ring.set_progress(1 - remaining / planned if planned else 1, animate=False)

    def _on_state(self, state: TimerState) -> None:
        self.toggle_btn.setProperty("icon_name", "pause" if state is TimerState.RUNNING else "play")
        refresh_button_icon(self.toggle_btn)
        self.ring.set_paused(state is TimerState.PAUSED)

    def _on_phase(self, phase: Phase) -> None:
        color = theme().phase_color(phase)
        self.ring.set_color(color, animate=False)
        self.phase.setText(phase.label.upper())
        self.phase.setStyleSheet(f"color: {color.name()};")

    def set_on_top(self, on_top: bool) -> None:
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
        if visible:
            self.show()

    # --------------------------------------------------------------- moving
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.windowHandle()
            if handle is not None and handle.startSystemMove():
                return
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        drag = getattr(self, "_drag", None)
        if drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - drag)

    def mouseReleaseEvent(self, _event) -> None:
        self._drag = None

    def mouseDoubleClickEvent(self, _event) -> None:
        self.restore_requested.emit()

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.addAction("Start / pause", self.c.toggle)
        menu.addAction("Skip", self.c.skip)
        menu.addAction("Reset", self.c.reset)
        menu.addSeparator()
        menu.addAction("Open full window", self.restore_requested.emit)
        menu.exec(event.globalPos())

    def saved_position(self) -> list[int]:
        pos = self.pos()
        return [pos.x(), pos.y()]

    def restore_position(self, pos: list | None) -> None:
        if isinstance(pos, list) and len(pos) == 2:
            point = QPoint(int(pos[0]), int(pos[1]))
            screen = self.screen().availableGeometry() if self.screen() else None
            if screen is None or screen.adjusted(-50, -50, 50, 50).contains(point):
                self.move(point)
                return
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen is not None:
            self.move(screen.right() - self.width() - 24, screen.bottom() - self.height() - 24)

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        bg = QColor(t.palette.surface)
        bg.setAlphaF(0.97)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(t.palette.border), 1))
        p.drawPath(path)
        p.end()
