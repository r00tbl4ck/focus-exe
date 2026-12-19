from datetime import datetime, timedelta

from focus_exe.core.achievements import ACHIEVEMENTS, AchievementService
from focus_exe.core.models import Phase, SessionRecord, SessionStatus
from focus_exe.core.statistics import StatisticsService


def test_ids_unique():
    ids = [a.id for a in ACHIEVEMENTS]
    assert len(ids) == len(set(ids))


def test_first_session_unlocks_and_only_once(db):
    service = AchievementService(db, StatisticsService(db).summary)
    assert service.evaluate() == []
    start = datetime(2026, 3, 7, 6, 30)  # a Saturday, before 7:00
    db.add_session(SessionRecord(Phase.FOCUS, SessionStatus.COMPLETED, 1500, 1500, start, start + timedelta(minutes=25)), 0)
    unlocked = {a.id for a in service.evaluate()}
    assert {"first_focus", "early_bird", "weekend", "unbroken"} <= unlocked
    assert "sessions_10" not in unlocked
    assert service.evaluate() == []


def test_progress_reported_for_locked(db):
    service = AchievementService(db, StatisticsService(db).summary)
    status = {a.id: (when, progress) for a, when, progress in service.status()}
    assert status["sessions_10"] == (None, (0, 10))
