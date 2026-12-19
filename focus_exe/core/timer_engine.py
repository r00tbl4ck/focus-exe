"""Qt wrapper around :class:`TimerCore`.

Two timers drive the engine:

* a *deadline* single-shot timer armed for the exact moment the session ends, so a
  session completes on time even if nothing else is happening, and
* a *display* tick whose interval is lowered while the window is hidden, so the
  application does no needless work in the background.

Both only ever *ask* the core whether the session is over; the core's clock is the
single source of truth. There is exactly one engine per application, which in turn is
guarded by a single-instance lock, so two timers can never run at the same time.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from focus_exe.core.models import Durations, Phase, SessionRecord, TimerState, Transition
from focus_exe.core.timer_core import Clock, TimerCore, default_clock

VISIBLE_TICK_MS = 100
HIDDEN_TICK_MS = 1000


class TimerEngine(QObject):
    tick = Signal(float, float)  # remaining seconds, planned seconds
    state_changed = Signal(object)  # TimerState
    phase_changed = Signal(object)  # Phase
    session_recorded = Signal(object)  # SessionRecord
    phase_finished = Signal(object)  # Transition

    def __init__(self, durations: Durations | None = None, clock: Clock = default_clock, parent=None):
        super().__init__(parent)
        self.core = TimerCore(durations, clock=clock)
        self.auto_start_breaks = False
        self.auto_start_focus = False
        self.task_name = ""
        self.description = ""

        self._tick = QTimer(self)
        self._tick.setTimerType(Qt.TimerType.PreciseTimer)
        self._tick.setInterval(VISIBLE_TICK_MS)
        self._tick.timeout.connect(self.poll)

        self._deadline = QTimer(self)
        self._deadline.setSingleShot(True)
        self._deadline.setTimerType(Qt.TimerType.PreciseTimer)
        self._deadline.timeout.connect(self.poll)

    # ----------------------------------------------------------------- queries
    @property
    def state(self) -> TimerState:
        return self.core.state

    @property
    def phase(self) -> Phase:
        return self.core.phase

    def remaining(self) -> float:
        return self.core.remaining()

    def progress(self) -> float:
        return self.core.progress()

    # ----------------------------------------------------------------- control
    def start(self) -> None:
        if self.core.start():
            self._after_state_change()

    def pause(self, rewind_seconds: float = 0.0) -> None:
        if self.core.pause(rewind_seconds):
            self._after_state_change()

    def resume(self) -> None:
        if self.core.resume():
            self._after_state_change()

    def toggle(self) -> None:
        if self.core.state is TimerState.RUNNING:
            self.pause()
        else:
            self.start()

    def reset(self) -> None:
        record = self.core.reset()
        if record:
            self._emit_record(record)
        self._after_state_change()

    def skip(self) -> None:
        transition = self.core.skip()
        if transition.record:
            self._emit_record(transition.record)
        self.phase_changed.emit(self.core.phase)
        self.phase_finished.emit(transition)
        self._maybe_auto_start(transition)
        self._after_state_change()

    def set_phase(self, phase: Phase) -> None:
        if self.core.state is not TimerState.IDLE or phase is self.core.phase:
            return
        self.core.set_phase(phase)
        self.phase_changed.emit(phase)
        self._after_state_change()

    def set_durations(self, durations: Durations) -> None:
        self.core.set_durations(durations)
        self._emit_tick()

    def set_hidden(self, hidden: bool) -> None:
        """Lower the display refresh rate while no window is visible."""
        self._tick.setInterval(HIDDEN_TICK_MS if hidden else VISIBLE_TICK_MS)

    def interrupt_for_shutdown(self) -> SessionRecord | None:
        """Called on quit: returns the in-progress focus session as interrupted, if any."""
        self._tick.stop()
        self._deadline.stop()
        return self.core.reset()

    def restore(self, snapshot: dict) -> None:
        self.core.restore(snapshot, paused=True)
        self.phase_changed.emit(self.core.phase)
        self._after_state_change()

    # ---------------------------------------------------------------- internal
    def poll(self) -> None:
        transition = self.core.check()
        if transition is None:
            self._emit_tick()
            if self.core.is_running:
                self._arm_deadline()
            return
        self._complete(transition)

    def _complete(self, transition: Transition) -> None:
        if transition.record:
            self._emit_record(transition.record)
        self.phase_changed.emit(self.core.phase)
        self._maybe_auto_start(transition)
        self.phase_finished.emit(transition)
        self._after_state_change()

    def _maybe_auto_start(self, transition: Transition) -> None:
        if not transition.completed:
            return
        nxt = transition.next_phase
        if (nxt.is_break and self.auto_start_breaks) or (nxt is Phase.FOCUS and self.auto_start_focus):
            self.core.start()
            transition.auto_started = True

    def _emit_record(self, record: SessionRecord) -> None:
        if record.phase is Phase.FOCUS:
            record.task_name = self.task_name
            record.description = self.description
        self.session_recorded.emit(record)

    def _after_state_change(self) -> None:
        if self.core.is_running:
            if not self._tick.isActive():
                self._tick.start()
            self._arm_deadline()
        else:
            self._tick.stop()
            self._deadline.stop()
        self.state_changed.emit(self.core.state)
        self._emit_tick()

    def _arm_deadline(self) -> None:
        remaining_ms = int(self.core.remaining() * 1000) + 5
        # Re-arm only when far off from the current schedule to avoid churn.
        if not self._deadline.isActive() or abs(self._deadline.remainingTime() - remaining_ms) > 250:
            self._deadline.start(max(0, remaining_ms))

    def _emit_tick(self) -> None:
        self.tick.emit(self.core.remaining(), float(self.core.planned))
