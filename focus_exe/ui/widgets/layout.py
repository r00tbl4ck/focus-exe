"""Layout helpers: cards, responsive grid, fading page stack, toasts."""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from focus_exe.ui import icons
from focus_exe.ui.theme import rgba, theme


def label(text: str = "", role: str | None = None, parent=None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text, parent)
    if role:
        lbl.setProperty("role", role)
    lbl.setWordWrap(wrap)
    return lbl


def separator() -> QFrame:
    line = QFrame()
    line.setObjectName("Separator")
    line.setFrameShape(QFrame.Shape.NoFrame)
    return line


class Card(QFrame):
    def __init__(self, parent=None, padding: int = 20, spacing: int = 12) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(padding, padding, padding, padding)
        self.layout_.setSpacing(spacing)


class StatCard(Card):
    """Icon, caption, large value and a subtitle."""

    def __init__(self, title: str, icon_name: str, parent=None) -> None:
        super().__init__(parent, padding=18, spacing=6)
        self.icon_name = icon_name
        top = QHBoxLayout()
        top.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setFixedSize(30, 30)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = label(title.upper(), "caption")
        top.addWidget(self.icon_label)
        top.addWidget(self.title, 1)
        self.value = QLabel("-")
        self.subtitle = label("", "muted")
        self.layout_.addLayout(top)
        self.layout_.addSpacing(4)
        self.layout_.addWidget(self.value)
        self.layout_.addWidget(self.subtitle)
        self.setMinimumWidth(170)
        self.restyle()

    def restyle(self) -> None:
        t = theme()
        self.icon_label.setPixmap(icons.pixmap(self.icon_name, t.accent.name(), 17))
        self.icon_label.setStyleSheet(f"background: {rgba(t.accent, 0.15)}; border-radius: 9px;")
        font = t.font(19, tabular=True)
        font.setBold(True)
        self.value.setFont(font)

    def set(self, value: str, subtitle: str = "") -> None:
        self.value.setText(value)
        self.subtitle.setText(subtitle)


class ResponsiveGrid(QWidget):
    """Arranges child widgets in as many columns as fit ``min_column_width``."""

    def __init__(self, min_column_width: int = 210, max_columns: int = 4, parent=None) -> None:
        super().__init__(parent)
        self._items: list[QWidget] = []
        self._min = min_column_width
        self._max = max_columns
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(14)

    def add(self, widget: QWidget) -> None:
        self._items.append(widget)
        self._relayout(force=True)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self, force: bool = False) -> None:
        width = max(1, self.width())
        columns = max(1, min(self._max, (width + 14) // (self._min + 14)))
        if columns == self._columns and not force:
            return
        self._columns = columns
        for w in self._items:
            self._grid.removeWidget(w)
        for i, w in enumerate(self._items):
            self._grid.addWidget(w, i // columns, i % columns)
        for c in range(self._max):
            self._grid.setColumnStretch(c, 1 if c < columns else 0)


class FadeStack(QStackedWidget):
    """QStackedWidget with a fade + slide transition between pages."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._group: QParallelAnimationGroup | None = None

    def slide_to(self, index: int) -> None:
        if index == self.currentIndex() or not (0 <= index < self.count()):
            return
        if self._group is not None:
            self._group.stop()
            self._finish()
        new = self.widget(index)
        forward = index > self.currentIndex()
        self.setCurrentIndex(index)
        effect = QGraphicsOpacityEffect(new)
        new.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(220)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        offset = 18 if forward else -18
        move = QPropertyAnimation(new, b"pos", self)
        move.setDuration(260)
        move.setStartValue(QPoint(0, offset))
        move.setEndValue(QPoint(0, 0))
        move.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._group = QParallelAnimationGroup(self)
        self._group.addAnimation(fade)
        self._group.addAnimation(move)
        self._group.finished.connect(self._finish)
        self._animating = new
        self._group.start()

    def _finish(self) -> None:
        widget = getattr(self, "_animating", None)
        if widget is not None:
            widget.setGraphicsEffect(None)  # effects are costly; drop after the transition
            widget.move(0, 0)
            self._animating = None
        self._group = None


class Toast(QFrame):
    """Transient message that slides in at the bottom of its parent window."""

    COLORS = {"info": "accent", "success": "success", "warning": "warning", "error": "danger"}
    ICONS = {"info": "info", "success": "check", "warning": "bell", "error": "info"}

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 16, 10)
        layout.setSpacing(10)
        self._icon = QLabel()
        self._icon.setFixedSize(20, 20)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        layout.addWidget(self._icon)
        layout.addWidget(self._text, 1)
        self._queue: list[tuple[str, str]] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._hide)
        self._anim = QPropertyAnimation(self, b"geometry", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._on_anim_finished)
        self._hiding = False
        self.hide()

    def show_message(self, text: str, kind: str = "info") -> None:
        if self.isVisible() and self._timer.isActive():
            self._queue.append((text, kind))
            return
        self._show(text, kind)

    def _show(self, text: str, kind: str) -> None:
        t = theme()
        role = self.COLORS.get(kind, "accent")
        color = t.accent if role == "accent" else QColor(getattr(t.palette, role))
        self.setStyleSheet(
            f"#Toast {{ background: {t.palette.surface3}; border: 1px solid {rgba(color, 0.55)};"
            f" border-radius: 12px; }} #Toast QLabel {{ background: transparent; }}"
        )
        self._icon.setPixmap(icons.pixmap(self.ICONS.get(kind, "info"), color.name(), 18))
        self._text.setText(text)
        parent = self.parentWidget()
        width = min(460, parent.width() - 40)
        self.setFixedWidth(width)
        self.adjustSize()
        height = self.sizeHint().height()
        x = (parent.width() - width) // 2
        end = QRect(x, parent.height() - height - 24, width, height)
        start = QRect(x, parent.height() + 4, width, height)
        self.setGeometry(start)
        self.show()
        self.raise_()
        self._anim.stop()
        self._hiding = False
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()
        self._timer.start(3800 + min(4000, len(text) * 30))

    def _hide(self) -> None:
        parent = self.parentWidget()
        start = self.geometry()
        end = QRect(start.x(), parent.height() + 4, start.width(), start.height())
        self._anim.stop()
        self._hiding = True
        self._anim.setStartValue(start)
        self._anim.setEndValue(end)
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if not self._hiding:
            return
        self._hiding = False
        self.hide()
        if self._queue:
            self._show(*self._queue.pop(0))

    def mousePressEvent(self, _event) -> None:
        self._timer.stop()
        self._hide()


def page_header(title: str, subtitle: str = "") -> QWidget:
    w = QWidget()
    layout = QVBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("PageTitle")
    layout.addWidget(t)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("PageSubtitle")
        layout.addWidget(s)
    return w
