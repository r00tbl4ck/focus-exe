"""Main application window: sidebar navigation, pages, toasts, shortcuts."""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from focus_exe import APP_NAME
from focus_exe.core.controller import AppController
from focus_exe.core.models import TimerState
from focus_exe.core.statistics import format_clock
from focus_exe.data.database import DatabaseError
from focus_exe.ui import icons
from focus_exe.ui.mini_timer import MiniTimer
from focus_exe.ui.pages.achievements_page import AchievementsPage
from focus_exe.ui.pages.history_page import HistoryPage
from focus_exe.ui.pages.settings_page import SettingsPage
from focus_exe.ui.pages.stats_page import StatsPage
from focus_exe.ui.pages.timer_page import TimerPage
from focus_exe.ui.shortcuts import SHORTCUTS
from focus_exe.ui.theme import theme
from focus_exe.ui.tray import TrayIcon
from focus_exe.ui.widgets.controls import NavButton, make_button, refresh_button_icon
from focus_exe.ui.widgets.layout import FadeStack, Toast, label

log = logging.getLogger(__name__)

COMPACT_WIDTH = 940


class MainWindow(QMainWindow):
    def __init__(self, controller: AppController, tray: TrayIcon | None) -> None:
        super().__init__()
        self.c = controller
        self.engine = controller.engine
        self.tray = tray
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(560, 600)
        self.resize(1180, 780)

        root = QWidget()
        root.setObjectName("Root")
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # ------------------------------------------------------- sidebar
        self.sidebar = QWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(14, 20, 14, 16)
        side.setSpacing(4)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        self.logo = label()
        self.logo.setFixedSize(30, 30)
        self.brand_label = label(f"Focus<span style='color:{theme().accent.name()}'>.exe</span>")
        self.brand_label.setObjectName("BrandLabel")
        self.brand_label.setTextFormat(Qt.TextFormat.RichText)
        brand.addWidget(self.logo)
        brand.addWidget(self.brand_label, 1)
        side.addLayout(brand)
        side.addSpacing(22)

        self.pages = FadeStack()
        self.timer_page = TimerPage(controller)
        self.stats_page = StatsPage(controller)
        self.history_page = HistoryPage(controller)
        self.achievements_page = AchievementsPage(controller)
        self.settings_page = SettingsPage(controller, tray_available=tray is not None)
        entries = [
            ("Timer", "timer", self.timer_page),
            ("Statistics", "chart", self.stats_page),
            ("History", "history", self.history_page),
            ("Achievements", "trophy", self.achievements_page),
            ("Settings", "settings", self.settings_page),
        ]
        self.nav_group = QButtonGroup(self)
        self.nav_buttons: list[NavButton] = []
        for i, (name, icon_name, page) in enumerate(entries):
            btn = NavButton(name, icon_name)
            btn.setToolTip(f"{name} (Ctrl+{i + 1})")
            btn.clicked.connect(lambda _=False, idx=i: self.show_page(idx))
            self.nav_group.addButton(btn, i)
            self.nav_buttons.append(btn)
            side.addWidget(btn)
            self.pages.addWidget(page)
        self.nav_buttons[0].setChecked(True)
        side.addStretch(1)

        # live status shown while another page is open
        self.status_box = QPushButton()
        self.status_box.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_box.setToolTip("Back to the timer")
        self.status_box.clicked.connect(lambda: self.show_page(0))
        side.addWidget(self.status_box)
        side.addSpacing(8)

        tools = QHBoxLayout()
        tools.setSpacing(4)
        self.mini_btn = make_button(icon_name="mini", variant="icon", tooltip="Mini timer (Ctrl+M)")
        self.pin_btn = make_button(icon_name="pin", variant="icon", tooltip="Always on top (Ctrl+T)")
        self.pin_btn.setCheckable(True)
        self.tray_btn = make_button(icon_name="tray", variant="icon", tooltip="Hide to tray (Ctrl+W)")
        self.mini_btn.clicked.connect(self.toggle_mini)
        self.pin_btn.toggled.connect(lambda on: self.c.update_settings(always_on_top=on))
        self.tray_btn.clicked.connect(self.hide_to_tray)
        self.tray_btn.setVisible(tray is not None)
        if QGuiApplication.platformName() == "wayland":
            self.pin_btn.setEnabled(False)
            self.pin_btn.setToolTip("Always on top needs the Automatic display backend (see Settings)")
        tools.addWidget(self.mini_btn)
        tools.addWidget(self.pin_btn)
        tools.addWidget(self.tray_btn)
        tools.addStretch(1)
        side.addLayout(tools)

        h.addWidget(self.sidebar)
        h.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        self.toast = Toast(root)
        self.mini = MiniTimer(controller)
        self.mini.restore_requested.connect(self.restore_from_mini)

        # --------------------------------------------------------- wiring
        controller.toast.connect(self.toast.show_message)
        controller.achievements_unlocked.connect(self._on_achievements)
        controller.settings_changed.connect(self._on_settings)
        self.engine.tick.connect(self._update_status_box)
        self.engine.state_changed.connect(lambda _: self._update_status_box())
        self.engine.phase_changed.connect(lambda _: self._update_status_box())
        theme().changed.connect(self.restyle)
        if tray is not None:
            tray.show_requested.connect(self.bring_to_front)
            tray.toggle_window_requested.connect(self.toggle_visibility)
            tray.mini_requested.connect(self.toggle_mini)
            tray.pin_toggled.connect(lambda on: self.c.update_settings(always_on_top=on))
            tray.quit_requested.connect(self.quit)

        self._install_shortcuts()
        self._apply_on_top(controller.settings.always_on_top, initial=True)
        self.restyle()
        self._update_status_box()
        self._restore_geometry()

    # ------------------------------------------------------------ shortcuts
    def _install_shortcuts(self) -> None:
        actions = {
            "toggle": self.c.toggle,
            "reset": self.c.reset,
            "skip": self.c.skip,
            "mini": self.toggle_mini,
            "pin": lambda: self.c.update_settings(always_on_top=not self.c.settings.always_on_top),
            "task": lambda: (self.show_page(0), self.timer_page.focus_task()),
            "hide": self.hide_to_tray,
            "quit": self.quit,
            "help": self.show_shortcuts,
        }
        for i in range(5):
            actions[f"page{i}"] = lambda idx=i: self.show_page(idx)
        for key, _desc, action in SHORTCUTS:
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(actions[action])
        # The mini timer gets the transport shortcuts too.
        for key, action in (("Space", "toggle"), ("Ctrl+N", "skip"), ("Ctrl+R", "reset"), ("Ctrl+M", "mini")):
            sc = QShortcut(QKeySequence(key), self.mini)
            sc.activated.connect(actions[action])

    def show_shortcuts(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Keyboard shortcuts")
        grid = QGridLayout(dlg)
        grid.setContentsMargins(24, 20, 24, 20)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        for i, (key, desc, _) in enumerate(SHORTCUTS):
            k = label(key)
            k.setStyleSheet("font-weight: 600;")
            grid.addWidget(k, i, 0)
            grid.addWidget(label(desc, "muted"), i, 1)
        close = make_button("Close", variant="primary")
        close.clicked.connect(dlg.accept)
        grid.addWidget(close, len(SHORTCUTS), 1, Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    # ----------------------------------------------------------- navigation
    def show_page(self, index: int) -> None:
        if self.isHidden():
            self.bring_to_front()
        self.nav_buttons[index].setChecked(True)
        self.pages.slide_to(index)
        self._update_status_box()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        compact = self.width() < COMPACT_WIDTH
        self.brand_label.setVisible(not compact)
        for btn in self.nav_buttons:
            if btn.compact != compact:
                btn.compact = compact
                btn.updateGeometry()
                btn.update()
        self.sidebar.setFixedWidth(72 if compact else 224)
        self._update_status_box()

    # ---------------------------------------------------------- appearance
    def restyle(self) -> None:
        t = theme()
        self.logo.setPixmap(icons.app_icon(t.accent.name()).pixmap(30, 30))
        self.brand_label.setText(f"Focus<span style='color:{t.accent.name()}'>.exe</span>")
        for btn in (self.mini_btn, self.pin_btn, self.tray_btn):
            refresh_button_icon(btn, t.color("muted"))
        self.setWindowIcon(icons.app_icon(t.accent.name()))
        self.sidebar.update()
        for btn in self.nav_buttons:
            btn.update()
        self._update_status_box()

    def _update_status_box(self, *_args) -> None:
        on_timer = self.pages.currentIndex() == 0
        started = self.engine.core.has_started
        self.status_box.setVisible(not on_timer and started)
        if not self.status_box.isVisible():
            return
        t = theme()
        color = t.phase_color(self.engine.phase)
        compact = self.width() < COMPACT_WIDTH
        clock = format_clock(self.engine.remaining())
        paused = self.engine.state is TimerState.PAUSED
        if compact:
            self.status_box.setText(clock)
        else:
            self.status_box.setText(f"{self.engine.phase.label}{' (paused)' if paused else ''}\n{clock}")
        self.status_box.setStyleSheet(
            f"QPushButton {{ text-align: left; padding: 10px 12px; border-radius: 12px;"
            f" background: {t.palette.surface}; border: 1px solid {t.palette.border};"
            f" color: {color.name()}; font-weight: 700; }}"
            f" QPushButton:hover {{ background: {t.palette.surface2}; }}"
        )
        font = QFont(t.font(10.5, QFont.Weight.Bold, tabular=True))
        self.status_box.setFont(font)

    def _on_settings(self, settings) -> None:
        app = QApplication.instance()
        if theme().palette.name != settings.theme or theme().accent.name() != settings.accent_color:
            theme().apply(app, settings.theme, settings.accent_color)
        self._apply_on_top(settings.always_on_top)

    def _apply_on_top(self, on_top: bool, initial: bool = False) -> None:
        self.pin_btn.blockSignals(True)
        self.pin_btn.setChecked(on_top)
        self.pin_btn.blockSignals(False)
        if self.tray is not None:
            self.tray.set_pinned(on_top)
        current = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if current == on_top:
            return
        visible = self.isVisible()
        geometry = self.saveGeometry()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on_top)
        if visible and not initial:
            self.restoreGeometry(geometry)
            self.show()
        if not initial:
            self.toast.show_message("Always on top enabled." if on_top else "Always on top disabled.")

    def _on_achievements(self, unlocked) -> None:
        for a in unlocked:
            self.toast.show_message(f"Achievement unlocked: {a.title}", "success")

    # ------------------------------------------------------ window handling
    def bring_to_front(self) -> None:
        if self.mini.isVisible():
            self.mini.hide()
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        self._on_visibility_changed()

    def toggle_visibility(self) -> None:
        if self.mini.isVisible():
            self.restore_from_mini()
        elif self.isVisible() and not self.isMinimized():
            self.hide_to_tray()
        else:
            self.bring_to_front()

    def hide_to_tray(self) -> None:
        if self.tray is None:
            self.showMinimized()
            return
        self._save_geometry()
        self.hide()
        self._on_visibility_changed()
        if not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.c.notifier.notify(APP_NAME, "Still running in the system tray. Click the tray icon to reopen.")

    def toggle_mini(self) -> None:
        if self.mini.isVisible():
            self.restore_from_mini()
            return
        self._save_geometry()
        try:
            self.mini.restore_position(self.c.db.get_state("mini_position"))
        except DatabaseError:
            self.mini.restore_position(None)
        self.mini.show()
        self.mini.raise_()
        self.hide()
        self._on_visibility_changed()

    def restore_from_mini(self) -> None:
        if self.mini.isVisible():
            try:
                self.c.db.set_state("mini_position", self.mini.saved_position())
            except DatabaseError:
                pass
            self.mini.hide()
        self.bring_to_front()

    def _on_visibility_changed(self) -> None:
        hidden = not (self.isVisible() and not self.isMinimized()) and not self.mini.isVisible()
        self.engine.set_hidden(hidden)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            QTimer.singleShot(0, self._on_visibility_changed)

    def closeEvent(self, event) -> None:
        if self._quitting:
            event.accept()
            return
        if self.tray is not None and self.c.settings.minimize_to_tray:
            event.ignore()
            self.hide_to_tray()
            return
        event.accept()
        self.quit()

    def quit(self) -> None:
        self._quitting = True
        self._save_geometry()
        if self.mini.isVisible():
            try:
                self.c.db.set_state("mini_position", self.mini.saved_position())
            except DatabaseError:
                pass
        self.mini.close()
        if self.tray is not None:
            self.tray.hide()
        QApplication.instance().quit()

    # ------------------------------------------------------------- geometry
    def _save_geometry(self) -> None:
        if not self.isVisible():
            return
        try:
            self.c.db.set_state("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        except DatabaseError as exc:
            log.debug("Could not save geometry: %s", exc)

    def _restore_geometry(self) -> None:
        try:
            data = self.c.db.get_state("window_geometry")
        except DatabaseError:
            data = None
        if isinstance(data, str):
            self.restoreGeometry(QByteArray.fromBase64(data.encode()))
