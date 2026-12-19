"""Application controller: the glue between timer, storage, services and the UI.

Widgets talk to the controller and the engine; they never touch the database directly.
"""

from __future__ import annotations

import logging
from datetime import date

from PySide6.QtCore import QObject, QTimer, Signal

from focus_exe.core import autostart
from focus_exe.core.achievements import Achievement, AchievementService
from focus_exe.core.models import Phase, SessionRecord, TimerState, Transition
from focus_exe.core.settings import Settings
from focus_exe.core.statistics import StatisticsService, format_duration
from focus_exe.core.timer_engine import TimerEngine
from focus_exe.data.database import Database, DatabaseError
from focus_exe.idle import IdleMonitor
from focus_exe.services.notifications import Notifier
from focus_exe.services.sounds import SoundPlayer

log = logging.getLogger(__name__)

SNAPSHOT_KEY = "timer_snapshot"
HEARTBEAT_MS = 10_000


class AppController(QObject):
    settings_changed = Signal(object)  # Settings
    data_changed = Signal()  # sessions/statistics changed (or the day rolled over)
    achievements_unlocked = Signal(list)  # list[Achievement]
    toast = Signal(str, str)  # message, kind (info|success|warning|error)
    goal_reached = Signal()
    task_changed = Signal(str, str)

    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.stats = StatisticsService(db)
        self.achievements = AchievementService(db, self.stats.summary)
        self.notifier = Notifier()
        self.sounds = SoundPlayer()
        self.settings = self._load_settings()
        self.engine = TimerEngine(self.settings.durations(), parent=self)
        self.idle = IdleMonitor(self.settings.idle_threshold_minutes * 60, parent=self)
        self._paused_by_idle = False
        self._today = date.today()
        self._shut_down = False

        self.engine.session_recorded.connect(self._on_session_recorded)
        self.engine.phase_finished.connect(self._on_phase_finished)
        self.engine.state_changed.connect(self._on_state_changed)
        self.idle.idle_started.connect(self._on_idle_started)
        self.idle.idle_ended.connect(self._on_idle_ended)

        self._heartbeat = QTimer(self)
        self._heartbeat.setInterval(HEARTBEAT_MS)
        self._heartbeat.timeout.connect(self._save_snapshot)

        self._day_timer = QTimer(self)
        self._day_timer.setInterval(60_000)
        self._day_timer.timeout.connect(self._check_day_rollover)
        self._day_timer.start()

        self._apply_settings(self.settings, initial=True)

    # ------------------------------------------------------------------ setup
    def _load_settings(self) -> Settings:
        try:
            return Settings.from_dict(self.db.load_settings())
        except DatabaseError as exc:
            log.error("Could not load settings: %s", exc)
            return Settings()

    def startup_messages(self) -> list[str]:
        """Things the user should know about after start-up (recoveries etc.)."""
        messages = []
        if self.db.recovered_from:
            messages.append(
                "The database could not be read and was replaced with a new one. "
                f"The damaged file was kept as {self.db.recovered_from.name}."
            )
        try:
            imported = self.db.replay_journal()
            if imported:
                messages.append(f"Recovered {imported} session(s) that could not be saved previously.")
        except DatabaseError as exc:
            log.error("Journal replay failed: %s", exc)
        return messages

    def pending_recovery(self) -> dict | None:
        """A timer snapshot left by a session that did not shut down cleanly."""
        try:
            snap = self.db.get_state(SNAPSHOT_KEY)
        except DatabaseError:
            return None
        if isinstance(snap, dict) and snap.get("started_at"):
            return snap
        return None

    def resume_recovered(self, snap: dict) -> None:
        self.set_task(snap.get("task_name", ""), snap.get("description", ""))
        self.engine.restore(snap)
        self.toast.emit("Your previous session was restored. Press start to continue.", "info")

    def discard_recovered(self, snap: dict) -> None:
        record = self.engine.core.record_from_snapshot(snap)
        if record and record.phase is Phase.FOCUS and record.actual_seconds >= 60:
            record.task_name = snap.get("task_name", "")
            record.description = snap.get("description", "")
            self._store(record)
        # Keep the cycle position so the long-break cadence continues.
        self.engine.core.cycle_position = max(0, int(snap.get("cycle_position", 0)))
        self._clear_snapshot()
        self.data_changed.emit()

    # --------------------------------------------------------------- settings
    def update_settings(self, **changes) -> Settings:
        new = self.settings.copy_with(**changes)
        if new == self.settings:
            return new
        old, self.settings = self.settings, new
        try:
            self.db.save_settings({k: v for k, v in new.to_dict().items() if getattr(old, k) != v})
        except DatabaseError as exc:
            self.toast.emit(f"Settings could not be saved: {exc}", "error")
        self._apply_settings(new, old=old)
        self.settings_changed.emit(new)
        return new

    def _apply_settings(self, s: Settings, old: Settings | None = None, initial: bool = False) -> None:
        self.engine.set_durations(s.durations())
        self.engine.auto_start_breaks = s.auto_start_breaks
        self.engine.auto_start_focus = s.auto_start_focus
        self.sounds.enabled = s.sound_enabled
        self.sounds.name = s.sound_name
        self.sounds.volume = s.sound_volume / 100
        self.notifier.enabled = s.notifications_enabled
        self.idle.set_threshold(s.idle_threshold_minutes * 60)
        self._update_idle_watch()
        if old is None or old.daily_goal_minutes != s.daily_goal_minutes:
            try:
                self.db.set_daily_goal(date.today().isoformat(), s.daily_goal_minutes)
            except DatabaseError as exc:
                log.error("Could not store daily goal: %s", exc)
        if not initial and old is not None and old.launch_at_login != s.launch_at_login:
            if not autostart.set_enabled(s.launch_at_login):
                self.toast.emit("Could not change the launch-at-login setting.", "error")
        if initial and s.launch_at_login and not autostart.is_enabled():
            autostart.set_enabled(True)  # re-create a removed autostart entry

    # ------------------------------------------------------------------- task
    def set_task(self, name: str, description: str) -> None:
        name, description = name.strip()[:200], description.strip()[:2000]
        if (name, description) == (self.engine.task_name, self.engine.description):
            return
        self.engine.task_name = name
        self.engine.description = description
        self.task_changed.emit(name, description)
        if self.engine.core.has_started:
            self._save_snapshot()

    # ---------------------------------------------------------------- control
    def toggle(self) -> None:
        self._paused_by_idle = False
        self.engine.toggle()

    def start(self) -> None:
        self._paused_by_idle = False
        self.engine.start()

    def pause(self) -> None:
        self._paused_by_idle = False
        self.engine.pause()

    def reset(self) -> None:
        self._paused_by_idle = False
        self.engine.reset()

    def skip(self) -> None:
        self._paused_by_idle = False
        self.engine.skip()

    def select_phase(self, phase: Phase) -> None:
        self.engine.set_phase(phase)

    def today_progress(self) -> tuple[int, int]:
        """(focused seconds today, goal seconds)."""
        try:
            done = self.stats.today_focus_seconds()
        except DatabaseError:
            done = 0
        return done, self.settings.daily_goal_minutes * 60

    # --------------------------------------------------------------- handlers
    def _on_session_recorded(self, record: SessionRecord) -> None:
        before, goal = self.today_progress()
        self._store(record)
        after, _ = self.today_progress()
        if goal and before < goal <= after:
            self.goal_reached.emit()
            self.notifier.notify("Daily goal reached", f"You focused for {format_duration(after)} today. Great work!")
            self.toast.emit("Daily goal reached - great work!", "success")
        try:
            unlocked = self.achievements.evaluate()
        except DatabaseError as exc:
            log.error("Achievement evaluation failed: %s", exc)
            unlocked = []
        if unlocked:
            self._announce_achievements(unlocked)
        self.data_changed.emit()

    def _store(self, record: SessionRecord) -> None:
        try:
            self.db.add_session(record, self.settings.daily_goal_minutes)
        except DatabaseError as exc:
            log.error("Could not save session: %s", exc)
            self.toast.emit(
                "The session could not be written to the database. It was saved to a "
                "recovery file and will be imported on the next start.",
                "error",
            )

    def _announce_achievements(self, unlocked: list[Achievement]) -> None:
        self.achievements_unlocked.emit(unlocked)
        for a in unlocked:
            self.notifier.notify(f"Achievement unlocked: {a.title}", a.description)

    def _on_phase_finished(self, transition: Transition) -> None:
        if not transition.completed:
            return
        nxt = transition.next_phase
        if transition.finished_phase is Phase.FOCUS:
            title = "Focus session complete"
            body = f"Time for a {nxt.label.lower()}."
        else:
            title = f"{transition.finished_phase.label} is over"
            body = "Ready to focus again?"
        if transition.auto_started:
            body += f" The {nxt.label.lower()} has started."
        self.sounds.play()
        self.notifier.notify(title, body, urgent=True)

    def _on_state_changed(self, state: TimerState) -> None:
        if state is TimerState.RUNNING:
            self._heartbeat.start()
        else:
            self._heartbeat.stop()
        if self.engine.core.has_started:
            self._save_snapshot()
        else:
            self._clear_snapshot()
        self._update_idle_watch()

    # ------------------------------------------------------------------- idle
    def _update_idle_watch(self) -> None:
        wanted = self.settings.idle_detection and (
            (self.engine.state is TimerState.RUNNING and self.engine.phase is Phase.FOCUS)
            or self._paused_by_idle
        )
        if wanted:
            self.idle.start()
        else:
            self.idle.stop()

    def _on_idle_started(self, idle_seconds: float) -> None:
        if self.engine.state is not TimerState.RUNNING or self.engine.phase is not Phase.FOCUS:
            return
        self._paused_by_idle = True
        self.engine.pause(rewind_seconds=idle_seconds)
        minutes = max(1, round(idle_seconds / 60))
        self.toast.emit(f"Paused - no activity for {minutes} min. The idle time was not counted.", "warning")
        self.notifier.notify("Focus paused", f"No activity for {minutes} minutes. Your session is paused.")

    def _on_idle_ended(self) -> None:
        if not self._paused_by_idle:
            return
        if self.settings.idle_auto_resume and self.engine.state is TimerState.PAUSED:
            self._paused_by_idle = False
            self.engine.resume()
            self.toast.emit("Welcome back - focus resumed.", "info")
        else:
            self._paused_by_idle = False
            self.toast.emit("Welcome back - press start to continue your session.", "info")
            self._update_idle_watch()

    # -------------------------------------------------------------- snapshots
    def _save_snapshot(self) -> None:
        if not self.engine.core.has_started:
            return
        snap = self.engine.core.snapshot()
        snap["task_name"] = self.engine.task_name
        snap["description"] = self.engine.description
        try:
            self.db.set_state(SNAPSHOT_KEY, snap)
        except DatabaseError as exc:
            log.warning("Could not save timer snapshot: %s", exc)

    def _clear_snapshot(self) -> None:
        try:
            self.db.set_state(SNAPSHOT_KEY, None)
        except DatabaseError as exc:
            log.warning("Could not clear timer snapshot: %s", exc)

    def _check_day_rollover(self) -> None:
        today = date.today()
        if today != self._today:
            self._today = today
            try:
                self.db.set_daily_goal(today.isoformat(), self.settings.daily_goal_minutes)
            except DatabaseError:
                pass
            self.data_changed.emit()

    # --------------------------------------------------------------- shutdown
    def shutdown(self) -> None:
        """Clean exit: record an in-progress focus session as interrupted."""
        if self._shut_down:
            return
        self._shut_down = True
        self._heartbeat.stop()
        self._day_timer.stop()
        self.idle.shutdown()
        record = self.engine.interrupt_for_shutdown()
        if record:
            record.task_name = self.engine.task_name
            record.description = self.engine.description
            self._store(record)
        self._clear_snapshot()
        self.db.close()
