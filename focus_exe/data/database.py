"""SQLite persistence layer.

Design notes
------------
* WAL journaling + ``synchronous=NORMAL``: every committed transaction survives an
  application crash; only an OS crash/power loss could drop the latest commit.
* Every session insert and its ``daily_stats`` update happen in one transaction.
* If a session cannot be written (disk full, locked database, ...), it is appended to
  a JSON journal next to the database and replayed on the next start, so completed
  sessions are never lost.
* A database file that SQLite cannot open is moved aside (``*.corrupt-<timestamp>``)
  and a fresh one is created; :attr:`Database.recovered_from` reports this to the UI.
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from focus_exe.core.models import Phase, SessionRecord, SessionStatus

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kind            TEXT    NOT NULL CHECK (kind IN ('focus', 'short_break', 'long_break')),
    status          TEXT    NOT NULL CHECK (status IN ('completed', 'skipped', 'interrupted')),
    task_name       TEXT    NOT NULL DEFAULT '',
    description     TEXT    NOT NULL DEFAULT '',
    planned_seconds INTEGER NOT NULL CHECK (planned_seconds >= 0),
    actual_seconds  INTEGER NOT NULL CHECK (actual_seconds >= 0),
    started_at      TEXT    NOT NULL,
    ended_at        TEXT    NOT NULL,
    day             TEXT    NOT NULL,
    pause_count     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);
CREATE INDEX IF NOT EXISTS idx_sessions_kind_status ON sessions(kind, status);

CREATE TABLE IF NOT EXISTS daily_stats (
    day                TEXT PRIMARY KEY,
    focus_seconds      INTEGER NOT NULL DEFAULT 0,
    completed_sessions INTEGER NOT NULL DEFAULT 0,
    goal_minutes       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS achievements (
    id          TEXT PRIMARY KEY,
    unlocked_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class DatabaseError(RuntimeError):
    """Raised for any persistence failure; wraps the underlying ``sqlite3`` error."""


@dataclass(slots=True)
class HistoryFilter:
    search: str = ""
    kind: str | None = None  # Phase value
    status: str | None = None  # SessionStatus value
    date_from: date | None = None
    date_to: date | None = None
    limit: int = 5000


class Database:
    def __init__(self, path: Path | str, journal_path: Path | str | None = None) -> None:
        self.path = Path(path)
        self.journal_path = Path(journal_path) if journal_path else self.path.with_suffix(".pending.json")
        self.recovered_from: Path | None = None
        self._lock = threading.RLock()
        self._conn = self._open()

    # --------------------------------------------------------------- lifecycle
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5.0, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _open(self) -> sqlite3.Connection:
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = self._connect()
            self._migrate(conn)
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
            if result != "ok":
                raise sqlite3.DatabaseError(f"integrity check failed: {result}")
            return conn
        except sqlite3.DatabaseError as exc:
            if str(self.path) == ":memory:":
                raise DatabaseError(str(exc)) from exc
            log.error("Database %s is unreadable (%s); starting a fresh one", self.path, exc)
            try:
                conn.close()  # type: ignore[possibly-undefined]
            except Exception:
                pass
            backup = self.path.with_name(f"{self.path.name}.corrupt-{datetime.now():%Y%m%d-%H%M%S}")
            try:
                shutil.move(self.path, backup)
                for suffix in ("-wal", "-shm"):
                    extra = Path(str(self.path) + suffix)
                    if extra.exists():
                        shutil.move(extra, Path(str(backup) + suffix))
            except OSError as move_exc:
                raise DatabaseError(f"Cannot recover database: {move_exc}") from move_exc
            self.recovered_from = backup
            try:
                conn = self._connect()
                self._migrate(conn)
                return conn
            except sqlite3.Error as exc2:
                raise DatabaseError(f"Cannot create database: {exc2}") from exc2
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open database: {exc}") from exc

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            conn.executescript(_SCHEMA)
            conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error as exc:
                log.warning("Error closing database: %s", exc)

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                yield self._conn
                self._conn.execute("COMMIT")
            except sqlite3.Error as exc:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise DatabaseError(str(exc)) from exc
            except BaseException:
                try:
                    self._conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def _query(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            try:
                return self._conn.execute(sql, params).fetchall()
            except sqlite3.Error as exc:
                raise DatabaseError(str(exc)) from exc

    # ----------------------------------------------------------------- sessions
    def add_session(self, record: SessionRecord, goal_minutes: int = 0) -> int:
        """Store a session. On failure the record is journaled and DatabaseError is raised."""
        try:
            with self._transaction() as conn:
                session_id = self._insert_session(conn, record, goal_minutes)
            record.id = session_id
            return session_id
        except DatabaseError:
            self._journal(record, goal_minutes)
            raise

    @staticmethod
    def _insert_session(conn: sqlite3.Connection, record: SessionRecord, goal_minutes: int) -> int:
        cur = conn.execute(
            """INSERT INTO sessions (kind, status, task_name, description, planned_seconds,
                   actual_seconds, started_at, ended_at, day, pause_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                record.phase.value,
                record.status.value,
                record.task_name.strip(),
                record.description.strip(),
                max(0, int(record.planned_seconds)),
                max(0, int(record.actual_seconds)),
                record.started_at.isoformat(timespec="seconds"),
                record.ended_at.isoformat(timespec="seconds"),
                record.date,
                int(record.pause_count),
            ),
        )
        counted = record.phase is Phase.FOCUS and record.status is SessionStatus.COMPLETED
        conn.execute(
            """INSERT INTO daily_stats (day, focus_seconds, completed_sessions, goal_minutes)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(day) DO UPDATE SET
                   focus_seconds = focus_seconds + excluded.focus_seconds,
                   completed_sessions = completed_sessions + excluded.completed_sessions,
                   goal_minutes = excluded.goal_minutes""",
            (record.date, record.actual_seconds if counted else 0, 1 if counted else 0, goal_minutes),
        )
        return int(cur.lastrowid)

    def _journal(self, record: SessionRecord, goal_minutes: int) -> None:
        entry = {
            "phase": record.phase.value,
            "status": record.status.value,
            "planned_seconds": record.planned_seconds,
            "actual_seconds": record.actual_seconds,
            "started_at": record.started_at.isoformat(),
            "ended_at": record.ended_at.isoformat(),
            "pause_count": record.pause_count,
            "task_name": record.task_name,
            "description": record.description,
            "goal_minutes": goal_minutes,
        }
        try:
            existing = json.loads(self.journal_path.read_text("utf-8")) if self.journal_path.exists() else []
        except (OSError, ValueError):
            existing = []
        existing.append(entry)
        try:
            tmp = self.journal_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(existing, indent=1), "utf-8")
            tmp.replace(self.journal_path)
            log.warning("Session journaled to %s for later import", self.journal_path)
        except OSError as exc:
            log.critical("Could not journal session either: %s (%s)", exc, entry)

    def replay_journal(self) -> int:
        """Import sessions that previously failed to save. Returns how many were imported."""
        if not self.journal_path.exists():
            return 0
        try:
            entries = json.loads(self.journal_path.read_text("utf-8"))
        except (OSError, ValueError) as exc:
            log.error("Unreadable session journal %s: %s", self.journal_path, exc)
            return 0
        imported = 0
        with self._transaction() as conn:
            for e in entries:
                record = SessionRecord(
                    phase=Phase(e["phase"]),
                    status=SessionStatus(e["status"]),
                    planned_seconds=int(e["planned_seconds"]),
                    actual_seconds=int(e["actual_seconds"]),
                    started_at=datetime.fromisoformat(e["started_at"]),
                    ended_at=datetime.fromisoformat(e["ended_at"]),
                    pause_count=int(e.get("pause_count", 0)),
                    task_name=e.get("task_name", ""),
                    description=e.get("description", ""),
                )
                self._insert_session(conn, record, int(e.get("goal_minutes", 0)))
                imported += 1
        self.journal_path.unlink(missing_ok=True)
        return imported

    def history(self, flt: HistoryFilter | None = None) -> list[SessionRecord]:
        flt = flt or HistoryFilter()
        where, params = [], []
        if flt.search.strip():
            where.append("(task_name LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\')")
            term = "%" + flt.search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            params += [term, term]
        if flt.kind:
            where.append("kind = ?")
            params.append(flt.kind)
        if flt.status:
            where.append("status = ?")
            params.append(flt.status)
        if flt.date_from:
            where.append("day >= ?")
            params.append(flt.date_from.isoformat())
        if flt.date_to:
            where.append("day <= ?")
            params.append(flt.date_to.isoformat())
        sql = "SELECT * FROM sessions"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY started_at DESC, id DESC LIMIT ?"
        params.append(int(flt.limit))
        return [self._row_to_record(r) for r in self._query(sql, params)]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SessionRecord:
        return SessionRecord(
            id=row["id"],
            phase=Phase(row["kind"]),
            status=SessionStatus(row["status"]),
            task_name=row["task_name"],
            description=row["description"],
            planned_seconds=row["planned_seconds"],
            actual_seconds=row["actual_seconds"],
            started_at=datetime.fromisoformat(row["started_at"]),
            ended_at=datetime.fromisoformat(row["ended_at"]),
            pause_count=row["pause_count"],
        )

    def completed_focus_sessions(self) -> list[SessionRecord]:
        rows = self._query(
            "SELECT * FROM sessions WHERE kind = 'focus' AND status = 'completed' ORDER BY started_at"
        )
        return [self._row_to_record(r) for r in rows]

    def count_sessions(self, kind: str | None = None, status: str | None = None) -> int:
        sql, params = "SELECT COUNT(*) FROM sessions WHERE 1=1", []
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        if status:
            sql += " AND status = ?"
            params.append(status)
        return int(self._query(sql, params)[0][0])

    def recent_task_names(self, limit: int = 30) -> list[str]:
        rows = self._query(
            """SELECT task_name FROM sessions WHERE task_name != ''
               GROUP BY task_name ORDER BY MAX(started_at) DESC LIMIT ?""",
            (limit,),
        )
        return [r[0] for r in rows]

    def daily_stats(self) -> dict[str, tuple[int, int, int]]:
        """``{day: (focus_seconds, completed_sessions, goal_minutes)}``."""
        rows = self._query("SELECT day, focus_seconds, completed_sessions, goal_minutes FROM daily_stats")
        return {r[0]: (r[1], r[2], r[3]) for r in rows}

    def set_daily_goal(self, day: str, goal_minutes: int) -> None:
        with self._transaction() as conn:
            conn.execute(
                """INSERT INTO daily_stats (day, goal_minutes) VALUES (?, ?)
                   ON CONFLICT(day) DO UPDATE SET goal_minutes = excluded.goal_minutes""",
                (day, goal_minutes),
            )

    # ----------------------------------------------------------------- settings
    def load_settings(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for row in self._query("SELECT key, value FROM settings"):
            try:
                result[row[0]] = json.loads(row[1])
            except ValueError:
                log.warning("Ignoring malformed setting %s", row[0])
        return result

    def save_settings(self, values: dict[str, Any]) -> None:
        with self._transaction() as conn:
            conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(k, json.dumps(v)) for k, v in values.items()],
            )

    # ------------------------------------------------------------- achievements
    def unlocked_achievements(self) -> dict[str, datetime]:
        rows = self._query("SELECT id, unlocked_at FROM achievements")
        return {r[0]: datetime.fromisoformat(r[1]) for r in rows}

    def unlock_achievement(self, achievement_id: str, when: datetime | None = None) -> bool:
        with self._transaction() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO achievements (id, unlocked_at) VALUES (?, ?)",
                (achievement_id, (when or datetime.now()).isoformat(timespec="seconds")),
            )
            return cur.rowcount > 0

    # ---------------------------------------------------------------- app state
    def get_state(self, key: str, default: Any = None) -> Any:
        rows = self._query("SELECT value FROM app_state WHERE key = ?", (key,))
        if not rows:
            return default
        try:
            return json.loads(rows[0][0])
        except ValueError:
            return default

    def set_state(self, key: str, value: Any) -> None:
        with self._transaction() as conn:
            if value is None:
                conn.execute("DELETE FROM app_state WHERE key = ?", (key,))
            else:
                conn.execute(
                    "INSERT INTO app_state (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(value)),
                )
