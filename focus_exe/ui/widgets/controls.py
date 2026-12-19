"""Small reusable controls: toggle switch, segmented control, nav button, swatches."""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QPushButton, QSizePolicy, QWidget

from focus_exe.ui import icons
from focus_exe.ui.theme import mix, theme, with_alpha


def make_button(text: str = "", icon_name: str | None = None, variant: str = "", tooltip: str = "",
                icon_px: int = 18, parent=None) -> QPushButton:
    """QPushButton styled through the ``variant`` property, with a themed icon."""
    btn = QPushButton(text, parent)
    if variant:
        btn.setProperty("variant", variant)
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon_name:
        btn.setProperty("icon_name", icon_name)
        btn.setProperty("icon_px", icon_px)
        btn.setIconSize(QSize(icon_px, icon_px))
        refresh_button_icon(btn)
    return btn


def refresh_button_icon(btn: QPushButton, color: QColor | None = None) -> None:
    name = btn.property("icon_name")
    if not name:
        return
    t = theme()
    if color is None:
        color = t.on_accent() if btn.property("variant") == "primary" else QColor(t.palette.text)
    btn.setIcon(icons.icon(name, color, int(btn.property("icon_px") or 18), disabled_color=t.palette.faint))


class ToggleSwitch(QAbstractButton):
    """An animated on/off switch."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._offset = 0.0
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(42, 24)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = value
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def setChecked(self, checked: bool) -> None:  # noqa: N802 - Qt API
        super().setChecked(checked)
        self._anim.stop()
        self._offset = 1.0 if checked else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def paintEvent(self, _event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        off_color = QColor(t.palette.surface3)
        track = mix(off_color, t.accent, self._offset)
        if not self.isEnabled():
            track = with_alpha(track, 0.4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        d = rect.height() - 6
        x = rect.left() + 3 + (rect.width() - d - 6) * self._offset
        p.setBrush(QColor("#ffffff") if self.isEnabled() else QColor(t.palette.faint))
        p.drawEllipse(QRectF(x, rect.top() + 3, d, d))
        p.end()


class SegmentedControl(QWidget):
    """A row of mutually exclusive options with a sliding highlight."""

    changed = Signal(int)

    def __init__(self, options: list[str], parent=None) -> None:
        super().__init__(parent)
        self._options = options
        self._index = 0
        self._hover = -1
        self._pos = 0.0
        self.color: QColor | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._anim = QPropertyAnimation(self, b"slide", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_slide(self) -> float:
        return self._pos

    def _set_slide(self, value: float) -> None:
        self._pos = value
        self.update()

    slide = Property(float, _get_slide, _set_slide)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        width = max(fm.horizontalAdvance(o) for o in self._options) + 32
        return QSize(width * len(self._options) + 8, 36)

    def minimumSizeHint(self) -> QSize:
        fm = self.fontMetrics()
        width = max(fm.horizontalAdvance(o) for o in self._options) + 16
        return QSize(width * len(self._options) + 8, 36)

    def current_index(self) -> int:
        return self._index

    def set_current_index(self, index: int, animate: bool = True, emit: bool = False) -> None:
        index = max(0, min(len(self._options) - 1, index))
        if index == self._index and abs(self._pos - index) < 1e-3:
            return
        self._index = index
        if animate and self.isVisible():
            self._anim.stop()
            self._anim.setStartValue(self._pos)
            self._anim.setEndValue(float(index))
            self._anim.start()
        else:
            self._pos = float(index)
            self.update()
        if emit:
            self.changed.emit(index)

    def _segment_width(self) -> float:
        return (self.width() - 8) / len(self._options)

    def _index_at(self, x: float) -> int:
        return int(max(0, min(len(self._options) - 1, (x - 4) // self._segment_width())))

    def mouseMoveEvent(self, event) -> None:
        hover = self._index_at(event.position().x())
        if hover != self._hover:
            self._hover = hover
            self.update()

    def leaveEvent(self, _event) -> None:
        self._hover = -1
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if not self.isEnabled() or event.button() != Qt.MouseButton.LeftButton:
            return
        index = self._index_at(event.position().x())
        if index != self._index:
            self.set_current_index(index, emit=True)

    def paintEvent(self, _event) -> None:
        t = theme()
        pal = t.palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(pal.border), 1))
        p.setBrush(QColor(pal.surface))
        p.drawRoundedRect(outer, 11, 11)
        w = self._segment_width()
        color = self.color or t.accent
        hl = QRectF(4 + self._pos * w, 4, w, self.height() - 8)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(with_alpha(color, 0.18 if self.isEnabled() else 0.08))
        p.drawRoundedRect(hl, 8, 8)
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        for i, option in enumerate(self._options):
            r = QRectF(4 + i * w, 4, w, self.height() - 8)
            if i == self._hover and i != self._index and self.isEnabled():
                p.setBrush(with_alpha(pal.text, 0.04))
                p.drawRoundedRect(r, 8, 8)
            if not self.isEnabled():
                p.setPen(QColor(pal.faint))
            elif i == self._index:
                p.setPen(color)
            else:
                p.setPen(QColor(pal.muted))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, option)
        p.end()


class NavButton(QAbstractButton):
    """Sidebar navigation entry with an animated hover/selection background."""

    def __init__(self, text: str, icon_name: str, parent=None) -> None:
        super().__init__(parent)
        self.setText(text)
        self.icon_name = icon_name
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.compact = False
        self._hover = 0.0
        self._anim = QPropertyAnimation(self, b"hover", self)
        self._anim.setDuration(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _get_hover(self) -> float:
        return self._hover

    def _set_hover(self, value: float) -> None:
        self._hover = value
        self.update()

    hover = Property(float, _get_hover, _set_hover)

    def sizeHint(self) -> QSize:
        return QSize(44 if self.compact else 180, 42)

    def enterEvent(self, _event) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0)
        self._anim.start()

    def leaveEvent(self, _event) -> None:
        self._anim.stop()
        self._anim.setEndValue(0.0)
        self._anim.start()

    def paintEvent(self, _event) -> None:
        t = theme()
        pal = t.palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0, 1, 0, -1)
        if self.isChecked():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(with_alpha(t.accent, 0.16))
            p.drawRoundedRect(rect, 10, 10)
            bar = QPainterPath()
            bar.addRoundedRect(QRectF(rect.left(), rect.center().y() - 9, 3, 18), 1.5, 1.5)
            p.fillPath(bar, t.accent)
        elif self._hover > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(with_alpha(pal.text, 0.05 * self._hover))
            p.drawRoundedRect(rect, 10, 10)
        color = t.accent if self.isChecked() else mix(pal.muted, pal.text, self._hover)
        icon_size = 20
        x = (rect.width() - icon_size) / 2 if self.compact else 14
        px = icons.pixmap(self.icon_name, color.name(), icon_size)
        p.drawPixmap(int(x), int(rect.center().y() - icon_size / 2), px)
        if not self.compact:
            font = QFont(self.font())
            font.setWeight(QFont.Weight.DemiBold if self.isChecked() else QFont.Weight.Medium)
            font.setPointSizeF(10.5)
            p.setFont(font)
            p.setPen(QColor(pal.text) if self.isChecked() else color)
            p.drawText(rect.adjusted(46, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        p.end()


class ColorSwatch(QAbstractButton):
    def __init__(self, color: str, name: str, parent=None) -> None:
        super().__init__(parent)
        self.color = QColor(color)
        self.setToolTip(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(30, 30)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.isChecked():
            p.setPen(QPen(self.color, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
            r = r.adjusted(2, 2, -2, -2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawEllipse(r)
        p.end()


class SwatchRow(QWidget):
    picked = Signal(str)

    def __init__(self, presets: dict[str, str], parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.swatches: list[ColorSwatch] = []
        for name, color in presets.items():
            sw = ColorSwatch(color, name, self)
            sw.clicked.connect(lambda _=False, c=color: self.picked.emit(c))
            layout.addWidget(sw)
            self.swatches.append(sw)
        layout.addStretch(1)

    def set_current(self, color: str) -> None:
        for sw in self.swatches:
            sw.setChecked(sw.color.name().lower() == color.lower())
