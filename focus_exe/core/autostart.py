"""Launch-at-login integration.

* Linux: an XDG autostart entry in ``~/.config/autostart`` (works on KDE, GNOME,
  XFCE, Cinnamon and any other XDG-compliant desktop).
* Windows: a value under ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``.
"""

from __future__ import annotations

import logging
import os
import shlex
import sys
from pathlib import Path

from focus_exe import APP_ID, APP_NAME
from focus_exe.paths import asset_path, project_root

log = logging.getLogger(__name__)

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def launch_command() -> list[str]:
    """Command that starts the application minimised to the tray."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    executable = sys.executable
    if sys.platform == "win32" and executable.lower().endswith("python.exe"):
        pythonw = Path(executable).with_name("pythonw.exe")
        if pythonw.exists():
            executable = str(pythonw)
    return [executable, str(project_root() / "focus.py"), "--minimized"]


def _desktop_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def is_enabled() -> bool:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.QueryValueEx(key, APP_NAME)
            return True
        except OSError:
            return False
    return _desktop_file().exists()


def set_enabled(enabled: bool) -> bool:
    """Enable or disable launching at login. Returns True on success."""
    try:
        if sys.platform == "win32":
            return _set_windows(enabled)
        return _set_xdg(enabled)
    except OSError as exc:
        log.error("Could not update autostart: %s", exc)
        return False


def _set_xdg(enabled: bool) -> bool:
    path = _desktop_file()
    if not enabled:
        path.unlink(missing_ok=True)
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    exec_line = " ".join(shlex.quote(part) for part in launch_command())
    content = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            f"Name={APP_NAME}",
            "Comment=Focus timer and productivity tracker",
            f"Exec={exec_line}",
            f"Path={project_root()}",
            f"Icon={asset_path('focus-exe.svg')}",
            "Terminal=false",
            "X-GNOME-Autostart-enabled=true",
            "X-KDE-autostart-after=panel",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
    return True


def _set_windows(enabled: bool) -> bool:
    import subprocess
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(launch_command()))
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass
    return True
