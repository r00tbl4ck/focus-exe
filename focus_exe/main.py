"""Application entry point."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sqlite3
import sys
import traceback
from logging.handlers import RotatingFileHandler

from focus_exe import APP_ID, APP_NAME, APP_ORG, __version__
from focus_exe import paths

log = logging.getLogger("focus_exe")


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="focus-exe", description=f"{APP_NAME} - focus timer")
    parser.add_argument("--minimized", action="store_true", help="start hidden in the system tray")
    parser.add_argument("--mini", action="store_true", help="start in mini timer mode")
    parser.add_argument("--data-dir", help="use an alternative data directory")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args, _unknown = parser.parse_known_args(argv)  # leave Qt's own arguments alone
    return args


def _setup_logging(debug: bool) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    try:
        handlers.append(RotatingFileHandler(paths.log_path(), maxBytes=512_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
    )


def _choose_platform() -> None:
    """On Wayland, prefer XWayland unless the user chose native Wayland.

    Wayland does not let applications keep a window above others or choose where a
    window appears, which always-on-top mode and the mini timer rely on. XWayland
    supports both. ``xcb;wayland`` makes Qt fall back to Wayland if XWayland is missing.
    """
    if not sys.platform.startswith("linux") or os.environ.get("QT_QPA_PLATFORM"):
        return
    if not os.environ.get("WAYLAND_DISPLAY") or not os.environ.get("DISPLAY"):
        return
    backend = "auto"
    try:
        conn = sqlite3.connect(f"file:{paths.database_path()}?mode=ro", uri=True, timeout=1)
        row = conn.execute("SELECT value FROM settings WHERE key = 'display_backend'").fetchone()
        conn.close()
        if row:
            backend = row[0].strip('"')
    except sqlite3.Error:
        pass
    if backend != "native":
        os.environ["QT_QPA_PLATFORM"] = "xcb;wayland"


def _desktop_entry_installed() -> bool:
    if not sys.platform.startswith("linux"):
        return False
    dirs = [os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")]
    dirs += (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return any(os.path.exists(os.path.join(d, "applications", f"{APP_ID}.desktop")) for d in dirs if d)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    args = _parse_args(argv[1:])
    if args.data_dir:
        os.environ["FOCUS_EXE_DATA_DIR"] = os.path.abspath(os.path.expanduser(args.data_dir))
    _setup_logging(args.debug)
    _choose_platform()

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_ORG)
    app.setApplicationVersion(__version__)
    if _desktop_entry_installed():
        # Lets Wayland compositors / portals associate windows with the menu entry and icon.
        app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    log.info("%s %s starting on %s (Qt platform: %s)", APP_NAME, __version__, sys.platform, app.platformName())

    from focus_exe.services.single_instance import SingleInstance

    instance = SingleInstance()
    if instance.notify_existing("show"):
        log.info("Another instance is running; asked it to show itself")
        return 0
    instance.listen()

    from focus_exe.core.controller import AppController
    from focus_exe.data.database import Database, DatabaseError
    from focus_exe.ui import icons
    from focus_exe.ui.main_window import MainWindow
    from focus_exe.ui.theme import theme
    from focus_exe.ui.tray import TrayIcon

    try:
        db = Database(paths.database_path(), paths.pending_sessions_path())
    except DatabaseError as exc:
        QMessageBox.critical(None, APP_NAME, f"The database could not be opened:\n\n{exc}\n\nLocation: {paths.database_path()}")
        return 1

    controller = AppController(db)
    theme().apply(app, controller.settings.theme, controller.settings.accent_color)
    app.setWindowIcon(icons.app_icon(controller.settings.accent_color))
    controller.settings_changed.connect(lambda s: app.setWindowIcon(icons.app_icon(s.accent_color)))

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = TrayIcon(controller)
        tray.show()
        controller.notifier.set_tray(tray)
    else:
        log.warning("No system tray available; closing the window will quit")

    window = MainWindow(controller, tray)
    instance.message_received.connect(lambda _msg: window.bring_to_front())

    # --------------------------------------------------- error handling
    def excepthook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            app.quit()
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Unhandled exception:\n%s", text)
        try:
            controller.toast.emit(f"Unexpected error: {exc}. Details were written to the log.", "error")
        except Exception:
            pass

    sys.excepthook = excepthook

    def request_quit(*_args) -> None:
        log.info("Termination signal received")
        QTimer.singleShot(0, window.quit)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, request_quit)
        except (ValueError, OSError, AttributeError):
            pass
    # Let the Python interpreter run periodically so signal handlers fire.
    signal_pump = QTimer()
    signal_pump.start(500)
    signal_pump.timeout.connect(lambda: None)

    app.aboutToQuit.connect(controller.shutdown)
    app.aboutToQuit.connect(instance.close)
    if hasattr(app, "commitDataRequest"):
        # Session logout: make sure the in-progress session is saved.
        app.commitDataRequest.connect(lambda _mgr: controller.shutdown())

    # ------------------------------------------------------ first show
    start_hidden = (args.minimized or controller.settings.start_minimized) and tray is not None
    if args.mini:
        window.toggle_mini()
    elif not start_hidden:
        window.show()
    else:
        window._on_visibility_changed()

    def after_start() -> None:
        for message in controller.startup_messages():
            controller.toast.emit(message, "warning")
        snap = controller.pending_recovery()
        if snap:
            elapsed = int(float(snap.get("elapsed", 0)))
            phase = snap.get("phase", "focus").replace("_", " ")
            task = snap.get("task_name") or "untitled task"
            box = QMessageBox(window if window.isVisible() else None)
            box.setWindowTitle(APP_NAME)
            box.setIcon(QMessageBox.Icon.Question)
            box.setText("Focus.exe did not close properly last time.")
            box.setInformativeText(
                f"A {phase} session ({task}) had been running for {elapsed // 60} min {elapsed % 60} s.\n\n"
                "Resume it, or save it to your history as interrupted?"
            )
            resume = box.addButton("Resume session", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Save as interrupted", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(resume)
            box.exec()
            if box.clickedButton() is resume:
                controller.resume_recovered(snap)
            else:
                controller.discard_recovered(snap)

    QTimer.singleShot(150, after_start)
    code = app.exec()
    controller.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
