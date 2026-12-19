"""User preferences: schema, defaults and validation.

Settings are stored as individual key/value rows in SQLite (see ``Database``) so that
new options can be added without migrations. Every value read from disk is validated
and clamped, so a hand-edited or corrupted value can never crash the application.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, fields
from typing import Any

from focus_exe.core.models import Durations

ACCENT_PRESETS: dict[str, str] = {
    "Violet": "#8b5cf6",
    "Indigo": "#6366f1",
    "Sky": "#0ea5e9",
    "Teal": "#14b8a6",
    "Emerald": "#10b981",
    "Amber": "#f59e0b",
    "Coral": "#f97362",
    "Rose": "#f43f5e",
    "Pink": "#ec4899",
}

SOUND_CHOICES = ("chime", "bell", "digital", "soft")
THEMES = ("dark", "light")
DISPLAY_BACKENDS = ("auto", "native")

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True, slots=True)
class _Range:
    low: int
    high: int


# Inclusive limits for integer settings.
INT_LIMITS: dict[str, _Range] = {
    "focus_minutes": _Range(1, 180),
    "short_break_minutes": _Range(1, 60),
    "long_break_minutes": _Range(1, 120),
    "sessions_before_long_break": _Range(1, 12),
    "daily_goal_minutes": _Range(0, 1440),
    "sound_volume": _Range(0, 100),
    "idle_threshold_minutes": _Range(1, 60),
}


@dataclass(slots=True)
class Settings:
    # Timer
    focus_minutes: int = 25
    short_break_minutes: int = 5
    long_break_minutes: int = 15
    sessions_before_long_break: int = 4
    auto_start_breaks: bool = False
    auto_start_focus: bool = False
    daily_goal_minutes: int = 120
    # Appearance
    theme: str = "dark"
    accent_color: str = "#8b5cf6"
    show_motivation: bool = True
    # Sound & notifications
    sound_enabled: bool = True
    sound_name: str = "chime"
    sound_volume: int = 70
    notifications_enabled: bool = True
    # Window & system
    always_on_top: bool = False
    minimize_to_tray: bool = True
    start_minimized: bool = False
    launch_at_login: bool = False
    display_backend: str = "auto"
    # Idle detection
    idle_detection: bool = False
    idle_threshold_minutes: int = 5
    idle_auto_resume: bool = False

    # ----------------------------------------------------------------- helpers
    def durations(self) -> Durations:
        return Durations(
            focus=self.focus_minutes * 60,
            short_break=self.short_break_minutes * 60,
            long_break=self.long_break_minutes * 60,
            sessions_before_long=self.sessions_before_long_break,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def field_names(cls) -> list[str]:
        return [f.name for f in fields(cls)]

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Settings":
        """Build validated settings; unknown keys are ignored, bad values fall back to defaults."""
        settings = cls()
        for name in cls.field_names():
            if name in raw:
                setattr(settings, name, validate_value(name, raw[name]))
        return settings

    def copy_with(self, **changes: Any) -> "Settings":
        data = self.to_dict()
        for key, value in changes.items():
            if key not in data:
                raise KeyError(f"Unknown setting: {key}")
            data[key] = validate_value(key, value)
        return Settings(**data)


_DEFAULTS = Settings()


def validate_value(name: str, value: Any) -> Any:
    """Return a safe value for ``name``; invalid input yields the default."""
    default = getattr(_DEFAULTS, name)
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return default
    if isinstance(default, int):
        try:
            number = int(value)
        except (TypeError, ValueError):
            return default
        limits = INT_LIMITS.get(name)
        if limits:
            number = max(limits.low, min(limits.high, number))
        return number
    if name == "accent_color":
        if isinstance(value, str) and _HEX_RE.match(value.strip()):
            return value.strip().lower()
        return default
    if name == "sound_name":
        return value if value in SOUND_CHOICES else default
    if name == "theme":
        return value if value in THEMES else default
    if name == "display_backend":
        return value if value in DISPLAY_BACKENDS else default
    return value if isinstance(value, type(default)) else default
