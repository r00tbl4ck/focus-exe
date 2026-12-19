"""Cross-platform idle monitor.

Backends, tried in order for the current platform:

* Windows - ``GetLastInputInfo`` (polled).
* Wayland - ``ext-idle-notify-v1`` (event driven, see :mod:`focus_exe.idle.wayland`),
  then GNOME Mutter's ``IdleMonitor`` DBus API (polled).
* X11 - the XScreenSaver extension via ``libXss`` (polled), then the
  ``org.freedesktop.ScreenSaver.GetSessionIdleTime`` DBus call (polled).

The monitor only does work while :meth:`IdleMonitor.start` is active - the
controller starts it during running focus sessions only.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import sys
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger(__name__)

POLL_MS = 5000


# --------------------------------------------------------------- poll backends
def _windows_idle_probe() -> Callable[[], float] | None:
    if sys.platform != "win32":
        return None

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint32)]

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    def probe() -> float:
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not user32.GetLastInputInfo(ctypes.byref(info)):
            raise OSError("GetLastInputInfo failed")
        return ((kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0

    return probe


def _xss_idle_probe() -> Callable[[], float] | None:
    if not os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return None  # under Wayland, XWayland only sees input to X11 clients
    xlib_name = ctypes.util.find_library("X11")
    xss_name = ctypes.util.find_library("Xss")
    if not xlib_name or not xss_name:
        return None

    class XScreenSaverInfo(ctypes.Structure):
        _fields_ = [
            ("window", ctypes.c_ulong),
            ("state", ctypes.c_int),
            ("kind", ctypes.c_int),
            ("til_or_since", ctypes.c_ulong),
            ("idle", ctypes.c_ulong),
            ("eventMask", ctypes.c_ulong),
        ]

    try:
        xlib = ctypes.CDLL(xlib_name)
        xss = ctypes.CDLL(xss_name)
    except OSError:
        return None
    xlib.XOpenDisplay.restype = ctypes.c_void_p
    xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    xlib.XDefaultRootWindow.restype = ctypes.c_ulong
    xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(XScreenSaverInfo)
    xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XScreenSaverInfo)]
    display = xlib.XOpenDisplay(None)
    if not display:
        return None
    root = xlib.XDefaultRootWindow(display)
    info = xss.XScreenSaverAllocInfo()

    def probe() -> float:
        if not xss.XScreenSaverQueryInfo(display, root, info):
            raise OSError("XScreenSaverQueryInfo failed")
        return info.contents.idle / 1000.0

    try:
        probe()
    except OSError:
        return None
    return probe


def _dbus_idle_probe(service: str, path: str, interface: str, method: str, unit: float):
    try:
        from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage
    except ImportError:
        return None
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    iface = QDBusInterface(service, path, interface, bus)
    if not iface.isValid():
        return None

    def probe() -> float:
        reply = iface.call(method)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage or not reply.arguments():
            raise OSError(reply.errorMessage() or "no reply")
        return float(reply.arguments()[0]) * unit

    try:
        probe()
    except OSError:
        return None
    probe.iface = iface  # keep a reference
    return probe


def _mutter_probe():
    return _dbus_idle_probe(
        "org.gnome.Mutter.IdleMonitor",
        "/org/gnome/Mutter/IdleMonitor/Core",
        "org.gnome.Mutter.IdleMonitor",
        "GetIdletime",
        0.001,
    )


def _freedesktop_probe():
    # KDE returns milliseconds; older GNOME/MATE screensavers returned seconds.
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    unit = 0.001 if "KDE" in desktop else 1.0
    return _dbus_idle_probe(
        "org.freedesktop.ScreenSaver",
        "/org/freedesktop/ScreenSaver",
        "org.freedesktop.ScreenSaver",
        "GetSessionIdleTime",
        unit,
    )


# --------------------------------------------------------------------- monitor
class IdleMonitor(QObject):
    """Emits ``idle_started(idle_seconds)`` once the user has been inactive for the
    configured threshold, and ``idle_ended()`` when activity resumes."""

    idle_started = Signal(float)
    idle_ended = Signal()

    def __init__(self, threshold_seconds: float = 300, parent=None) -> None:
        super().__init__(parent)
        self._threshold = float(threshold_seconds)
        self._active = False
        self._idle = False
        self._probe: Callable[[], float] | None = None
        self._wayland = None
        self.backend_name = "unavailable"
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._select_backend()

    @property
    def available(self) -> bool:
        return self._probe is not None or self._wayland is not None

    @property
    def is_idle(self) -> bool:
        return self._idle

    def _select_backend(self) -> None:
        candidates: list[tuple[str, Callable]] = []
        if sys.platform == "win32":
            candidates.append(("Windows input API", _windows_idle_probe))
        elif os.environ.get("WAYLAND_DISPLAY"):
            if self._try_wayland():
                return
            candidates.append(("GNOME Mutter", _mutter_probe))
        else:
            candidates += [("X11 screensaver", _xss_idle_probe), ("freedesktop ScreenSaver", _freedesktop_probe)]
            candidates.append(("GNOME Mutter", _mutter_probe))
        for name, factory in candidates:
            try:
                probe = factory()
            except Exception as exc:  # defensive: never fail app start-up over idle detection
                log.debug("Idle backend %s failed: %s", name, exc)
                probe = None
            if probe:
                self._probe = probe
                self.backend_name = name
                log.info("Idle detection backend: %s", name)
                return
        log.info("No idle detection backend available")

    def _try_wayland(self) -> bool:
        try:
            from focus_exe.idle.wayland import WaylandIdleNotifier

            notifier = WaylandIdleNotifier(self)
        except Exception as exc:
            log.debug("Wayland idle notifier failed: %s", exc)
            return False
        if not notifier.available:
            notifier.deleteLater()
            return False
        notifier.idled.connect(self._on_wayland_idled)
        notifier.resumed.connect(self._on_activity)
        self._wayland = notifier
        self.backend_name = "Wayland ext-idle-notify"
        log.info("Idle detection backend: %s", self.backend_name)
        return True

    # ----------------------------------------------------------------- control
    def set_threshold(self, seconds: float) -> None:
        self._threshold = max(10.0, float(seconds))
        if self._active and self._wayland is not None:
            self._wayland.watch(int(self._threshold * 1000))

    def start(self) -> None:
        if self._active or not self.available:
            return
        self._active = True
        self._idle = False
        if self._wayland is not None:
            self._wayland.watch(int(self._threshold * 1000))
        else:
            self._timer.start()

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        self._timer.stop()
        if self._wayland is not None:
            self._wayland.unwatch()

    def shutdown(self) -> None:
        self.stop()
        if self._wayland is not None:
            self._wayland.close()

    # ---------------------------------------------------------------- internal
    def _poll(self) -> None:
        if self._probe is None:
            return
        try:
            idle = self._probe()
        except Exception as exc:
            log.warning("Idle probe failed (%s); disabling idle detection", exc)
            self._probe = None
            self._timer.stop()
            return
        if not self._idle and idle >= self._threshold:
            self._idle = True
            self.idle_started.emit(idle)
        elif self._idle and idle < self._threshold:
            self._on_activity()

    def _on_wayland_idled(self) -> None:
        if not self._idle:
            self._idle = True
            self.idle_started.emit(self._threshold)

    def _on_activity(self) -> None:
        if self._idle:
            self._idle = False
            self.idle_ended.emit()
