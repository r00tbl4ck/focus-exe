"""Desktop notifications.

Linux: ``notify-send`` (libnotify) or ``gdbus`` talking to the freedesktop
notification service, both launched detached so the UI never blocks. If neither is
available - and on Windows/macOS - the system tray balloon/toast is used.
"""

from __future__ import annotations

import logging
import shutil
import sys

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QSystemTrayIcon

from focus_exe import APP_NAME
from focus_exe.paths import asset_path

log = logging.getLogger(__name__)


class Notifier:
    def __init__(self) -> None:
        self.enabled = True
        self._tray: QSystemTrayIcon | None = None
        self._notify_send = shutil.which("notify-send") if sys.platform.startswith("linux") else None
        self._gdbus = shutil.which("gdbus") if sys.platform.startswith("linux") else None
        self._icon = str(asset_path("focus-exe.svg"))

    def set_tray(self, tray: QSystemTrayIcon | None) -> None:
        self._tray = tray

    @property
    def backend(self) -> str:
        if self._notify_send:
            return "libnotify"
        if self._gdbus:
            return "D-Bus"
        if self._tray is not None and QSystemTrayIcon.supportsMessages():
            return "system tray"
        return "none"

    def notify(self, title: str, body: str, *, urgent: bool = False, force: bool = False) -> bool:
        if not (self.enabled or force):
            return False
        if self._notify_send:
            args = ["-a", APP_NAME, "-i", self._icon, "-u", "critical" if urgent else "normal", "-t", "8000", title, body]
            if QProcess.startDetached(self._notify_send, args)[0]:
                return True
        if self._gdbus:
            args = [
                "call", "--session",
                "--dest", "org.freedesktop.Notifications",
                "--object-path", "/org/freedesktop/Notifications",
                "--method", "org.freedesktop.Notifications.Notify",
                APP_NAME, "0", self._icon, title, body, "[]", "{}", "8000",
            ]
            if QProcess.startDetached(self._gdbus, args)[0]:
                return True
        if self._tray is not None and self._tray.isVisible():
            self._tray.showMessage(title, body, self._tray.icon(), 8000)
            return True
        log.info("Notification not shown (no backend): %s - %s", title, body)
        return False
