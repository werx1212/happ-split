"""Один экземпляр на пользователя: второй запуск просит первый показать окно."""
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = "happsplit-ui"
_server = None


def signal_existing(msg):
    s = QLocalSocket()
    s.connectToServer(NAME)
    if not s.waitForConnected(300):
        return False
    s.write(msg.encode())
    s.waitForBytesWritten(300)
    s.disconnectFromServer()
    return True


def listen(on_message):
    global _server
    QLocalServer.removeServer(NAME)  # остаток после падения
    _server = QLocalServer()
    _server.listen(NAME)

    def accept():
        conn = _server.nextPendingConnection()
        if conn is None:
            return
        def read():
            on_message(bytes(conn.readAll()).decode(errors="replace"))
        conn.readyRead.connect(read)
        if conn.bytesAvailable():
            read()
    _server.newConnection.connect(accept)
    return _server


def stop():
    """Освободить имя (перед перезапуском после обновления, чтобы новый процесс не отдал управление старому)."""
    global _server
    if _server is not None:
        _server.close()
        _server = None
    QLocalServer.removeServer(NAME)
