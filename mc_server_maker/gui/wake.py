"""Bounded, event-driven Java login listener while the JVM is stopped."""

from PySide6.QtCore import QTimer, Signal
from PySide6.QtNetwork import QHostAddress, QTcpServer

from mc_server_maker.core.joincheck import login_disconnect, login_request
from mc_server_maker.i18n import t


class WakeListener(QTcpServer):
    requested = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.clients = set()
        self.setMaxPendingConnections(16)
        self.newConnection.connect(self._accept)

    @staticmethod
    def endpoint(props):
        host = (props.get("server-ip") or "").strip()
        address = QHostAddress(host) if host else QHostAddress(QHostAddress.Any)
        port = int(props.get("server-port", "25565"))
        if address.isNull() or not 1 <= port <= 65535:
            raise ValueError(t("Invalid server address or port."))
        return address, port

    def bind_server(self, props):
        address, port = self.endpoint(props)
        if not self.listen(address, port):
            raise OSError(self.errorString())

    def _accept(self):
        while self.hasPendingConnections():
            client = self.nextPendingConnection()
            if len(self.clients) >= 16:
                client.abort()
                client.deleteLater()
                continue
            self.clients.add(client)
            client.setReadBufferSize(4106)
            client.disconnected.connect(client.deleteLater)
            client.disconnected.connect(lambda c=client: self.clients.discard(c))
            client.readyRead.connect(lambda c=client: self._read(c))
            timer = QTimer(client)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda c=client: c.abort())
            timer.start(3000)
            if client.bytesAvailable():
                self._read(client)

    def _read(self, client):
        if not self.isListening():
            return
        login = login_request(bytes(client.peek(4106)))
        if login is None:
            return
        if not login:
            client.abort()
            return
        super().close()
        client.readAll()
        client.disconnected.connect(self.requested.emit)
        client.write(login_disconnect(t("Server starting. Please reconnect in a moment.")))
        client.disconnectFromHost()

    def close(self):
        super().close()
        for client in list(self.clients):
            client.abort()
        self.deleteLater()
