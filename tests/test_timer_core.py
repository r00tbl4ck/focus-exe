from datetime import timedelta

import pytest

from focus_exe.core.models import Durations, Phase, SessionStatus, TimerState
from focus_exe.core.timer_core import TimerCore

D = Durations(focus=1500, short_break=300, long_break=900, sessions_before_long=4)


@pytest.fixture
def core(clock):
    return TimerCore(D, clock=clock, wall_clock=clock.wall)


def run_out(core, clock):
    core.start()
    clock.advance(core.remaining())
    return core.check()


def test_initial_state(core):
    assert core.phase is Phase.FOCUS
    assert core.state is TimerState.IDLE
    assert core.remaining() == 1500
    assert core.progress() == 0


def test_countdown_follows_clock_not_polling(core, clock):
    core.start()
    for step in (0.3, 7.1, 0.05, 61.0, 120.55):  # irregular, late polling
        clock.advance(step)
        assert core.check() is None
    assert core.remaining() == pytest.approx(1500 - 189.0)


def test_start_is_idempotent_while_running(core, clock):
    assert core.start() is True
    clock.advance(10)
    assert core.start() is False  # a second "timer" can never be started
    assert core.elapsed() == pytest.approx(10)


def test_pause_and_resume(core, clock):
    core.start()
    clock.advance(100)
    assert core.pause() is True
    assert core.state is TimerState.PAUSED
    clock.advance(500)  # paused time is not counted
    assert core.elapsed() == pytest.approx(100)
    assert core.resume() is True
    clock.advance(50)
    assert core.elapsed() == pytest.approx(150)
    assert core.pause_count == 1


def test_toggle(core, clock):
    assert core.toggle() is TimerState.RUNNING
    assert core.toggle() is TimerState.PAUSED
    assert core.toggle() is TimerState.RUNNING


def test_pause_resume_invalid_states(core):
    assert core.pause() is False
    assert core.resume() is False


def test_completion_records_session(core, clock):
    core.start()
    clock.advance(1499.9)
    assert core.check() is None
    clock.advance(0.2)
    tr = core.check()
    assert tr is not None and tr.completed
    assert tr.finished_phase is Phase.FOCUS and tr.next_phase is Phase.SHORT_BREAK
    rec = tr.record
    assert rec.status is SessionStatus.COMPLETED
    assert rec.actual_seconds == 1500
    assert core.state is TimerState.IDLE
    assert core.phase is Phase.SHORT_BREAK
    assert core.remaining() == 300


def test_check_only_completes_once(core, clock):
    core.start()
    clock.advance(2000)
    assert core.check() is not None
    assert core.check() is None


def test_full_cycle_transitions(core, clock):
    phases = []
    for _ in range(8):
        tr = run_out(core, clock)
        phases.append(tr.next_phase)
    assert phases == [
        Phase.SHORT_BREAK, Phase.FOCUS,
        Phase.SHORT_BREAK, Phase.FOCUS,
        Phase.SHORT_BREAK, Phase.FOCUS,
        Phase.LONG_BREAK, Phase.FOCUS,
    ]
    assert core.cycle_position == 0
    assert core.completed_focus_total == 4


def test_overshoot_after_suspend_uses_deadline_as_end_time(core, clock):
    core.start()
    start = clock.wall()
    clock.advance(4000)  # e.g. laptop was suspended past the deadline
    tr = core.check()
    assert tr.record.ended_at == start + timedelta(seconds=1500)
    assert tr.record.actual_seconds == 1500


def test_skip_focus_goes_to_short_break_without_progress(core, clock):
    core.cycle_position = 3  # next completion would earn a long break
    core.start()
    clock.advance(200)
    tr = core.skip()
    assert tr.next_phase is Phase.SHORT_BREAK
    assert tr.record.status is SessionStatus.SKIPPED
    assert tr.record.actual_seconds == 200
    assert core.cycle_position == 3
    assert core.state is TimerState.IDLE


def test_skip_without_start_records_nothing(core):
    tr = core.skip()
    assert tr.record is None
    assert core.phase is Phase.SHORT_BREAK
    tr = core.skip()
    assert core.phase is Phase.FOCUS


def test_skip_long_break_resets_cycle(core, clock):
    for _ in range(7):
        run_out(core, clock)
    assert core.phase is Phase.LONG_BREAK
    core.skip()
    assert core.phase is Phase.FOCUS and core.cycle_position == 0


def test_reset_short_session_not_recorded(core, clock):
    core.start()
    clock.advance(30)
    assert core.reset() is None
    assert core.state is TimerState.IDLE and core.remaining() == 1500


def test_reset_long_session_recorded_as_interrupted(core, clock):
    core.start()
    clock.advance(600)
    rec = core.reset()
    assert rec.status is SessionStatus.INTERRUPTED
    assert rec.actual_seconds == 600
    assert core.phase is Phase.FOCUS


def test_reset_break_not_recorded(core, clock):
    run_out(core, clock)
    core.start()
    clock.advance(200)
    assert core.reset() is None


def test_idle_rewind(core, clock):
    core.start()
    clock.advance(900)
    core.pause(rewind_seconds=300)
    assert core.elapsed() == pytest.approx(600)
    # rewind cannot go below the time banked before this segment
    core.resume()
    clock.advance(10)
    core.pause(rewind_seconds=999)
    assert core.elapsed() == pytest.approx(600)


def test_set_durations_idle_applies_now(core):
    core.set_durations(Durations(focus=600, short_break=60, long_break=120, sessions_before_long=2))
    assert core.remaining() == 600


def test_set_durations_running_applies_next_session(core, clock):
    core.start()
    clock.advance(10)
    core.set_durations(Durations(focus=600, short_break=60, long_break=120, sessions_before_long=2))
    assert core.planned == 1500
    clock.advance(1490)
    tr = core.check()
    assert tr.next_phase is Phase.SHORT_BREAK
    assert core.remaining() == 60


def test_snapshot_restore_roundtrip(core, clock):
    core.start()
    clock.advance(321)
    core.cycle_position = 2
    snap = core.snapshot()
    other = TimerCore(D, clock=clock, wall_clock=clock.wall)
    other.restore(snap)
    assert other.state is TimerState.PAUSED
    assert other.elapsed() == pytest.approx(321)
    assert other.cycle_position == 2
    rec = other.record_from_snapshot(snap)
    assert rec.status is SessionStatus.INTERRUPTED and rec.actual_seconds == 321


def test_format_clock():
    from focus_exe.core.statistics import format_clock

    assert format_clock(1500) == "25:00"
    assert format_clock(59.2) == "01:00"
    assert format_clock(0) == "00:00"
    assert format_clock(3725) == "1:02:05"
