"""Thanh tiêu đề tùy biến (cửa sổ không viền): logo, tên, đổi giao diện, cài đặt, thu nhỏ/phóng to/đóng."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ui import theme
from ui.icons import draw_logo
from ui.widgets import IconButton
from utils.paths import APP_DISPLAY_NAME


class _Logo(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(26, 26)

    def paintEvent(self, _):
        p = QPainter(self)
        draw_logo(p, QRectF(0, 0, 26, 26))


class TitleBar(QWidget):
    theme_clicked = Signal()
    settings_clicked = Signal()
    update_clicked = Signal()

    def __init__(self, window: QWidget):
        super().__init__(window)
        self._window = window
        self.setObjectName("TitleBar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(46)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(_Logo())
        title = QLabel(APP_DISPLAY_NAME)
        title.setObjectName("AppTitle")
        lay.addWidget(title)
        sub = QLabel("Ghi và tự động hóa thao tác")
        sub.setObjectName("AppSubtitle")
        lay.addWidget(sub)
        lay.addStretch(1)

        self.btn_update = IconButton("update", "Kiểm tra cập nhật")
        self.btn_theme = IconButton("moon", "Chuyển sang giao diện tối")
        self.btn_settings = IconButton("gear", "Cài đặt")
        self.btn_update.clicked.connect(self.update_clicked)
        self.btn_theme.clicked.connect(self.theme_clicked)
        self.btn_settings.clicked.connect(self.settings_clicked)
        lay.addWidget(self.btn_update)
        lay.addWidget(self.btn_theme)
        lay.addWidget(self.btn_settings)
        lay.addSpacing(8)

        wsize = QSize(46, 46)
        self.btn_min = IconButton("min", "Thu nhỏ", size=wsize)
        self.btn_max = IconButton("max", "Phóng to", size=wsize)
        self.btn_close = IconButton("close", "Đóng", variant="danger", size=wsize)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            b.setFocusPolicy(Qt.NoFocus)
            lay.addWidget(b)
        lay.setSpacing(4)
        self.btn_min.clicked.connect(window.showMinimized)
        self.btn_max.clicked.connect(self.toggle_maximize)
        self.btn_close.clicked.connect(window.close)
        theme.bus.changed.connect(self.sync_theme_icon)

    def sync_theme_icon(self) -> None:
        dark = theme.name() == "dark"
        self.btn_theme.set_icon_name("sun" if dark else "moon")
        self.btn_theme.setToolTip("Chuyển sang giao diện sáng" if dark else "Chuyển sang giao diện tối")

    def set_update_available(self, version: str | None) -> None:
        if version:
            self.btn_update.set_badge(True)
            self.btn_update.setToolTip(f"Có bản cập nhật mới v{version} — Nhấn để cập nhật")
        else:
            self.btn_update.set_badge(False)
            self.btn_update.setToolTip("Kiểm tra cập nhật")

    def toggle_maximize(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def sync_max_icon(self) -> None:
        maxed = self._window.isMaximized()
        self.btn_max.set_icon_name("restore" if maxed else "max")
        self.btn_max.setToolTip("Thu về" if maxed else "Phóng to")

    # Kéo thả cửa sổ & nhấp đúp để phóng to
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            handle = self._window.windowHandle()
            if handle:
                handle.startSystemMove()
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.toggle_maximize()
