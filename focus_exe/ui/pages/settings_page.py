"""Settings page. Every change is validated and saved immediately."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from focus_exe import APP_NAME, __version__
from focus_exe.core.controller import AppController
from focus_exe.core.settings import ACCENT_PRESETS, INT_LIMITS, SOUND_CHOICES, Settings
from focus_exe.paths import data_dir, database_path
from focus_exe.services.sounds import SOUND_LABELS
from focus_exe.ui.shortcuts import SHORTCUTS
from focus_exe.ui.widgets.controls import SegmentedControl, SwatchRow, ToggleSwitch, make_button
from focus_exe.ui.widgets.layout import Card, ResponsiveGrid, label, page_header, separator


def _row(title: str, description: str, control: QWidget) -> QWidget:
    w = QWidget()
    layout = QHBoxLayout(w)
    layout.setContentsMargins(0, 4, 0, 4)
    layout.setSpacing(16)
    text = QVBoxLayout()
    text.setSpacing(2)
    text.addWidget(label(title))
    if description:
        text.addWidget(label(description, "muted", wrap=True))
    layout.addLayout(text, 1)
    layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    return w


class SettingsPage(QWidget):
    def __init__(self, controller: AppController, tray_available: bool, parent=None) -> None:
        super().__init__(parent)
        self.c = controller
        self._loading = False
        self._pending: dict = {}
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(350)
        self._save_timer.timeout.connect(self._flush)

        content = QWidget()
        col = QVBoxLayout(content)
        col.setContentsMargins(32, 24, 32, 28)
        col.setSpacing(18)
        col.addWidget(page_header("Settings", "Changes are saved automatically."))

        grid = ResponsiveGrid(min_column_width=420, max_columns=2)
        col.addWidget(grid)

        # ---------------------------------------------------------- timer
        timer = self._card("Timer")
        self.focus = self._spin("focus_minutes", " min")
        self.short = self._spin("short_break_minutes", " min")
        self.long = self._spin("long_break_minutes", " min")
        self.cycle = self._spin("sessions_before_long_break", "")
        timer.layout_.addWidget(_row("Focus", "Length of a focus session", self.focus))
        timer.layout_.addWidget(_row("Short break", "Break between focus sessions", self.short))
        timer.layout_.addWidget(_row("Long break", "Break after a full set", self.long))
        timer.layout_.addWidget(_row("Sessions before long break", "Focus sessions per set", self.cycle))
        timer.layout_.addWidget(separator())
        self.auto_breaks = self._toggle("auto_start_breaks")
        self.auto_focus = self._toggle("auto_start_focus")
        timer.layout_.addWidget(_row("Auto-start breaks", "Begin the break as soon as focus ends", self.auto_breaks))
        timer.layout_.addWidget(_row("Auto-start next session", "Begin focusing again when a break ends", self.auto_focus))
        grid.add(timer)

        # ----------------------------------------------------------- goal
        goal = self._card("Daily goal")
        self.goal = self._spin("daily_goal_minutes", " min", step=15)
        self.goal.setSpecialValueText("Off")
        goal.layout_.addWidget(_row("Daily focus goal", "Completed focus time to aim for each day (0 = off)", self.goal))
        self.motivation = self._toggle("show_motivation")
        goal.layout_.addWidget(_row("Daily motivation", "Show a new motivational message each day", self.motivation))
        goal.layout_.addWidget(separator())
        goal.layout_.addWidget(label("Idle detection", "section"))
        self.idle = self._toggle("idle_detection")
        self.idle_minutes = self._spin("idle_threshold_minutes", " min")
        self.idle_resume = self._toggle("idle_auto_resume")
        backend = self.c.idle.backend_name
        idle_desc = (
            f"Pause focus when you are away (detected via {backend}). Idle time is not counted."
            if self.c.idle.available
            else "Not available on this system: no supported idle-time source was found."
        )
        goal.layout_.addWidget(_row("Pause when inactive", idle_desc, self.idle))
        goal.layout_.addWidget(_row("Inactivity threshold", "Minutes without keyboard or mouse input", self.idle_minutes))
        goal.layout_.addWidget(_row("Resume automatically", "Continue the session when you come back", self.idle_resume))
        if not self.c.idle.available:
            for w in (self.idle, self.idle_minutes, self.idle_resume):
                w.setEnabled(False)
        grid.add(goal)

        # ----------------------------------------------------- appearance
        look = self._card("Appearance")
        self.theme = SegmentedControl(["Dark", "Light"])
        self.theme.setMinimumWidth(170)
        self.theme.changed.connect(lambda i: self._set("theme", "dark" if i == 0 else "light"))
        look.layout_.addWidget(_row("Theme", "", self.theme))
        look.layout_.addWidget(label("Accent colour"))
        swatch_row = QHBoxLayout()
        self.swatches = SwatchRow(ACCENT_PRESETS)
        self.swatches.picked.connect(lambda c: self._set("accent_color", c, immediate=True))
        swatch_row.addWidget(self.swatches, 1)
        custom = make_button("Custom", "palette", variant="ghost")
        custom.clicked.connect(self._pick_color)
        swatch_row.addWidget(custom)
        look.layout_.addLayout(swatch_row)
        grid.add(look)

        # --------------------------------------------- sound & notification
        sound = self._card("Sound & notifications")
        self.sound_on = self._toggle("sound_enabled")
        sound.layout_.addWidget(_row("Play a sound", "When a session ends", self.sound_on))
        self.sound_name = QComboBox()
        for key in SOUND_CHOICES:
            self.sound_name.addItem(SOUND_LABELS[key], key)
        self.sound_name.currentIndexChanged.connect(
            lambda _: self._set("sound_name", self.sound_name.currentData(), immediate=True)
        )
        test = make_button("", "volume", variant="ghost", tooltip="Play the selected sound")
        test.clicked.connect(lambda: self.c.sounds.play(self.sound_name.currentData(), force=True))
        sound_ctl = QWidget()
        sl = QHBoxLayout(sound_ctl)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.addWidget(self.sound_name)
        sl.addWidget(test)
        sound.layout_.addWidget(_row("Sound", "", sound_ctl))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(170)
        self.volume.valueChanged.connect(lambda v: self._set("sound_volume", v))
        self.volume.sliderReleased.connect(lambda: self.c.sounds.play(force=True))
        sound.layout_.addWidget(_row("Volume", "", self.volume))
        if not self.c.sounds.available:
            for w in (self.sound_on, self.sound_name, self.volume, test):
                w.setEnabled(False)
        sound.layout_.addWidget(separator())
        self.notify = self._toggle("notifications_enabled")
        notify_test = make_button("Test", "bell", variant="ghost")
        notify_test.clicked.connect(lambda: self.c.notifier.notify(APP_NAME, "Notifications are working.", force=True))
        nctl = QWidget()
        nl = QHBoxLayout(nctl)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.addWidget(notify_test)
        nl.addWidget(self.notify)
        sound.layout_.addWidget(_row("Desktop notifications", f"Delivered via {self.c.notifier.backend}", nctl))
        grid.add(sound)

        # -------------------------------------------------------- window
        window = self._card("Window & system")
        self.on_top = self._toggle("always_on_top")
        on_top_desc = "Keep the main window above other windows"
        if QGuiApplication.platformName() == "wayland":
            on_top_desc += ". Not supported by native Wayland: set Display backend to Automatic and restart."
            self.on_top.setEnabled(False)
        window.layout_.addWidget(_row("Always on top", on_top_desc, self.on_top))
        self.to_tray = self._toggle("minimize_to_tray")
        window.layout_.addWidget(_row("Close to tray", "Closing the window keeps the timer running in the tray", self.to_tray))
        self.start_min = self._toggle("start_minimized")
        window.layout_.addWidget(_row("Start minimised", "Start hidden in the system tray", self.start_min))
        if not tray_available:
            for w in (self.to_tray, self.start_min):
                w.setEnabled(False)
        self.login = self._toggle("launch_at_login")
        window.layout_.addWidget(_row("Launch at login", "Start Focus.exe when you sign in", self.login))
        if sys.platform.startswith("linux"):
            self.backend = QComboBox()
            self.backend.addItem("Automatic", "auto")
            self.backend.addItem("Native Wayland", "native")
            self.backend.currentIndexChanged.connect(self._backend_changed)
            window.layout_.addWidget(_row(
                "Display backend",
                f"Currently {QGuiApplication.platformName()}. On Wayland, Automatic uses XWayland so "
                "always-on-top and mini timer placement work. Takes effect after restart.",
                self.backend,
            ))
        else:
            self.backend = None
        grid.add(window)

        # ----------------------------------------------------- shortcuts
        keys = self._card("Keyboard shortcuts")
        kgrid = QGridLayout()
        kgrid.setHorizontalSpacing(18)
        kgrid.setVerticalSpacing(6)
        for i, (key, desc, _) in enumerate(SHORTCUTS):
            k = label(key)
            k.setStyleSheet("font-weight: 600;")
            kgrid.addWidget(k, i, 0)
            kgrid.addWidget(label(desc, "muted"), i, 1)
        kgrid.setColumnStretch(1, 1)
        keys.layout_.addLayout(kgrid)
        grid.add(keys)

        # ---------------------------------------------------------- data
        data = self._card("Data & about")
        data.layout_.addWidget(label(f"{APP_NAME} {__version__}  ·  works fully offline", "muted"))
        db_label = label(str(database_path()), "faint", wrap=True)
        db_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        data.layout_.addWidget(label("Database"))
        data.layout_.addWidget(db_label)
        open_btn = make_button("Open data folder", "folder", variant="ghost")
        open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir()))))
        row = QHBoxLayout()
        row.addWidget(open_btn)
        row.addStretch(1)
        data.layout_.addLayout(row)
        grid.add(data)

        for card in content.findChildren(Card):
            card.layout_.addStretch(1)  # keep content top-aligned when a grid row is taller
        col.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        self.load(self.c.settings)
        self.c.settings_changed.connect(self.load)

    # --------------------------------------------------------------- builders
    def _card(self, title: str) -> Card:
        card = Card(spacing=10)
        card.layout_.addWidget(label(title, "section"))
        card.layout_.addSpacing(2)
        return card

    def _spin(self, key: str, suffix: str, step: int = 1) -> QSpinBox:
        spin = QSpinBox()
        limits = INT_LIMITS[key]
        spin.setRange(limits.low, limits.high)
        spin.setSingleStep(step)
        spin.setSuffix(suffix)
        spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        spin.setFixedWidth(110)
        spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        spin.setProperty("setting", key)
        spin.valueChanged.connect(lambda v, k=key: self._set(k, v))
        return spin

    def _toggle(self, key: str) -> ToggleSwitch:
        toggle = ToggleSwitch()
        toggle.setProperty("setting", key)
        toggle.toggled.connect(lambda v, k=key: self._set(k, v, immediate=True))
        return toggle

    # ----------------------------------------------------------------- state
    def load(self, s: Settings) -> None:
        self._loading = True
        try:
            for w in self.findChildren(QWidget):
                key = w.property("setting")
                if not key:
                    continue
                value = getattr(s, key)
                if isinstance(w, QSpinBox) and w.value() != value and not w.hasFocus():
                    w.setValue(value)
                elif isinstance(w, ToggleSwitch) and w.isChecked() != value:
                    w.setChecked(value)
            self.theme.set_current_index(0 if s.theme == "dark" else 1, animate=False)
            self.swatches.set_current(s.accent_color)
            idx = self.sound_name.findData(s.sound_name)
            if idx >= 0:
                self.sound_name.setCurrentIndex(idx)
            if not self.volume.isSliderDown():
                self.volume.setValue(s.sound_volume)
            if self.backend is not None:
                self.backend.setCurrentIndex(max(0, self.backend.findData(s.display_backend)))
        finally:
            self._loading = False

    def _set(self, key: str, value, immediate: bool = False) -> None:
        if self._loading:
            return
        self._pending[key] = value
        if immediate:
            self._flush()
        else:
            self._save_timer.start()

    def _flush(self) -> None:
        self._save_timer.stop()
        if self._pending:
            changes, self._pending = self._pending, {}
            self.c.update_settings(**changes)

    def _pick_color(self) -> None:
        color = QColorDialog.getColor(QColor(self.c.settings.accent_color), self, "Accent colour")
        if color.isValid():
            self._set("accent_color", color.name(), immediate=True)

    def _backend_changed(self, _index: int) -> None:
        if self._loading or self.backend is None:
            return
        self._set("display_backend", self.backend.currentData(), immediate=True)
        self.c.toast.emit("Display backend saved. Restart Focus.exe to apply it.", "info")

    def hideEvent(self, event) -> None:
        self._flush()
        super().hideEvent(event)
