import os
from datetime import datetime, timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeClock:
    """Monotonic clock + wall clock that only move when told to."""

    def __init__(self) -> None:
        self.t = 1000.0
        self.wall0 = datetime(2026, 3, 2, 9, 0, 0)

    def __call__(self) -> float:
        return self.t

    def wall(self) -> datetime:
        return self.wall0 + timedelta(seconds=self.t - 1000.0)

    def advance(self, seconds: float) -> None:
        self.t += seconds


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("FOCUS_EXE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path / "data"


@pytest.fixture
def db(tmp_path):
    from focus_exe.data.database import Database

    database = Database(tmp_path / "test.db", tmp_path / "pending.json")
    yield database
    database.close()
