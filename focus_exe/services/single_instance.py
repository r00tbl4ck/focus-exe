"""Single-instance guard: a second launch asks the running instance to show itself."""

from __future__ import annotations

import getpass
import hashlib

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from focus_exe import APP_ID


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"{APP_ID}-{hashlib.sha1(user.encode()).hexdigest()[:10]}"


class SingleInstance(QObject):
    message_received = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._name = _server_name()
        self._server: QLocalServer | None = None

    def notify_existing(self, message: str = "show") -> bool:
        """Return True if another instance is running (and was told ``message``)."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(500):
            return False
        socket.write(message.encode())
        socket.flush()
        socket.waitForBytesWritten(500)
        socket.disconnectFromServer()
        return True

    def listen(self) -> bool:
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not self._server.listen(self._name):
            # A stale socket left behind by a crash: remove it and retry.
            QLocalServer.removeServer(self._name)
            if not self._server.listen(self._name):
                return False
        self._server.newConnection.connect(self._on_connection)
        return True

    def _on_connection(self) -> None:
        while self._server and self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(socket.deleteLater)

    def _read(self, socket: QLocalSocket) -> None:
        data = bytes(socket.readAll()).decode(errors="ignore").strip()
        if data:
            self.message_received.emit(data)

    def close(self) -> None:
        if self._server:
            self._server.close()
