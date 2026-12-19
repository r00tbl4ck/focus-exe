import json
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from focus_exe.core.models import Phase, SessionRecord, SessionStatus
from focus_exe.data.database import Database, DatabaseError, HistoryFilter


def rec(start: datetime, phase=Phase.FOCUS, status=SessionStatus.COMPLETED, secs=1500, task="", desc=""):
    return SessionRecord(phase, status, 1500, secs, start, start + timedelta(seconds=secs), 0, task, desc)


T0 = datetime(2026, 3, 2, 9, 0, 0)


def test_add_and_read_session(db):
    sid = db.add_session(rec(T0, task="Write report", desc="Intro"), goal_minutes=120)
    assert sid > 0
    rows = db.history()
    assert len(rows) == 1
    r = rows[0]
    assert (r.task_name, r.description, r.actual_seconds, r.status) == ("Write report", "Intro", 1500, SessionStatus.COMPLETED)
    assert r.started_at == T0


def test_daily_stats_only_count_completed_focus(db):
    db.add_session(rec(T0), 100)
    db.add_session(rec(T0 + timedelta(hours=1), status=SessionStatus.SKIPPED, secs=300), 100)
    db.add_session(rec(T0 + timedelta(hours=2), phase=Phase.SHORT_BREAK, secs=300), 100)
    stats = db.daily_stats()["2026-03-02"]
    assert stats == (1500, 1, 100)


def test_history_filters(db):
    db.add_session(rec(T0, task="Alpha"))
    db.add_session(rec(T0 + timedelta(days=1), task="Beta", desc="100% done_now"))
    db.add_session(rec(T0 + timedelta(days=2), phase=Phase.SHORT_BREAK))
    db.add_session(rec(T0 + timedelta(days=3), status=SessionStatus.INTERRUPTED, task="Alpha"))
    assert len(db.history()) == 4
    assert [r.task_name for r in db.history(HistoryFilter(search="alp"))] == ["Alpha", "Alpha"]
    assert len(db.history(HistoryFilter(search="100%"))) == 1  # LIKE wildcards are escaped
    assert len(db.history(HistoryFilter(search="_"))) == 1
    assert len(db.history(HistoryFilter(kind="short_break"))) == 1
    assert len(db.history(HistoryFilter(status="interrupted"))) == 1
    f = HistoryFilter(date_from=date(2026, 3, 3), date_to=date(2026, 3, 4))
    assert len(db.history(f)) == 2
    # newest first
    assert db.history()[0].started_at > db.history()[-1].started_at


def test_settings_roundtrip(db):
    db.save_settings({"focus_minutes": 50, "accent_color": "#ff0000", "sound_enabled": False})
    assert db.load_settings() == {"focus_minutes": 50, "accent_color": "#ff0000", "sound_enabled": False}
    db.save_settings({"focus_minutes": 45})
    assert db.load_settings()["focus_minutes"] == 45


def test_achievements_unlock_once(db):
    assert db.unlock_achievement("first_focus") is True
    assert db.unlock_achievement("first_focus") is False
    assert "first_focus" in db.unlocked_achievements()


def test_app_state(db):
    db.set_state("snap", {"a": 1})
    assert db.get_state("snap") == {"a": 1}
    db.set_state("snap", None)
    assert db.get_state("snap", "missing") == "missing"


def test_recent_task_names(db):
    db.add_session(rec(T0, task="Old"))
    db.add_session(rec(T0 + timedelta(hours=1), task="New"))
    db.add_session(rec(T0 + timedelta(hours=2), task="Old"))
    assert db.recent_task_names() == ["Old", "New"]


def test_data_survives_reopen(tmp_path):
    path = tmp_path / "persist.db"
    d1 = Database(path)
    d1.add_session(rec(T0))
    d1.close()
    d2 = Database(path)
    assert len(d2.history()) == 1
    d2.close()


def test_corrupt_database_is_moved_aside(tmp_path):
    path = tmp_path / "broken.db"
    path.write_bytes(b"this is not a sqlite database" * 100)
    d = Database(path)
    assert d.recovered_from is not None and d.recovered_from.exists()
    d.add_session(rec(T0))
    assert len(d.history()) == 1
    d.close()


def test_failed_write_is_journaled_and_replayed(tmp_path):
    path, journal = tmp_path / "j.db", tmp_path / "pending.json"
    d = Database(path, journal)
    d._conn.close()  # simulate an unusable connection
    with pytest.raises(DatabaseError):
        d.add_session(rec(T0, task="Precious"), 90)
    entries = json.loads(journal.read_text())
    assert entries[0]["task_name"] == "Precious"
    d2 = Database(path, journal)
    assert d2.replay_journal() == 1
    assert not journal.exists()
    assert d2.history()[0].task_name == "Precious"
    assert d2.daily_stats()["2026-03-02"][2] == 90
    d2.close()


def test_schema_constraints_reject_bad_data(db):
    with pytest.raises(DatabaseError):
        with db._transaction() as conn:
            conn.execute(
                "INSERT INTO sessions (kind, status, planned_seconds, actual_seconds, started_at, ended_at, day) "
                "VALUES ('nap', 'completed', 1, 1, 'x', 'x', 'x')"
            )
    assert db.history() == []


def test_wal_mode(db):
    assert db._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert isinstance(db._conn, sqlite3.Connection)
