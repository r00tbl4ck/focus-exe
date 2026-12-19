"""Minimal Wayland client for the ``ext-idle-notify-v1`` protocol, using ctypes.

Wayland compositors deliberately do not expose a global "idle time" query, so the
classic X11/DBus approaches do not work on e.g. KDE Plasma (Wayland). Instead the
compositor can *notify* a client after the user has been inactive for a given time.
This module opens its own connection to the compositor (independent of the Qt
platform plugin, so it also works when Qt runs under XWayland), binds
``ext_idle_notifier_v1`` and dispatches events through a ``QSocketNotifier``.

Supported by KWin (Plasma 5.27+/6), Sway, Hyprland, niri, Wayfire, labwc, COSMIC and
other wlroots compositors. Requires ``libwayland-client`` only.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging

from PySide6.QtCore import QObject, QSocketNotifier, Signal

log = logging.getLogger(__name__)

WL_MARSHAL_FLAG_DESTROY = 1


class _WlMessage(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p),
        ("signature", ctypes.c_char_p),
        ("types", ctypes.c_void_p),
    ]


class _WlInterface(ctypes.Structure):
    pass


_WlInterface._fields_ = [
    ("name", ctypes.c_char_p),
    ("version", ctypes.c_int),
    ("method_count", ctypes.c_int),
    ("methods", ctypes.POINTER(_WlMessage)),
    ("event_count", ctypes.c_int),
    ("events", ctypes.POINTER(_WlMessage)),
]

_GLOBAL_CB = ctypes.CFUNCTYPE(
    None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_uint32
)
_GLOBAL_REMOVE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
_SIMPLE_CB = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)


class _RegistryListener(ctypes.Structure):
    _fields_ = [("global_", _GLOBAL_CB), ("global_remove", _GLOBAL_REMOVE_CB)]


class _NotificationListener(ctypes.Structure):
    _fields_ = [("idled", _SIMPLE_CB), ("resumed", _SIMPLE_CB)]


class WaylandIdleNotifier(QObject):
    """Emits ``idled`` after ``timeout`` ms of inactivity and ``resumed`` on activity."""

    idled = Signal()
    resumed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lib = None
        self._display = None
        self._registry = None
        self._seat = None
        self._notifier = None
        self._notification = None
        self._socket: QSocketNotifier | None = None
        self._globals: dict[str, tuple[int, int]] = {}
        self._keep: list = []  # keep ctypes objects alive
        self.available = self._connect()

    # ------------------------------------------------------------------ setup
    def _connect(self) -> bool:
        name = ctypes.util.find_library("wayland-client") or "libwayland-client.so.0"
        try:
            lib = ctypes.CDLL(name)
        except OSError:
            return False
        self._lib = lib
        lib.wl_display_connect.restype = ctypes.c_void_p
        lib.wl_display_connect.argtypes = [ctypes.c_char_p]
        lib.wl_display_get_fd.argtypes = [ctypes.c_void_p]
        lib.wl_display_roundtrip.argtypes = [ctypes.c_void_p]
        lib.wl_display_dispatch.argtypes = [ctypes.c_void_p]
        lib.wl_display_flush.argtypes = [ctypes.c_void_p]
        lib.wl_display_disconnect.argtypes = [ctypes.c_void_p]
        lib.wl_proxy_get_version.argtypes = [ctypes.c_void_p]
        lib.wl_proxy_get_version.restype = ctypes.c_uint32
        lib.wl_proxy_add_listener.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        lib.wl_proxy_marshal_flags.restype = ctypes.c_void_p
        if not hasattr(lib, "wl_proxy_marshal_flags"):  # libwayland < 1.20
            return False

        self._display = lib.wl_display_connect(None)
        if not self._display:
            return False

        self._build_interfaces()
        registry_iface = ctypes.c_void_p.in_dll(lib, "wl_registry_interface")
        self._registry = self._marshal(
            self._display, 1, ctypes.addressof(registry_iface), 0, None
        )
        listener = _RegistryListener(_GLOBAL_CB(self._on_global), _GLOBAL_REMOVE_CB(lambda *a: None))
        self._keep.append(listener)
        lib.wl_proxy_add_listener(self._registry, ctypes.addressof(listener), None)
        lib.wl_display_roundtrip(self._display)

        if "ext_idle_notifier_v1" not in self._globals or "wl_seat" not in self._globals:
            log.info("Compositor does not offer ext_idle_notifier_v1")
            self.close()
            return False

        seat_iface = ctypes.c_void_p.in_dll(lib, "wl_seat_interface")
        self._seat = self._bind("wl_seat", ctypes.addressof(seat_iface), b"wl_seat", 1)
        # Version 2 adds get_input_idle_notification, which reports real input
        # inactivity and ignores idle inhibitors (e.g. a video playing elsewhere).
        self._notifier = self._bind(
            "ext_idle_notifier_v1", ctypes.addressof(self._notifier_iface), b"ext_idle_notifier_v1", 2
        )
        self._notifier_version = self._lib.wl_proxy_get_version(self._notifier)
        lib.wl_display_roundtrip(self._display)

        fd = lib.wl_display_get_fd(self._display)
        self._socket = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
        self._socket.activated.connect(self._dispatch)
        return True

    def _build_interfaces(self) -> None:
        nulls = (ctypes.c_void_p * 4)()
        self._keep.append(nulls)
        notif_iface = _WlInterface()
        notifier_iface = _WlInterface()
        seat_iface = ctypes.c_void_p.in_dll(self._lib, "wl_seat_interface")
        get_types = (ctypes.c_void_p * 3)(ctypes.addressof(notif_iface), None, ctypes.addressof(seat_iface))

        notifier_methods = (_WlMessage * 3)(
            _WlMessage(b"destroy", b"", ctypes.addressof(nulls)),
            _WlMessage(b"get_idle_notification", b"nuo", ctypes.addressof(get_types)),
            _WlMessage(b"get_input_idle_notification", b"2nuo", ctypes.addressof(get_types)),
        )
        notifier_iface.name = b"ext_idle_notifier_v1"
        notifier_iface.version = 2
        notifier_iface.method_count = 3
        notifier_iface.methods = notifier_methods
        notifier_iface.event_count = 0
        notifier_iface.events = None

        notif_methods = (_WlMessage * 1)(_WlMessage(b"destroy", b"", ctypes.addressof(nulls)))
        notif_events = (_WlMessage * 2)(
            _WlMessage(b"idled", b"", ctypes.addressof(nulls)),
            _WlMessage(b"resumed", b"", ctypes.addressof(nulls)),
        )
        notif_iface.name = b"ext_idle_notification_v1"
        notif_iface.version = 2
        notif_iface.method_count = 1
        notif_iface.methods = notif_methods
        notif_iface.event_count = 2
        notif_iface.events = notif_events

        self._keep += [notif_iface, notifier_iface, get_types, notifier_methods, notif_methods, notif_events]
        self._notif_iface = notif_iface
        self._notifier_iface = notifier_iface

    def _marshal(self, proxy, opcode: int, iface_addr, flags: int, *args, version: int | None = None):
        if version is None:
            version = self._lib.wl_proxy_get_version(proxy)
        c_args = []
        for a in args:
            if a is None:
                c_args.append(ctypes.c_void_p(None))
            elif isinstance(a, int):
                c_args.append(ctypes.c_uint32(a))
            elif isinstance(a, bytes):
                c_args.append(ctypes.c_char_p(a))
            else:
                c_args.append(a)
        return self._lib.wl_proxy_marshal_flags(
            ctypes.c_void_p(proxy),
            ctypes.c_uint32(opcode),
            ctypes.c_void_p(iface_addr) if iface_addr else ctypes.c_void_p(None),
            ctypes.c_uint32(version),
            ctypes.c_uint32(flags),
            *c_args,
        )

    def _bind(self, global_name: str, iface_addr: int, iface_name: bytes, version: int):
        name, offered = self._globals[global_name]
        version = min(version, offered)
        # wl_registry.bind(name: uint, id: new_id) - untyped new_id expands to (interface, version, id)
        return self._marshal(
            self._registry, 0, iface_addr, 0, name, iface_name, version, None, version=version
        )

    def _on_global(self, _data, _registry, name, interface, version) -> None:
        iface = interface.decode(errors="replace") if interface else ""
        if iface in ("ext_idle_notifier_v1", "wl_seat") and iface not in self._globals:
            self._globals[iface] = (name, version)

    # ---------------------------------------------------------------- control
    def watch(self, timeout_ms: int) -> None:
        """(Re)arm the idle notification with a new timeout."""
        if not self.available:
            return
        self.unwatch()
        opcode = 2 if self._notifier_version >= 2 else 1
        self._notification = self._marshal(
            self._notifier,
            opcode,
            ctypes.addressof(self._notif_iface),
            0,
            None,
            int(timeout_ms),
            ctypes.c_void_p(self._seat),
        )
        listener = _NotificationListener(_SIMPLE_CB(self._on_idled), _SIMPLE_CB(self._on_resumed))
        self._notification_listener = listener
        self._lib.wl_proxy_add_listener(self._notification, ctypes.addressof(listener), None)
        self._lib.wl_display_flush(self._display)

    def unwatch(self) -> None:
        if self._notification:
            self._marshal(self._notification, 0, None, WL_MARSHAL_FLAG_DESTROY)
            self._notification = None
            self._lib.wl_display_flush(self._display)

    def _on_idled(self, _data, _proxy) -> None:
        self.idled.emit()

    def _on_resumed(self, _data, _proxy) -> None:
        self.resumed.emit()

    def _dispatch(self) -> None:
        if self._display and self._lib.wl_display_dispatch(self._display) < 0:
            log.warning("Wayland connection lost; idle detection disabled")
            self.close()

    def close(self) -> None:
        if self._socket is not None:
            self._socket.setEnabled(False)
            self._socket.deleteLater()
            self._socket = None
        if self._display:
            try:
                self.unwatch()
            except Exception:
                pass
            self._lib.wl_display_disconnect(self._display)
            self._display = None
        self.available = False
