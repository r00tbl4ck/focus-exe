"""System tray icon with a live progress indicator and quick controls."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from focus_exe import APP_NAME
from focus_exe.core.controller import AppController
from focus_exe.core.models import TimerState
from focus_exe.core.statistics import format_clock
from focus_exe.ui import icons
from focus_exe.ui.theme import theme


class TrayIcon(QSystemTrayIcon):
    show_requested = Signal()
    toggle_window_requested = Signal()
    mini_requested = Signal()
    pin_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, controller: AppController, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self.engine = controller.engine
        self._last_key: tuple | None = None

        menu = QMenu()
        self.status_action = QAction("", menu)
        self.status_action.setEnabled(False)
        menu.addAction(self.status_action)
        menu.addSeparator()
        self.toggle_action = menu.addAction("Start", self.c.toggle)
        self.skip_action = menu.addAction("Skip", self.c.skip)
        self.reset_action = menu.addAction("Reset", self.c.reset)
        menu.addSeparator()
        self.show_action = menu.addAction("Show window", self.show_requested.emit)
        menu.addAction("Mini timer", self.mini_requested.emit)
        self.pin_action = menu.addAction("Always on top")
        self.pin_action.setCheckable(True)
        self.pin_action.toggled.connect(self.pin_toggled.emit)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_requested.emit)
        self._menu = menu
        self.setContextMenu(menu)

        self.activated.connect(self._on_activated)
        self.engine.tick.connect(self._on_tick)
        self.engine.state_changed.connect(lambda _: self._refresh(force=True))
        self.engine.phase_changed.connect(lambda _: self._refresh(force=True))
        theme().changed.connect(lambda: self._refresh(force=True))
        self._refresh(force=True)

    def set_pinned(self, pinned: bool) -> None:
        self.pin_action.blockSignals(True)
        self.pin_action.setChecked(pinned)
        self.pin_action.blockSignals(False)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.toggle_window_requested.emit()
        elif reason == QSystemTrayIcon.ActivationReason.MiddleClick:
            self.c.toggle()

    def _on_tick(self, _remaining: float, _planned: float) -> None:
        self._refresh()

    def _refresh(self, force: bool = False) -> None:
        state = self.engine.state
        remaining = self.engine.remaining()
        progress = self.engine.progress()
        # Re-render the icon only when it would visibly change (every 1% of progress).
        key = (state, self.engine.phase, round(progress * 100), theme().accent.name())
        if force or key != self._last_key:
            self._last_key = key
            self.setIcon(self._render(progress, state))
        label = "Pause" if state is TimerState.RUNNING else ("Resume" if state is TimerState.PAUSED else "Start")
        self.toggle_action.setText(label)
        self.reset_action.setEnabled(self.engine.core.has_started)
        status = f"{self.engine.phase.label} · {format_clock(remaining)}"
        if state is TimerState.PAUSED:
            status += " (paused)"
        elif state is TimerState.IDLE:
            status += " (ready)"
        self.status_action.setText(status)
        tip = f"{APP_NAME}\n{status}"
        if self.engine.task_name:
            tip += f"\n{self.engine.task_name}"
        self.setToolTip(tip)

    def _render(self, progress: float, state: TimerState) -> QIcon:
        if state is TimerState.IDLE and progress <= 0:
            return icons.app_icon(theme().accent.name())
        color = theme().phase_color(self.engine.phase)
        result = QIcon()
        for size in (16, 22, 24, 32, 48, 64):
            px = QPixmap(size, size)
            px.fill(Qt.GlobalColor.transparent)
            p = QPainter(px)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w = max(2.0, size * 0.14)
            r = QRectF(w / 2 + 0.5, w / 2 + 0.5, size - w - 1, size - w - 1)
            track = QColor(color)
            track.setAlphaF(0.3)
            p.setPen(QPen(track, w))
            p.drawEllipse(r)
            pen = QPen(color, w)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(r, 90 * 16, int(-(1 - progress) * 360 * 16))
            if state is TimerState.PAUSED:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                bw, bh = size * 0.1, size * 0.34
                p.drawRoundedRect(QRectF(size / 2 - bw * 1.6, size / 2 - bh / 2, bw, bh), 1, 1)
                p.drawRoundedRect(QRectF(size / 2 + bw * 0.6, size / 2 - bh / 2, bw, bh), 1, 1)
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                d = size * 0.22
                p.drawEllipse(QRectF(size / 2 - d / 2, size / 2 - d / 2, d, d))
            p.end()
            result.addPixmap(px)
        return result
