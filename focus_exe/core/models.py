"""Plain data types shared across the application."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Phase(StrEnum):
    FOCUS = "focus"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"

    @property
    def label(self) -> str:
        return {
            Phase.FOCUS: "Focus",
            Phase.SHORT_BREAK: "Short Break",
            Phase.LONG_BREAK: "Long Break",
        }[self]

    @property
    def is_break(self) -> bool:
        return self is not Phase.FOCUS


class TimerState(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"


class SessionStatus(StrEnum):
    COMPLETED = "completed"
    SKIPPED = "skipped"
    INTERRUPTED = "interrupted"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True, slots=True)
class Durations:
    """Phase lengths in seconds plus the long-break cadence."""

    focus: int = 25 * 60
    short_break: int = 5 * 60
    long_break: int = 15 * 60
    sessions_before_long: int = 4

    def for_phase(self, phase: Phase) -> int:
        return {
            Phase.FOCUS: self.focus,
            Phase.SHORT_BREAK: self.short_break,
            Phase.LONG_BREAK: self.long_break,
        }[phase]


@dataclass(slots=True)
class SessionRecord:
    """A finished (completed, skipped or interrupted) session, ready to be stored."""

    phase: Phase
    status: SessionStatus
    planned_seconds: int
    actual_seconds: int
    started_at: datetime
    ended_at: datetime
    pause_count: int = 0
    task_name: str = ""
    description: str = ""
    id: int | None = None

    @property
    def date(self) -> str:
        return self.started_at.date().isoformat()


@dataclass(slots=True)
class Transition:
    """Result of a phase ending: what was recorded and what comes next."""

    finished_phase: Phase
    next_phase: Phase
    record: SessionRecord | None
    completed: bool
    auto_started: bool = False


@dataclass(slots=True)
class StatsSummary:
    total_focus_seconds: int = 0
    total_sessions: int = 0
    average_session_seconds: float = 0.0
    today_focus_seconds: int = 0
    today_sessions: int = 0
    week_focus_seconds: int = 0
    month_focus_seconds: int = 0
    current_streak: int = 0
    longest_streak: int = 0
    goal_days_met: int = 0
    best_day_seconds: int = 0
    extra: dict = field(default_factory=dict)
