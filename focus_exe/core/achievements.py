"""Unlockable badges evaluated from the session history."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from focus_exe.core.models import Phase, SessionRecord, SessionStatus, StatsSummary
from focus_exe.data.database import Database


@dataclass(slots=True)
class AchievementContext:
    focus: list[SessionRecord]  # completed focus sessions
    all_sessions: list[SessionRecord]
    summary: StatsSummary
    daily_goals: dict[str, tuple[int, int, int]]

    @property
    def per_day_seconds(self) -> dict[date, int]:
        per_day: dict[date, int] = defaultdict(int)
        for s in self.focus:
            per_day[s.started_at.date()] += s.actual_seconds
        return per_day


@dataclass(frozen=True, slots=True)
class Achievement:
    id: str
    title: str
    description: str
    icon: str
    check: Callable[[AchievementContext], bool]
    # Optional progress (current, target) for locked badges.
    progress: Callable[[AchievementContext], tuple[float, float]] | None = None


def _sessions(n: int):
    return (lambda c: c.summary.total_sessions >= n, lambda c: (min(c.summary.total_sessions, n), n))


def _hours_total(h: int):
    return (
        lambda c: c.summary.total_focus_seconds >= h * 3600,
        lambda c: (min(c.summary.total_focus_seconds / 3600, h), h),
    )


def _streak(n: int):
    return (lambda c: c.summary.longest_streak >= n, lambda c: (min(c.summary.longest_streak, n), n))


def _day_hours(h: float):
    return (
        lambda c: c.summary.best_day_seconds >= h * 3600,
        lambda c: (min(c.summary.best_day_seconds / 3600, h), h),
    )


def _goal_days(n: int):
    return (lambda c: c.summary.goal_days_met >= n, lambda c: (min(c.summary.goal_days_met, n), n))


def _weekend(c: AchievementContext) -> bool:
    return any(s.started_at.weekday() >= 5 for s in c.focus)


def _early(c: AchievementContext) -> bool:
    return any(s.started_at.hour < 7 for s in c.focus)


def _night(c: AchievementContext) -> bool:
    return any(s.ended_at.hour >= 22 or s.ended_at.hour < 4 for s in c.focus)


def _unbroken(c: AchievementContext) -> bool:
    return any(s.pause_count == 0 and s.actual_seconds >= 25 * 60 for s in c.focus)


def _long_break(c: AchievementContext) -> bool:
    return any(
        s.phase is Phase.LONG_BREAK and s.status is SessionStatus.COMPLETED for s in c.all_sessions
    )


def _marathon(c: AchievementContext) -> bool:
    return any(s.actual_seconds >= 60 * 60 for s in c.focus)


def _named_tasks(c: AchievementContext) -> bool:
    return len({s.task_name.strip().lower() for s in c.focus if s.task_name.strip()}) >= 5


def _named_progress(c: AchievementContext) -> tuple[float, float]:
    return min(len({s.task_name.strip().lower() for s in c.focus if s.task_name.strip()}), 5), 5


ACHIEVEMENTS: list[Achievement] = [
    Achievement("first_focus", "First Step", "Complete your first focus session.", "spark", *_sessions(1)),
    Achievement("sessions_10", "Getting Into It", "Complete 10 focus sessions.", "target", *_sessions(10)),
    Achievement("sessions_50", "Habit Builder", "Complete 50 focus sessions.", "layers", *_sessions(50)),
    Achievement("sessions_100", "Centurion", "Complete 100 focus sessions.", "crown", *_sessions(100)),
    Achievement("sessions_500", "Unstoppable", "Complete 500 focus sessions.", "rocket", *_sessions(500)),
    Achievement("hours_10", "Ten Hour Club", "Focus for 10 hours in total.", "clock", *_hours_total(10)),
    Achievement("hours_100", "Deep Diver", "Focus for 100 hours in total.", "anchor", *_hours_total(100)),
    Achievement("day_2h", "Power Hours", "Focus for 2 hours in a single day.", "bolt", *_day_hours(2)),
    Achievement("day_4h", "Deep Work Day", "Focus for 4 hours in a single day.", "flame", *_day_hours(4)),
    Achievement("streak_3", "On a Roll", "Reach a 3-day streak.", "trend", *_streak(3)),
    Achievement("streak_7", "Full Week", "Reach a 7-day streak.", "calendar", *_streak(7)),
    Achievement("streak_30", "Iron Discipline", "Reach a 30-day streak.", "shield", *_streak(30)),
    Achievement("goal_1", "Goal Getter", "Meet your daily focus goal.", "flag", *_goal_days(1)),
    Achievement("goal_10", "Consistent Achiever", "Meet your daily goal on 10 days.", "medal", *_goal_days(10)),
    Achievement("unbroken", "Unbroken", "Finish a 25+ minute session without pausing.", "lock", _unbroken),
    Achievement("marathon", "Marathoner", "Complete a single focus session of 60+ minutes.", "mountain", _marathon),
    Achievement("cycle", "Full Cycle", "Complete a long break after a full set of sessions.", "repeat", _long_break),
    Achievement("early_bird", "Early Bird", "Start a focus session before 7:00.", "sunrise", _early),
    Achievement("night_owl", "Night Owl", "Finish a focus session after 22:00.", "moon", _night),
    Achievement("weekend", "Weekend Warrior", "Complete a focus session on a weekend.", "coffee", _weekend),
    Achievement("variety", "Multitasker", "Complete sessions on 5 different named tasks.", "grid", _named_tasks, _named_progress),
]

BY_ID = {a.id: a for a in ACHIEVEMENTS}


class AchievementService:
    def __init__(self, db: Database, summary_provider: Callable[[], StatsSummary]) -> None:
        self.db = db
        self._summary = summary_provider

    def context(self) -> AchievementContext:
        return AchievementContext(
            focus=self.db.completed_focus_sessions(),
            all_sessions=self.db.history(),
            summary=self._summary(),
            daily_goals=self.db.daily_stats(),
        )

    def evaluate(self, now: datetime | None = None) -> list[Achievement]:
        """Unlock newly earned achievements and return them."""
        ctx = self.context()
        unlocked = self.db.unlocked_achievements()
        newly = []
        for achievement in ACHIEVEMENTS:
            if achievement.id in unlocked:
                continue
            try:
                earned = achievement.check(ctx)
            except Exception:  # a buggy rule must never break session saving
                earned = False
            if earned and self.db.unlock_achievement(achievement.id, now):
                newly.append(achievement)
        return newly

    def status(self) -> list[tuple[Achievement, datetime | None, tuple[float, float] | None]]:
        ctx = self.context()
        unlocked = self.db.unlocked_achievements()
        result = []
        for a in ACHIEVEMENTS:
            progress = None
            if a.progress and a.id not in unlocked:
                try:
                    progress = a.progress(ctx)
                except Exception:
                    progress = None
            result.append((a, unlocked.get(a.id), progress))
        return result
