"""Productivity statistics computed from stored sessions.

Only *completed focus* sessions count towards focus time, session counts, goals and
streaks; skipped or interrupted sessions remain visible in the history.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from focus_exe.core.models import SessionRecord, StatsSummary
from focus_exe.data.database import Database


@dataclass(slots=True)
class SeriesPoint:
    label: str
    value: float  # minutes
    key: str  # ISO day / week start / month


def compute_streaks(active_days: set[date], today: date) -> tuple[int, int]:
    """Return ``(current, longest)`` streaks of consecutive active days.

    The current streak stays alive through *today* until midnight: if nothing has been
    completed yet today, it counts back from yesterday.
    """
    if not active_days:
        return 0, 0
    longest = run = 0
    previous: date | None = None
    for day in sorted(active_days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    cursor = today if today in active_days else today - timedelta(days=1)
    current = 0
    while cursor in active_days:
        current += 1
        cursor -= timedelta(days=1)
    return current, longest


class StatisticsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def _daily_seconds(self, sessions: list[SessionRecord]) -> dict[date, int]:
        per_day: dict[date, int] = defaultdict(int)
        for s in sessions:
            per_day[s.started_at.date()] += s.actual_seconds
        return per_day

    def summary(self, today: date | None = None) -> StatsSummary:
        today = today or date.today()
        sessions = self.db.completed_focus_sessions()
        per_day = self._daily_seconds(sessions)
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        current, longest = compute_streaks(set(per_day), today)

        goal_days = 0
        for seconds, _count, goal in self.db.daily_stats().values():
            if goal > 0 and seconds >= goal * 60:
                goal_days += 1

        total = sum(s.actual_seconds for s in sessions)
        today_sessions = sum(1 for s in sessions if s.started_at.date() == today)
        return StatsSummary(
            total_focus_seconds=total,
            total_sessions=len(sessions),
            average_session_seconds=(total / len(sessions)) if sessions else 0.0,
            today_focus_seconds=per_day.get(today, 0),
            today_sessions=today_sessions,
            week_focus_seconds=sum(v for d, v in per_day.items() if week_start <= d <= today),
            month_focus_seconds=sum(v for d, v in per_day.items() if month_start <= d <= today),
            current_streak=current,
            longest_streak=longest,
            goal_days_met=goal_days,
            best_day_seconds=max(per_day.values(), default=0),
        )

    def today_focus_seconds(self, today: date | None = None) -> int:
        today = today or date.today()
        stats = self.db.daily_stats().get(today.isoformat())
        return stats[0] if stats else 0

    def daily_series(self, days: int = 14, today: date | None = None) -> list[SeriesPoint]:
        today = today or date.today()
        per_day = self._daily_seconds(self.db.completed_focus_sessions())
        points = []
        for offset in range(days - 1, -1, -1):
            d = today - timedelta(days=offset)
            label = "Today" if offset == 0 else d.strftime("%a %d") if days <= 14 else d.strftime("%d")
            points.append(SeriesPoint(label, per_day.get(d, 0) / 60, d.isoformat()))
        return points

    def weekly_series(self, weeks: int = 12, today: date | None = None) -> list[SeriesPoint]:
        today = today or date.today()
        per_day = self._daily_seconds(self.db.completed_focus_sessions())
        this_week = today - timedelta(days=today.weekday())
        points = []
        for offset in range(weeks - 1, -1, -1):
            start = this_week - timedelta(weeks=offset)
            total = sum(per_day.get(start + timedelta(days=i), 0) for i in range(7))
            label = "This wk" if offset == 0 else start.strftime("%d %b")
            points.append(SeriesPoint(label, total / 60, start.isoformat()))
        return points

    def monthly_series(self, months: int = 12, today: date | None = None) -> list[SeriesPoint]:
        today = today or date.today()
        per_month: dict[tuple[int, int], int] = defaultdict(int)
        for s in self.db.completed_focus_sessions():
            per_month[(s.started_at.year, s.started_at.month)] += s.actual_seconds
        points = []
        year, month = today.year, today.month
        keys = []
        for _ in range(months):
            keys.append((year, month))
            month -= 1
            if month == 0:
                year, month = year - 1, 12
        for y, m in reversed(keys):
            label = datetime(y, m, 1).strftime("%b" if y == today.year else "%b %y")
            points.append(SeriesPoint(label, per_month.get((y, m), 0) / 60, f"{y:04d}-{m:02d}"))
        return points

    def hourly_distribution(self) -> list[SeriesPoint]:
        """Minutes of completed focus by hour of the day the session started."""
        per_hour = [0] * 24
        for s in self.db.completed_focus_sessions():
            per_hour[s.started_at.hour] += s.actual_seconds
        return [SeriesPoint(f"{h:02d}", v / 60, str(h)) for h, v in enumerate(per_hour)]

    def heatmap(self, weeks: int = 18, today: date | None = None) -> list[tuple[date, float]]:
        """Daily minutes for a calendar heatmap, starting on a Monday."""
        today = today or date.today()
        per_day = self._daily_seconds(self.db.completed_focus_sessions())
        start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
        days = (today - start).days + 1
        return [(start + timedelta(days=i), per_day.get(start + timedelta(days=i), 0) / 60) for i in range(days)]

    def top_tasks(self, limit: int = 5) -> list[tuple[str, int, int]]:
        """``[(task, seconds, sessions)]`` for the most-focused tasks."""
        totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for s in self.db.completed_focus_sessions():
            name = s.task_name or "Untitled"
            totals[name][0] += s.actual_seconds
            totals[name][1] += 1
        ranked = sorted(totals.items(), key=lambda kv: kv[1][0], reverse=True)[:limit]
        return [(name, v[0], v[1]) for name, v in ranked]


def format_duration(seconds: float, *, short: bool = False) -> str:
    seconds = int(round(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    if hours and short:
        return f"{hours}h {minutes:02d}m"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes or short:
        return f"{minutes}m"
    return f"{seconds}s"


def format_clock(seconds: float) -> str:
    """``MM:SS`` (or ``H:MM:SS`` for an hour or more); rounds up so 0:00 means done."""
    total = int(seconds + 0.999)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
