"""Platform-aware locations for user data, cache and logs."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from focus_exe import APP_ID, APP_NAME


def data_dir() -> Path:
    """Directory holding the SQLite database and logs.

    ``FOCUS_EXE_DATA_DIR`` overrides the default (useful for portable installs and tests).
    """
    override = os.environ.get("FOCUS_EXE_DATA_DIR")
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(base) / APP_NAME
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(base) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir() -> Path:
    path = data_dir() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    return data_dir() / "focus.db"


def log_path() -> Path:
    return data_dir() / "focus.log"


def pending_sessions_path() -> Path:
    """Fallback journal for sessions that could not be written to the database."""
    return data_dir() / "pending_sessions.json"


def project_root() -> Path:
    """Root of the source checkout (or the bundle directory when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def asset_path(name: str) -> Path:
    return project_root() / "assets" / name
