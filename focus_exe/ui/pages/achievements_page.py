"""Achievement badges."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from focus_exe.core.achievements import Achievement
from focus_exe.core.controller import AppController
from focus_exe.data.database import DatabaseError
from focus_exe.ui import icons
from focus_exe.ui.theme import theme, with_alpha
from focus_exe.ui.widgets.charts import GoalBar
from focus_exe.ui.widgets.layout import Card, ResponsiveGrid, label, page_header


class BadgeIcon(QWidget):
    def __init__(self, icon_name: str, parent=None) -> None:
        super().__init__(parent)
        self.icon_name = icon_name
        self.unlocked = False
        self.setFixedSize(QSize(56, 56))

    def paintEvent(self, _event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        if self.unlocked:
            p.setPen(QPen(with_alpha(t.accent, 0.6), 2))
            p.setBrush(with_alpha(t.accent, 0.18))
            color = t.accent
        else:
            p.setPen(QPen(QColor(t.palette.border), 2))
            p.setBrush(QColor(t.palette.surface2))
            color = QColor(t.palette.faint)
        p.drawEllipse(r)
        px = icons.pixmap(self.icon_name, color.name(), 26)
        p.drawPixmap(int(r.center().x() - 13), int(r.center().y() - 13), px)
        p.end()


class BadgeCard(Card):
    def __init__(self, achievement: Achievement, parent=None) -> None:
        super().__init__(parent, padding=16, spacing=6)
        self.achievement = achievement
        row = QHBoxLayout()
        row.setSpacing(14)
        self.badge = BadgeIcon(achievement.icon)
        row.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(3)
        self.title = label(achievement.title, "section")
        self.desc = label(achievement.description, "muted", wrap=True)
        self.state = label("", "faint")
        self.progress = GoalBar()
        self.progress.setFixedHeight(6)
        text.addWidget(self.title)
        text.addWidget(self.desc)
        text.addSpacing(4)
        text.addWidget(self.progress)
        text.addWidget(self.state)
        row.addLayout(text, 1)
        self.layout_.addLayout(row)
        self.setMinimumWidth(260)

    def set_status(self, unlocked_at: datetime | None, progress: tuple[float, float] | None) -> None:
        self.badge.unlocked = unlocked_at is not None
        self.badge.update()
        if unlocked_at:
            self.state.setText(f"Unlocked {unlocked_at:%d %b %Y}")
            self.state.setProperty("role", "muted")
            self.progress.setVisible(False)
        else:
            self.state.setProperty("role", "faint")
            if progress:
                cur, target = progress
                self.progress.setVisible(True)
                self.progress.set_value(cur / target if target else 0)
                fmt = (lambda v: f"{v:.1f}") if isinstance(cur, float) and not float(cur).is_integer() else (lambda v: f"{int(v)}")
                self.state.setText(f"{fmt(cur)} / {fmt(target)}")
            else:
                self.progress.setVisible(False)
                self.state.setText("Locked")
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        self.title.setEnabled(unlocked_at is not None)


class AchievementsPage(QWidget):
    def __init__(self, controller: AppController, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self._dirty = True
        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(32, 24, 32, 28)
        col.setSpacing(18)
        head = QHBoxLayout()
        head.addWidget(page_header("Achievements", "Badges unlock automatically as you build your focus habit."), 1)
        self.count = label("", "muted")
        head.addWidget(self.count, 0, Qt.AlignmentFlag.AlignBottom)
        col.addLayout(head)
        self.grid = ResponsiveGrid(min_column_width=280, max_columns=3)
        self.cards: dict[str, BadgeCard] = {}
        for a, _, _ in self._status():
            card = BadgeCard(a)
            self.cards[a.id] = card
            self.grid.add(card)
        col.addWidget(self.grid)
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        controller.data_changed.connect(self.mark_dirty)
        controller.achievements_unlocked.connect(lambda _: self.mark_dirty())
        theme().changed.connect(self.update)

    def _status(self):
        try:
            return self.c.achievements.status()
        except DatabaseError:
            from focus_exe.core.achievements import ACHIEVEMENTS

            return [(a, None, None) for a in ACHIEVEMENTS]

    def mark_dirty(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def refresh(self) -> None:
        self._dirty = False
        status = self._status()
        unlocked = 0
        for a, when, progress in status:
            self.cards[a.id].set_status(when, progress)
            unlocked += when is not None
        self.count.setText(f"{unlocked} of {len(status)} unlocked")
