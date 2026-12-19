"""Custom-painted, animated charts (bar chart and calendar heatmap)."""

from __future__ import annotations

import math
from datetime import date
from typing import Callable

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from focus_exe.ui.theme import mix, theme, with_alpha


_MINUTE_STEPS = (5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240, 300, 360, 480, 600, 720, 900, 1200, 1500, 1800, 2400, 3000, 3600)


def _nice_max(value: float, ticks: int = 4) -> float:
    """Axis maximum such that each of ``ticks`` grid steps is a round number of minutes."""
    if value <= 0:
        return 60.0
    for step in _MINUTE_STEPS:
        if step * ticks >= value:
            return float(step * ticks)
    step = 10 ** math.ceil(math.log10(value / ticks))
    return float(step * ticks)


def minutes_label(minutes: float) -> str:
    minutes = round(minutes)
    if minutes >= 60:
        h, m = divmod(minutes, 60)
        return f"{h}h" if m == 0 else f"{h}h {m}m"
    return f"{minutes}m"


class BarChart(QWidget):
    """Vertical bars with grid, optional goal line, hover tooltips and grow-in animation."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._labels: list[str] = []
        self._values: list[float] = []
        self._tooltips: list[str] = []
        self._grow = 1.0
        self._hover = -1
        self.goal: float | None = None
        self.highlight_last = True
        self.value_format: Callable[[float], str] = minutes_label
        self.empty_text = "No completed focus sessions yet"
        self.setFont(theme().font(8.5))
        self.setMouseTracking(True)
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(650)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_grow)

    def sizeHint(self) -> QSize:
        return QSize(520, 240)

    def _on_grow(self, value) -> None:
        self._grow = float(value)
        self.update()

    def set_data(self, labels: list[str], values: list[float], tooltips: list[str] | None = None,
                 animate: bool = True) -> None:
        changed = values != self._values or labels != self._labels
        self._labels, self._values = list(labels), list(values)
        self._tooltips = tooltips or [f"{l}: {self.value_format(v)}" for l, v in zip(labels, values)]
        if changed and animate and self.isVisible():
            self._anim.stop()
            self._anim.start()
        else:
            self.update()

    def replay(self) -> None:
        if self._values:
            self._anim.stop()
            self._anim.start()

    def _plot_rect(self) -> QRectF:
        top = self._axis_max()
        fm = self.fontMetrics()
        widest = max(fm.horizontalAdvance(self.value_format(top * i / 4)) for i in range(5))
        left = widest + 14
        return QRectF(left, 10, self.width() - left - 10, self.height() - 38)

    def _axis_max(self) -> float:
        if not self._values or max(self._values) <= 0:
            return 60.0
        return _nice_max(max(max(self._values), self.goal or 0) * 1.02)

    def _bar_rects(self) -> list[QRectF]:
        n = len(self._values)
        if n == 0:
            return []
        plot = self._plot_rect()
        top = self._axis_max()
        slot = plot.width() / n
        bar_w = max(3.0, min(38.0, slot * 0.62))
        rects = []
        for i, v in enumerate(self._values):
            h = plot.height() * (v / top) * self._grow
            x = plot.left() + slot * i + (slot - bar_w) / 2
            rects.append(QRectF(x, plot.bottom() - h, bar_w, h))
        return rects

    def mouseMoveEvent(self, event) -> None:
        n = len(self._values)
        if not n:
            return
        plot = self._plot_rect()
        slot = plot.width() / n
        x = event.position().x()
        idx = int((x - plot.left()) // slot) if plot.left() <= x <= plot.right() else -1
        if idx != self._hover:
            self._hover = idx
            self.update()
        if 0 <= idx < n:
            QToolTip.showText(event.globalPosition().toPoint(), self._tooltips[idx], self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def paintEvent(self, _event) -> None:
        t = theme()
        pal = t.palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        small = self.font()
        plot = self._plot_rect()
        p.setFont(small)
        fm = p.fontMetrics()
        top = self._axis_max()

        # grid
        for i in range(5):
            y = plot.bottom() - plot.height() * i / 4
            p.setPen(QPen(QColor(pal.border), 1, Qt.PenStyle.SolidLine if i == 0 else Qt.PenStyle.DashLine))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(pal.faint))
            p.drawText(QRectF(0, y - 8, plot.left() - 8, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self.value_format(top * i / 4))

        n = len(self._values)
        if n and max(self._values) > 0:
            rects = self._bar_rects()
            accent = t.accent
            for i, r in enumerate(rects):
                is_last = self.highlight_last and i == n - 1
                if i == self._hover:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(with_alpha(pal.text, 0.04))
                    slot = plot.width() / n
                    p.drawRoundedRect(QRectF(plot.left() + slot * i + 2, plot.top(), slot - 4, plot.height()), 6, 6)
                if r.height() <= 0.5:
                    continue
                color = accent if (is_last or i == self._hover) else mix(accent, pal.surface, 0.45)
                radius = min(6.0, r.width() / 2, r.height() / 2)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawRoundedRect(r, radius, radius)
                # square off the bottom corners
                p.drawRect(QRectF(r.left(), r.bottom() - radius, r.width(), radius))
        elif not n or max(self._values, default=0) <= 0:
            p.setPen(QColor(pal.faint))
            p.setFont(t.font(10))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self.empty_text)
            p.setFont(small)

        # goal line
        if self.goal and self.goal > 0 and top > 0:
            y = plot.bottom() - plot.height() * min(1.0, self.goal / top)
            pen = QPen(QColor(pal.success), 1.4, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(pal.success))
            p.drawText(QRectF(plot.right() - 120, y - 18, 118, 16), Qt.AlignmentFlag.AlignRight, "Goal " + self.value_format(self.goal))

        # x labels (skip some when crowded)
        if n:
            slot = plot.width() / n
            widest = max(fm.horizontalAdvance(l) for l in self._labels) + 8
            step = max(1, math.ceil(widest / slot))
            p.setPen(QColor(pal.muted))
            for i, label in enumerate(self._labels):
                if (n - 1 - i) % step:
                    continue
                r = QRectF(plot.left() + slot * i - 20, plot.bottom() + 6, slot + 40, 18)
                p.drawText(r, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
        p.end()


class Heatmap(QWidget):
    """GitHub-style calendar of daily focus minutes (columns = weeks, rows = weekdays)."""

    DAY_LABELS = ["Mon", "", "Wed", "", "Fri", "", "Sun"]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._days: list[tuple[date, float]] = []
        self._hover: int = -1
        self.goal: float = 0
        self.setMouseTracking(True)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:
        return QSize(420, 170)

    def set_data(self, days: list[tuple[date, float]], goal_minutes: float = 0) -> None:
        self._days = days
        self.goal = goal_minutes
        self.update()

    def _geometry(self) -> tuple[float, float, float]:
        weeks = max(1, math.ceil(len(self._days) / 7))
        left, top = 34.0, 20.0
        cell = min((self.width() - left - 4) / weeks, (self.height() - top - 26) / 7)
        return left, top, max(4.0, cell)

    def _cell_rect(self, index: int) -> QRectF:
        left, top, cell = self._geometry()
        week, weekday = divmod(index, 7)
        gap = max(1.5, cell * 0.16)
        return QRectF(left + week * cell, top + weekday * cell, cell - gap, cell - gap)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hover = -1
        for i in range(len(self._days)):
            if self._cell_rect(i).contains(pos):
                hover = i
                break
        if hover != self._hover:
            self._hover = hover
            self.update()
        if hover >= 0:
            d, minutes = self._days[hover]
            QToolTip.showText(event.globalPosition().toPoint(), f"{d:%a %d %b %Y}: {minutes_label(minutes)}", self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def paintEvent(self, _event) -> None:
        t = theme()
        pal = t.palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(t.font(8))
        left, top, cell = self._geometry()
        p.setPen(QColor(pal.faint))
        for i, lbl in enumerate(self.DAY_LABELS):
            if lbl:
                p.drawText(QRectF(0, top + i * cell, left - 6, cell), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, lbl)
        scale = max([m for _, m in self._days] + [self.goal or 0, 30])
        last_month = None
        for i, (d, minutes) in enumerate(self._days):
            r = self._cell_rect(i)
            if d.weekday() == 0 and d.month != last_month:
                last_month = d.month
                p.setPen(QColor(pal.faint))
                p.drawText(QRectF(r.left(), 0, 40, top - 4), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, f"{d:%b}")
            if minutes <= 0:
                color = QColor(pal.surface3)
            else:
                level = 0.25 + 0.75 * min(1.0, minutes / scale)
                color = mix(pal.surface3, t.accent, level)
            p.setPen(QPen(QColor(pal.text), 1.2) if i == self._hover else Qt.PenStyle.NoPen)
            p.setBrush(color)
            radius = max(1.5, r.width() * 0.22)
            p.drawRoundedRect(r, radius, radius)
        # legend
        lx = self.width() - 5 * (cell * 0.8) - 74
        ly = top + 7 * cell + 6
        p.setPen(QColor(pal.faint))
        p.drawText(QRectF(lx - 36, ly, 32, cell * 0.8), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "Less")
        for k in range(5):
            c = QColor(pal.surface3) if k == 0 else mix(pal.surface3, t.accent, 0.25 + 0.75 * k / 4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(lx + k * cell * 0.8, ly, cell * 0.65, cell * 0.65), 2, 2)
        p.setPen(QColor(pal.faint))
        p.drawText(QRectF(lx + 5 * cell * 0.8 + 2, ly, 40, cell * 0.8), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "More")
        p.end()


class GoalBar(QWidget):
    """Slim animated progress bar used for the daily goal."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self.color: QColor | None = None
        self.setFixedHeight(10)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(600)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set)

    def _set(self, value) -> None:
        self._value = float(value)
        self.update()

    def set_value(self, value: float) -> None:
        value = max(0.0, min(1.0, value))
        if self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._value)
            self._anim.setEndValue(value)
            self._anim.start()
        else:
            self._value = value
            self.update()

    def paintEvent(self, _event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.palette.surface3))
        p.drawRoundedRect(r, rad, rad)
        if self._value > 0:
            fill = QRectF(r.left(), r.top(), max(r.height(), r.width() * self._value), r.height())
            p.setBrush(QColor(t.palette.success) if self._value >= 1 else (self.color or t.accent))
            p.drawRoundedRect(fill, rad, rad)
        p.end()

