"""Pure-Python Pomodoro state machine.

The countdown is derived from a clock reading rather than from counting ticks, so the
timer stays accurate regardless of how often (or how late) the UI polls it: a minimised
window, a busy event loop or a suspended laptop cannot make it drift.

On Linux ``CLOCK_BOOTTIME`` is used because, unlike ``CLOCK_MONOTONIC``, it keeps
counting while the machine is suspended - a 25-minute session that spans a suspend
ends 25 real minutes after it started. On Windows ``time.monotonic`` already includes
sleep time. Neither clock is affected by wall-clock changes (NTP, DST, manual edits).
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Callable

from focus_exe.core.models import (
    Durations,
    Phase,
    SessionRecord,
    SessionStatus,
    TimerState,
    Transition,
)

Clock = Callable[[], float]
WallClock = Callable[[], datetime]

# Partial focus sessions shorter than this are not worth recording on reset/quit.
MIN_RECORDED_SECONDS = 60


def default_clock() -> float:
    boottime = getattr(time, "CLOCK_BOOTTIME", None)
    if boottime is not None:
        try:
            return time.clock_gettime(boottime)
        except OSError:
            pass
    return time.monotonic()


class TimerCore:
    def __init__(
        self,
        durations: Durations | None = None,
        clock: Clock = default_clock,
        wall_clock: WallClock = datetime.now,
    ) -> None:
        self._durations = durations or Durations()
        self._clock = clock
        self._wall = wall_clock
        self.phase = Phase.FOCUS
        self.state = TimerState.IDLE
        self.cycle_position = 0  # completed focus sessions in the current long-break cycle
        self.completed_focus_total = 0
        self.planned = self._durations.for_phase(self.phase)
        self.pause_count = 0
        self._accumulated = 0.0  # elapsed seconds banked before the current running segment
        self._segment_start: float | None = None
        self._started_wall: datetime | None = None

    # ------------------------------------------------------------------ queries
    @property
    def durations(self) -> Durations:
        return self._durations

    def elapsed(self) -> float:
        total = self._accumulated
        if self._segment_start is not None:
            total += max(0.0, self._clock() - self._segment_start)
        return min(total, float(self.planned))

    def raw_elapsed(self) -> float:
        """Elapsed time without clamping to the planned duration (used for overshoot)."""
        total = self._accumulated
        if self._segment_start is not None:
            total += max(0.0, self._clock() - self._segment_start)
        return total

    def remaining(self) -> float:
        return max(0.0, self.planned - self.elapsed())

    def progress(self) -> float:
        if self.planned <= 0:
            return 1.0
        return self.elapsed() / self.planned

    @property
    def is_running(self) -> bool:
        return self.state is TimerState.RUNNING

    @property
    def has_started(self) -> bool:
        return self._started_wall is not None

    @property
    def started_at(self) -> datetime | None:
        return self._started_wall

    def upcoming_phase_after_focus(self) -> Phase:
        if self.cycle_position + 1 >= self._durations.sessions_before_long:
            return Phase.LONG_BREAK
        return Phase.SHORT_BREAK

    def next_phase(self) -> Phase:
        if self.phase is Phase.FOCUS:
            return self.upcoming_phase_after_focus()
        return Phase.FOCUS

    # ------------------------------------------------------------------ control
    def start(self) -> bool:
        """Start an idle session or resume a paused one. Returns False if already running."""
        if self.state is TimerState.RUNNING:
            return False
        if self.state is TimerState.PAUSED:
            return self.resume()
        self._started_wall = self._wall()
        self._accumulated = 0.0
        self.pause_count = 0
        self._segment_start = self._clock()
        self.state = TimerState.RUNNING
        return True

    def pause(self, rewind_seconds: float = 0.0) -> bool:
        """Pause the running session.

        ``rewind_seconds`` retroactively removes time from the session - used by idle
        detection so the minutes the user was away are not counted as focus.
        """
        if self.state is not TimerState.RUNNING:
            return False
        segment = max(0.0, self._clock() - (self._segment_start or self._clock()))
        segment -= max(0.0, rewind_seconds)
        self._accumulated = min(float(self.planned), self._accumulated + max(0.0, segment))
        self._segment_start = None
        self.pause_count += 1
        self.state = TimerState.PAUSED
        return True

    def resume(self) -> bool:
        if self.state is not TimerState.PAUSED:
            return False
        self._segment_start = self._clock()
        self.state = TimerState.RUNNING
        return True

    def toggle(self) -> TimerState:
        if self.state is TimerState.RUNNING:
            self.pause()
        else:
            self.start()
        return self.state

    def reset(self) -> SessionRecord | None:
        """Stop the current session and restore its full duration.

        A focus session that ran for at least a minute is returned as an interrupted
        record so the effort is not silently lost.
        """
        record = None
        if self.has_started:
            record = self._make_record(SessionStatus.INTERRUPTED)
            if self.phase is not Phase.FOCUS or record.actual_seconds < MIN_RECORDED_SECONDS:
                record = None
        self._clear_session()
        return record

    def skip(self) -> Transition:
        """End the current phase early and move to the next one (idle)."""
        record = self._make_record(SessionStatus.SKIPPED) if self.has_started else None
        finished = self.phase
        if self.phase is Phase.LONG_BREAK:
            self.cycle_position = 0
        # Skipping focus does not earn progress towards a long break.
        nxt = Phase.FOCUS if finished.is_break else Phase.SHORT_BREAK
        self._set_phase(nxt)
        return Transition(finished, nxt, record, completed=False)

    def check(self) -> Transition | None:
        """Complete the session if its time is up. Safe to call as often as desired."""
        if self.state is not TimerState.RUNNING or self.raw_elapsed() < self.planned:
            return None
        overshoot = self.raw_elapsed() - self.planned
        ended = self._wall() - timedelta(seconds=overshoot)
        record = self._make_record(SessionStatus.COMPLETED, ended_at=ended)
        record.actual_seconds = self.planned
        finished = self.phase
        if finished is Phase.FOCUS:
            self.completed_focus_total += 1
            self.cycle_position += 1
            if self.cycle_position >= self._durations.sessions_before_long:
                nxt = Phase.LONG_BREAK
            else:
                nxt = Phase.SHORT_BREAK
        else:
            if finished is Phase.LONG_BREAK:
                self.cycle_position = 0
            nxt = Phase.FOCUS
        self._set_phase(nxt)
        return Transition(finished, nxt, record, completed=True)

    def set_durations(self, durations: Durations) -> None:
        """Apply new durations. An idle phase picks up its new length immediately;
        a session in progress keeps its length until it ends."""
        self._durations = durations
        if self.cycle_position >= durations.sessions_before_long:
            self.cycle_position = max(0, durations.sessions_before_long - 1)
        if self.state is TimerState.IDLE:
            self.planned = durations.for_phase(self.phase)

    def set_phase(self, phase: Phase) -> SessionRecord | None:
        """Manually switch phase (only from idle)."""
        if self.state is not TimerState.IDLE:
            return None
        self._set_phase(phase)
        return None

    # -------------------------------------------------------------- persistence
    def snapshot(self) -> dict:
        return {
            "phase": self.phase.value,
            "state": self.state.value,
            "elapsed": self.elapsed(),
            "planned": self.planned,
            "cycle_position": self.cycle_position,
            "pause_count": self.pause_count,
            "started_at": self._started_wall.isoformat() if self._started_wall else None,
        }

    def restore(self, data: dict, *, paused: bool = True) -> None:
        """Restore a snapshot (e.g. after a crash). The session comes back paused."""
        self.phase = Phase(data.get("phase", Phase.FOCUS.value))
        self.cycle_position = max(0, int(data.get("cycle_position", 0)))
        self.planned = int(data.get("planned") or self._durations.for_phase(self.phase))
        self.pause_count = int(data.get("pause_count", 0))
        started = data.get("started_at")
        self._started_wall = datetime.fromisoformat(started) if started else None
        self._accumulated = min(float(self.planned), max(0.0, float(data.get("elapsed", 0.0))))
        self._segment_start = None
        if self._started_wall is not None and paused:
            self.state = TimerState.PAUSED
        else:
            self.state = TimerState.IDLE
            self._accumulated = 0.0
            self._started_wall = None

    def record_from_snapshot(self, data: dict) -> SessionRecord | None:
        """Build an interrupted record for a session found in a stale snapshot."""
        started = data.get("started_at")
        if not started:
            return None
        elapsed = int(float(data.get("elapsed", 0)))
        start_dt = datetime.fromisoformat(started)
        return SessionRecord(
            phase=Phase(data.get("phase", "focus")),
            status=SessionStatus.INTERRUPTED,
            planned_seconds=int(data.get("planned", 0)),
            actual_seconds=elapsed,
            started_at=start_dt,
            ended_at=start_dt + timedelta(seconds=elapsed),
            pause_count=int(data.get("pause_count", 0)),
        )

    # ----------------------------------------------------------------- private
    def _make_record(self, status: SessionStatus, ended_at: datetime | None = None) -> SessionRecord:
        return SessionRecord(
            phase=self.phase,
            status=status,
            planned_seconds=int(self.planned),
            actual_seconds=int(round(self.elapsed())),
            started_at=self._started_wall or self._wall(),
            ended_at=ended_at or self._wall(),
            pause_count=self.pause_count,
        )

    def _clear_session(self) -> None:
        self.state = TimerState.IDLE
        self._accumulated = 0.0
        self._segment_start = None
        self._started_wall = None
        self.pause_count = 0
        self.planned = self._durations.for_phase(self.phase)

    def _set_phase(self, phase: Phase) -> None:
        self.phase = phase
        self._clear_session()
