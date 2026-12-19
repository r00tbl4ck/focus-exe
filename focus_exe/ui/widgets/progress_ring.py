"""Circular countdown with smooth animation, glow and cycle indicators."""

from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from focus_exe.ui.theme import mix, theme, with_alpha


class ProgressRing(QWidget):
    def __init__(self, parent=None, *, compact: bool = False) -> None:
        super().__init__(parent)
        self._compact = compact
        self._progress = 0.0  # displayed value (0..1, fraction elapsed)
        self._target = 0.0
        self._color = QColor(theme().accent)
        self._pulse = 1.0
        self.time_text = "25:00"
        self.label = "FOCUS"
        self.sublabel = ""
        self.dots_total = 4
        self.dots_done = 0
        self.show_dots = not compact
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(QSize(56, 56) if compact else QSize(220, 220))

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(450)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_displayed)

        self._color_anim = QVariantAnimation(self)
        self._color_anim.setDuration(600)
        self._color_anim.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._color_anim.valueChanged.connect(self._set_color_value)

        self._pulse_anim = QPropertyAnimation(self, b"pulse", self)
        self._pulse_anim.setDuration(1400)
        self._pulse_anim.setStartValue(1.0)
        self._pulse_anim.setKeyValueAt(0.5, 0.45)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setLoopCount(-1)

    def sizeHint(self) -> QSize:
        return QSize(64, 64) if self._compact else QSize(340, 340)

    # ----------------------------------------------------------------- props
    def _get_pulse(self) -> float:
        return self._pulse

    def _set_pulse(self, value: float) -> None:
        self._pulse = value
        self.update()

    pulse = Property(float, _get_pulse, _set_pulse)

    def _set_displayed(self, value) -> None:
        self._progress = float(value)
        self.update()

    def _set_color_value(self, value) -> None:
        self._color = QColor(value)
        self.update()

    # ----------------------------------------------------------------- public
    def set_progress(self, value: float, animate: bool = True) -> None:
        value = max(0.0, min(1.0, value))
        if abs(value - self._target) < 1e-6:
            return
        big_jump = abs(value - self._progress) > 0.02
        self._target = value
        if animate and big_jump and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._progress)
            self._anim.setEndValue(value)
            self._anim.start()
        elif self._anim.state() != QVariantAnimation.State.Running:
            self._progress = value
            self.update()
        else:
            self._anim.setEndValue(value)

    def set_color(self, color: QColor, animate: bool = True) -> None:
        if QColor(color) == self._color:
            return
        if animate and self.isVisible():
            self._color_anim.stop()
            self._color_anim.setStartValue(QColor(self._color))
            self._color_anim.setEndValue(QColor(color))
            self._color_anim.start()
        else:
            self._color = QColor(color)
            self.update()

    def set_paused(self, paused: bool) -> None:
        if paused and self._pulse_anim.state() != QPropertyAnimation.State.Running:
            self._pulse_anim.start()
        elif not paused:
            self._pulse_anim.stop()
            self._pulse = 1.0
            self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, _event) -> None:
        t = theme()
        pal = t.palette
        side = min(self.width(), self.height())
        thickness = max(4.0, side * (0.075 if self._compact else 0.045))
        margin = thickness * (0.9 if self._compact else 2.2)
        rect = QRectF(
            (self.width() - side) / 2 + margin,
            (self.height() - side) / 2 + margin,
            side - 2 * margin,
            side - 2 * margin,
        )
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # inner disc
        if not self._compact:
            inner = rect.adjusted(thickness * 1.6, thickness * 1.6, -thickness * 1.6, -thickness * 1.6)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(with_alpha(mix(pal.surface, self._color, 0.06), 1.0))
            p.drawEllipse(inner)

        # track
        track = QPen(QColor(pal.surface3), thickness)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)

        remaining = 1.0 - self._progress
        span = -remaining * 360 * 16
        if remaining > 0.0005:
            alpha = self._pulse
            if not self._compact:
                for width_mul, a in ((3.2, 0.06), (2.0, 0.10)):
                    glow = QPen(with_alpha(self._color, a * alpha), thickness * width_mul)
                    glow.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(glow)
                    p.drawArc(rect, 90 * 16, int(span))
            pen = QPen(with_alpha(self._color, 0.35 + 0.65 * alpha), thickness)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, int(span))

        if self._compact:
            p.end()
            return

        # text
        p.setPen(QColor(pal.text))
        time_font = t.font(max(10.0, side * 0.115), QFont.Weight.Bold, tabular=True)
        time_font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 98)
        p.setFont(time_font)
        time_rect = QRectF(rect.left(), rect.center().y() - side * 0.12, rect.width(), side * 0.2)
        p.drawText(time_rect, Qt.AlignmentFlag.AlignCenter, self.time_text)

        label_font = t.font(max(7.0, side * 0.03), QFont.Weight.DemiBold)
        label_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, side * 0.006)
        p.setFont(label_font)
        p.setPen(self._color)
        label_rect = QRectF(rect.left(), time_rect.top() - side * 0.07, rect.width(), side * 0.06)
        p.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, self.label.upper())

        if self.sublabel:
            p.setFont(t.font(max(7.0, side * 0.03)))
            p.setPen(QColor(pal.muted))
            sub_rect = QRectF(rect.left() + side * 0.12, time_rect.bottom() + side * 0.005, rect.width() - side * 0.24, side * 0.06)
            text = p.fontMetrics().elidedText(self.sublabel, Qt.TextElideMode.ElideRight, int(sub_rect.width()))
            p.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, text)

        if self.show_dots and self.dots_total > 0:
            r = max(2.5, side * 0.011)
            gap = r * 3.4
            total_w = (self.dots_total - 1) * gap
            cx0 = rect.center().x() - total_w / 2
            cy = time_rect.bottom() + side * 0.1
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(self.dots_total):
                p.setBrush(self._color if i < self.dots_done else QColor(pal.surface3))
                p.drawEllipse(QRectF(cx0 + i * gap - r, cy - r, 2 * r, 2 * r))
        p.end()
