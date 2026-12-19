from datetime import date, datetime, timedelta

from focus_exe.core.models import Phase, SessionRecord, SessionStatus
from focus_exe.core.statistics import StatisticsService, compute_streaks, format_duration

TODAY = date(2026, 3, 11)  # a Wednesday


def add(db, day: date, hour=9, secs=1500, status=SessionStatus.COMPLETED, phase=Phase.FOCUS, task="", goal=45):
    start = datetime.combine(day, datetime.min.time()).replace(hour=hour)
    db.add_session(SessionRecord(phase, status, 1500, secs, start, start + timedelta(seconds=secs), 0, task), goal)


def test_streaks():
    d = lambda n: TODAY - timedelta(days=n)  # noqa: E731
    assert compute_streaks(set(), TODAY) == (0, 0)
    assert compute_streaks({d(0), d(1), d(2)}, TODAY) == (3, 3)
    # today not yet active: streak continues from yesterday
    assert compute_streaks({d(1), d(2)}, TODAY) == (2, 2)
    # gap breaks the current streak but longest is remembered
    assert compute_streaks({d(3), d(4), d(5), d(6), d(0)}, TODAY) == (1, 4)
    assert compute_streaks({d(2), d(3)}, TODAY) == (0, 2)


def test_summary(db):
    add(db, TODAY, task="A")
    add(db, TODAY, hour=10, task="A")
    add(db, TODAY - timedelta(days=1), task="B")
    add(db, TODAY - timedelta(days=2))  # Monday of this week
    add(db, TODAY - timedelta(days=3))  # Sunday: previous week, same month
    add(db, TODAY - timedelta(days=20))  # previous month
    add(db, TODAY, hour=11, secs=600, status=SessionStatus.SKIPPED)  # ignored
    add(db, TODAY, hour=12, secs=300, phase=Phase.SHORT_BREAK)  # ignored
    s = StatisticsService(db).summary(TODAY)
    assert s.total_sessions == 6
    assert s.total_focus_seconds == 6 * 1500
    assert s.average_session_seconds == 1500
    assert s.today_focus_seconds == 3000 and s.today_sessions == 2
    assert s.week_focus_seconds == 4 * 1500
    assert s.month_focus_seconds == 5 * 1500
    assert s.current_streak == 4 and s.longest_streak == 4
    assert s.best_day_seconds == 3000
    assert s.goal_days_met == 1  # only today reached the 45-minute goal


def test_series(db):
    add(db, TODAY)
    add(db, TODAY - timedelta(days=8))
    stats = StatisticsService(db)
    daily = stats.daily_series(14, TODAY)
    assert len(daily) == 14 and daily[-1].value == 25 and daily[-1].label == "Today"
    weekly = stats.weekly_series(4, TODAY)
    assert [p.value for p in weekly] == [0, 0, 25, 25]
    monthly = stats.monthly_series(3, TODAY)
    assert [p.key for p in monthly] == ["2026-01", "2026-02", "2026-03"]
    assert monthly[-1].value == 50
    hours = stats.hourly_distribution()
    assert hours[9].value == 50
    heat = stats.heatmap(weeks=2, today=TODAY)
    assert heat[0][0].weekday() == 0 and heat[-1][0] == TODAY


def test_top_tasks(db):
    add(db, TODAY, task="Thesis")
    add(db, TODAY, hour=10, task="Thesis")
    add(db, TODAY, hour=11, task="")
    top = StatisticsService(db).top_tasks()
    assert top[0] == ("Thesis", 3000, 2)
    assert top[1][0] == "Untitled"


def test_format_duration():
    assert format_duration(45) == "45s"
    assert format_duration(1500) == "25m"
    assert format_duration(5400) == "1h 30m"
    assert format_duration(3600, short=True) == "1h 00m"
