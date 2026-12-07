"""Panda Macro – điểm khởi chạy ứng dụng."""
from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from utils.paths import APP_DISPLAY_NAME, APP_NAME, data_dir

INSTANCE_KEY = "PandaMacro-SingleInstance"
log = logging.getLogger(APP_NAME)


def _setup_logging() -> None:
    handler = RotatingFileHandler(data_dir() / "pandamacro.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def _activate_existing() -> bool:
    """Nếu Việt Macro đã chạy, yêu cầu cửa sổ cũ hiện lên rồi thoát bản mới."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    _setup_logging()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setOrganizationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    if _activate_existing():
        return 0

    # Nạp module nặng sau khi chắc chắn là bản chạy duy nhất -> khởi động nhanh hơn.
    from macro.storage import MacroStore
    from settings.settings import Settings
    from ui import theme
    from ui.main_window import MainWindow

    app.setFont(theme.app_font(10))
    settings = Settings()
    store = MacroStore()
    window = MainWindow(settings, store)

    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)
    server.listen(INSTANCE_KEY)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn:
            conn.readyRead.connect(lambda: (conn.readAll(), window.show_window()))
    server.newConnection.connect(on_connection)

    def excepthook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Lỗi không mong muốn:\n%s", text)
        window.emergency_stop()  # dừng phát/ghi và nhả mọi phím, nút chuột
        QMessageBox.critical(window, "Panda Macro gặp lỗi",
                             f"Đã xảy ra lỗi không mong muốn và mọi thao tác ghi/phát đã được dừng an toàn.\n\n"
                             f"{exc_type.__name__}: {exc}\n\nChi tiết được ghi tại {data_dir() / 'pandamacro.log'}.")
    sys.excepthook = excepthook

    if "--tray" in sys.argv and window.tray.isVisible():
        window.hide()
    else:
        window.show()
    log.info("Khởi động Panda Macro")
    code = app.exec()
    window.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
