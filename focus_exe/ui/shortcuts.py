"""Keyboard shortcut definitions (single source for bindings and the help list)."""

from __future__ import annotations

SHORTCUTS: list[tuple[str, str, str]] = [
    ("Space", "Start / pause / resume", "toggle"),
    ("Ctrl+R", "Reset the current session", "reset"),
    ("Ctrl+N", "Skip to the next session", "skip"),
    ("Ctrl+M", "Toggle the mini timer", "mini"),
    ("Ctrl+T", "Toggle always on top", "pin"),
    ("Ctrl+L", "Edit the current task", "task"),
    ("Ctrl+1", "Timer page", "page0"),
    ("Ctrl+2", "Statistics page", "page1"),
    ("Ctrl+3", "History page", "page2"),
    ("Ctrl+4", "Achievements page", "page3"),
    ("Ctrl+5", "Settings page", "page4"),
    ("Ctrl+,", "Settings page", "page4"),
    ("Ctrl+W", "Hide window to the tray", "hide"),
    ("Ctrl+Q", "Quit Focus.exe", "quit"),
    ("F1", "Show keyboard shortcuts", "help"),
]
