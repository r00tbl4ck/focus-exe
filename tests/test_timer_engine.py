import time

from PySide6.QtCore import QEventLoop, QTimer

from focus_exe.core.models import Durations, Phase, SessionStatus, TimerState
from focus_exe.core.timer_engine import TimerEngine

D = Durations(focus=60, short_break=30, long_break=45, sessions_before_long=2)


def test_engine_records_and_auto_starts(qapp, clock):
    eng = TimerEngine(D, clock=clock)
    eng.auto_start_breaks = True
    eng.task_name = "Write tests"
    records, finished = [], []
    eng.session_recorded.connect(records.append)
    eng.phase_finished.connect(finished.append)
    eng.start()
    clock.advance(61)
    eng.poll()
    assert records[0].status is SessionStatus.COMPLETED
    assert records[0].task_name == "Write tests"
    assert finished[0].auto_started is True
    assert eng.phase is Phase.SHORT_BREAK and eng.state is TimerState.RUNNING
    clock.advance(31)
    eng.poll()
    assert eng.phase is Phase.FOCUS and eng.state is TimerState.IDLE  # auto_start_focus is off
    assert records[1].task_name == ""  # breaks carry no task
    eng.auto_start_focus = True
    eng.start()
    clock.advance(61)
    eng.poll()
    assert eng.phase is Phase.LONG_BREAK
    clock.advance(46)
    eng.poll()
    assert eng.phase is Phase.FOCUS and eng.state is TimerState.RUNNING


def test_engine_signals_on_pause_resume(qapp, clock):
    eng = TimerEngine(D, clock=clock)
    states = []
    eng.state_changed.connect(states.append)
    eng.start()
    eng.pause()
    eng.resume()
    eng.reset()
    assert states == [TimerState.RUNNING, TimerState.PAUSED, TimerState.RUNNING, TimerState.IDLE]


def test_set_phase_only_when_idle(qapp, clock):
    eng = TimerEngine(D, clock=clock)
    eng.set_phase(Phase.LONG_BREAK)
    assert eng.phase is Phase.LONG_BREAK and eng.remaining() == 45
    eng.start()
    eng.set_phase(Phase.FOCUS)
    assert eng.phase is Phase.LONG_BREAK


def test_deadline_timer_completes_with_real_clock(qapp):
    """With the display tick slowed down, the deadline timer must still end the session on time."""
    eng = TimerEngine(Durations(focus=1, short_break=1, long_break=1, sessions_before_long=4))
    eng.set_hidden(True)  # 1 s display tick
    eng._tick.setInterval(60_000)  # effectively disable ticks; rely on the deadline timer
    finished = []
    loop = QEventLoop()
    eng.phase_finished.connect(lambda tr: (finished.append(time.monotonic()), loop.quit()))
    QTimer.singleShot(5000, loop.quit)
    t0 = time.monotonic()
    eng.start()
    loop.exec()
    assert finished, "session did not complete"
    assert 0.95 <= finished[0] - t0 < 1.5


def test_shutdown_returns_interrupted_focus(qapp, clock):
    eng = TimerEngine(Durations(focus=600, short_break=60, long_break=60, sessions_before_long=4), clock=clock)
    eng.start()
    clock.advance(59)
    assert eng.interrupt_for_shutdown() is None  # under a minute: not worth recording
    eng.start()
    clock.advance(90)
    rec = eng.interrupt_for_shutdown()
    assert rec.status is SessionStatus.INTERRUPTED and rec.actual_seconds == 90
