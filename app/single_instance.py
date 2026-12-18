from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


logger = logging.getLogger(__name__)


class SingleInstanceGuard(QObject):
    """
    Ensures only one instance of Lite YTM runs at a time.
    A second launch sends 'ACTIVATE' to the running instance and exits immediately.
    """

    activate_requested = Signal()

    def __init__(self, server_name: str = "lite_ytm_single_instance_v1", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server_name = server_name
        self._server: QLocalServer | None = None

    def try_acquire(self) -> bool:
        """
        Returns True if this process is the primary instance.
        Returns False if an existing instance was notified to restore itself.
        """
        # Probe if an existing server is alive
        probe = QLocalSocket()
        probe.connectToServer(self._server_name)
        if probe.waitForConnected(250):
            probe.write(b"ACTIVATE\n")
            probe.flush()
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            return False
        probe.abort()

        # Clear any stale socket from a previous unclean crash
        QLocalServer.removeServer(self._server_name)

        server = QLocalServer(self)
        if not server.listen(self._server_name):
            logger.warning("SingleInstanceGuard listen failed: %s", server.errorString())
            return True  # Allow startup rather than locking the user out

        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                continue
            sock.waitForReadyRead(200)
            data = bytes(sock.readAll()).decode("utf-8", errors="ignore").strip()
            sock.disconnectFromServer()
            sock.deleteLater()
            if "ACTIVATE" in data or not data:
                self.activate_requested.emit()

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
        QLocalServer.removeServer(self._server_name)
