from focus_exe.core.models import Phase, SessionStatus, TimerState


def make_controller(qapp, tmp_path, clock):
    from focus_exe.core.controller import AppController
    from focus_exe.core.timer_core import TimerCore
    from focus_exe.data.database import Database

    db = Database(tmp_path / "c.db", tmp_path / "pending.json")
    c = AppController(db)
    c.engine.core = TimerCore(c.settings.durations(), clock=clock, wall_clock=clock.wall)
    c.sounds.enabled = False
    c.notifier.enabled = False
    return c, db


def test_completed_session_is_stored_and_unlocks(qapp, tmp_path, clock, data_dir):
    c, db = make_controller(qapp, tmp_path, clock)
    unlocked = []
    c.achievements_unlocked.connect(unlocked.extend)
    c.set_task("Chapter 2", "draft")
    c.start()
    clock.advance(1500)
    c.engine.poll()
    rows = db.history()
    assert rows[0].task_name == "Chapter 2" and rows[0].status is SessionStatus.COMPLETED
    assert any(a.id == "first_focus" for a in unlocked)
    assert db.daily_stats()["2026-03-02"][0] == 1500
    c.shutdown()


def test_settings_persist_and_apply(qapp, tmp_path, clock, data_dir):
    c, db = make_controller(qapp, tmp_path, clock)
    c.update_settings(focus_minutes=40, auto_start_breaks=True)
    assert c.engine.core.remaining() == 2400
    assert c.engine.auto_start_breaks is True
    assert db.load_settings()["focus_minutes"] == 40
    c.shutdown()


def test_shutdown_records_interrupted_session(qapp, tmp_path, clock, data_dir):
    from focus_exe.data.database import Database

    c, _db = make_controller(qapp, tmp_path, clock)
    c.set_task("Late night", "")
    c.start()
    clock.advance(300)
    c.shutdown()
    db = Database(tmp_path / "c.db")
    rows = db.history()
    assert rows[0].status is SessionStatus.INTERRUPTED and rows[0].actual_seconds == 300
    assert rows[0].task_name == "Late night"
    assert db.get_state("timer_snapshot") is None


def test_crash_snapshot_can_be_resumed(qapp, tmp_path, clock, data_dir):
    c, db = make_controller(qapp, tmp_path, clock)
    c.set_task("Crashy", "")
    c.start()
    clock.advance(400)
    c._save_snapshot()  # heartbeat; then the process "dies" without shutdown()
    snap = db.get_state("timer_snapshot")
    assert snap["task_name"] == "Crashy"

    c2, _ = make_controller(qapp, tmp_path, clock)
    pending = c2.pending_recovery()
    assert pending is not None
    c2.resume_recovered(pending)
    assert c2.engine.state is TimerState.PAUSED
    assert abs(c2.engine.core.elapsed() - 400) < 1
    assert c2.engine.task_name == "Crashy"
    c2.shutdown()


def test_crash_snapshot_can_be_discarded(qapp, tmp_path, clock, data_dir):
    c, db = make_controller(qapp, tmp_path, clock)
    c.start()
    clock.advance(400)
    c._save_snapshot()
    c2, db2 = make_controller(qapp, tmp_path, clock)
    c2.discard_recovered(c2.pending_recovery())
    assert db2.history()[0].status is SessionStatus.INTERRUPTED
    assert c2.pending_recovery() is None
    c2.shutdown()


def test_idle_pause_rewinds_and_resumes(qapp, tmp_path, clock, data_dir):
    c, _db = make_controller(qapp, tmp_path, clock)
    c.update_settings(idle_detection=True, idle_auto_resume=True)
    c.start()
    clock.advance(600)
    c._on_idle_started(300)
    assert c.engine.state is TimerState.PAUSED
    assert abs(c.engine.core.elapsed() - 300) < 1e-6
    c._on_idle_ended()
    assert c.engine.state is TimerState.RUNNING
    c.shutdown()


def test_idle_ignored_during_breaks(qapp, tmp_path, clock, data_dir):
    c, _db = make_controller(qapp, tmp_path, clock)
    c.update_settings(idle_detection=True)
    c.select_phase(Phase.SHORT_BREAK)
    c.start()
    clock.advance(100)
    c._on_idle_started(60)
    assert c.engine.state is TimerState.RUNNING
    c.shutdown()
