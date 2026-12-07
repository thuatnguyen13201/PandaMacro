"""Thanh điều khiển mini nổi trên cùng màn hình khi đang ghi hoặc đang phát."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui import theme
from ui.widgets import IconButton, StatusDot


class FloatingMiniBar(QWidget):
    """Thanh gọn nổi góc màn hình: hiện trạng thái, số lần lặp và nút Tạm dừng/Dừng.

    Không cướp tiêu điểm (WA_ShowWithoutActivating) và thuộc cùng PID của Panda Macro
    nên bộ ghi tự bỏ qua khi người dùng bấm nút trên thanh này.
    """

    pause_clicked = Signal()
    stop_clicked = Signal()
    open_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self._drag_offset: QPoint | None = None
        self._placed = False
        self._state = "idle"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)

        self.card = QFrame()
        self.card.setObjectName("MiniCard")
        cl = QHBoxLayout(self.card)
        cl.setContentsMargins(12, 6, 8, 6)
        cl.setSpacing(8)

        self.dot = StatusDot()
        self.title_lbl = QLabel("Sẵn sàng")
        self.title_lbl.setMinimumWidth(145)
        self.btn_pause = IconButton("pause", "Tạm dừng / Tiếp tục (F7)", size=QSize(28, 28))
        self.btn_stop = IconButton("stop", "Dừng ngay (F8 / F10)", variant="danger", size=QSize(28, 28))
        self.btn_open = IconButton("restore", "Mở cửa sổ Panda Macro", size=QSize(28, 28))

        self.btn_pause.clicked.connect(self.pause_clicked)
        self.btn_stop.clicked.connect(self.stop_clicked)
        self.btn_open.clicked.connect(self.open_clicked)

        cl.addWidget(self.dot)
        cl.addWidget(self.title_lbl, 1)
        cl.addWidget(self.btn_pause)
        cl.addWidget(self.btn_stop)
        cl.addWidget(self.btn_open)
        outer.addWidget(self.card)

        theme.bus.changed.connect(self._restyle)
        self._restyle()

    def _restyle(self) -> None:
        t = theme.tokens()
        border = {
            "recording": t["rec"],
            "paused": t["warn"],
            "playing": t["primary"],
        }.get(self._state, t["border_strong"])
        self.card.setStyleSheet(
            f"#MiniCard {{ background: {t['surface']}; border: 1.5px solid {border}; border-radius: 12px; }}"
        )
        txt_col = {
            "recording": t["rec"],
            "paused": t["warn"],
            "playing": t["primary"],
        }.get(self._state, t["text"])
        self.title_lbl.setStyleSheet(f"color: {txt_col}; font-weight: 600; font-size: 9.5pt;")

    def _place_default(self) -> None:
        if self._placed:
            return
        self._placed = True
        self.adjustSize()
        scr = QGuiApplication.primaryScreen()
        if scr:
            geo = scr.availableGeometry()
            x = geo.right() - self.width() - 18
            y = geo.top() + 18
            self.move(max(geo.left(), x), max(geo.top(), y))

    def update_status(self, state: str, text: str, paused: bool = False) -> None:
        self._state = state
        self.dot.set_state(state)
        self.title_lbl.setText(text)
        self.btn_pause.set_icon_name("play" if paused else "pause")
        self._restyle()
        self.adjustSize()

    def show_bar(self) -> None:
        self._place_default()
        if not self.isVisible():
            self.show()
        self.raise_()

    # Kéo thả thanh mini bằng chuột
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag_offset is not None and (e.buttons() & Qt.LeftButton):
            self.move(e.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._drag_offset = None
        super().mouseReleaseEvent(e)
