"""Công cụ chọn tọa độ trực tiếp trên màn hình (có kính lúp phóng đại 4×)
và hộp thoại thêm/sửa thao tác Tọa độ & Gõ văn bản tiếng Việt."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ui import theme
from ui.snip_overlay import grab_screen_for_snip
from ui.widgets import TextIconButton
from utils.image_search import ScreenCaptureError

COORD_ACTIONS = {
    "click_left": "Nhấp chuột trái tại tọa độ",
    "double_click": "Nhấp đúp chuột trái tại tọa độ",
    "click_right": "Nhấp chuột phải tại tọa độ",
    "move": "Chỉ di chuyển chuột tới tọa độ",
}


class CoordinatePicker(QDialog):
    """Lớp phủ toàn màn hình có đường chữ thập và kính lúp 4× để chọn chính xác 1 điểm (X, Y)."""

    def __init__(self, screen_rgb, origin: tuple[int, int, int, int], parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowModality(Qt.ApplicationModal)
        self.setWindowOpacity(1.0)
        self._rgb = screen_rgb
        self._vx, self._vy, self._vw, self._vh = origin
        self._cursor: QPoint | None = None
        self.picked_x: int = 0
        self.picked_y: int = 0

        h, w_px, _ = screen_rgb.shape
        qimg = QImage(screen_rgb.data, w_px, h, w_px * 3, QImage.Format_RGB888).copy()
        self._pixmap = QPixmap.fromImage(qimg)

        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        vrect = QRect()
        for scr in QGuiApplication.screens():
            vrect = vrect.united(scr.geometry())
        self.setGeometry(vrect if not vrect.isEmpty() else QRect(0, 0, w_px, h))

    def showEvent(self, e):
        super().showEvent(e)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.ActiveWindowFocusReason)

    def _to_physical(self, pt: QPoint) -> tuple[int, int, int, int]:
        sx = self._pixmap.width() / max(1, self.width())
        sy = self._pixmap.height() / max(1, self.height())
        ix = max(0, min(self._vw - 1, int(round(pt.x() * sx))))
        iy = max(0, min(self._vh - 1, int(round(pt.y() * sy))))
        return self._vx + ix, self._vy + iy, ix, iy

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._pixmap)
        p.fillRect(self.rect(), QColor(10, 16, 26, 70))

        # Thanh hướng dẫn phía trên
        hint = "Nhấp chuột trái vào điểm cần lấy tọa độ   •   Esc hoặc chuột phải để hủy"
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(theme.app_font(10.5, QFont.DemiBold))
        fm = p.fontMetrics()
        bw = fm.horizontalAdvance(hint) + 36
        bx = (self.width() - bw) // 2
        banner = QRectF(bx, 18, bw, 38)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 28, 42, 232))
        p.drawRoundedRect(banner, 10, 10)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(banner, Qt.AlignCenter, hint)

        if self._cursor is None:
            return
        cx, cy = self._cursor.x(), self._cursor.y()
        px, py, ix, iy = self._to_physical(self._cursor)

        # Chữ thập ngắm toàn màn hình
        p.setPen(QPen(QColor(59, 130, 255, 195), 1, Qt.DashLine))
        p.drawLine(cx, 0, cx, self.height())
        p.drawLine(0, cy, self.width(), cy)

        # Kính lúp phóng đại 4× vùng 29×29 pixel quanh con trỏ
        loupe = 116
        half_src = 14
        sx1, sy1 = max(0, ix - half_src), max(0, iy - half_src)
        sx2, sy2 = min(self._vw, ix + half_src + 1), min(self._vh, iy + half_src + 1)
        src_rect = QRectF(sx1, sy1, max(1, sx2 - sx1), max(1, sy2 - sy1))

        lx = cx + 22 if cx + 22 + loupe + 12 < self.width() else cx - 22 - loupe
        ly = cy + 22 if cy + 22 + loupe + 44 < self.height() else cy - 22 - loupe - 34
        card = QRectF(lx - 4, ly - 4, loupe + 8, loupe + 36)
        p.setPen(QPen(QColor("#3B82FF"), 2))
        p.setBrush(QColor(18, 25, 38, 240))
        p.drawRoundedRect(card, 10, 10)

        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawPixmap(QRectF(lx, ly, loupe, loupe), self._pixmap, src_rect)
        # Tâm kính lúp
        mid_x, mid_y = lx + loupe / 2, ly + loupe / 2
        p.setPen(QPen(QColor("#FF4B52"), 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(mid_x - 3, mid_y - 3, 6, 6))

        # Hiển thị tọa độ (X, Y) và màu pixel
        r, g, b = int(self._rgb[iy, ix, 0]), int(self._rgb[iy, ix, 1]), int(self._rgb[iy, ix, 2])
        info_y = ly + loupe + 4
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(r, g, b))
        p.drawRoundedRect(QRectF(lx + 2, info_y + 4, 14, 14), 3, 3)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(theme.app_font(9, QFont.DemiBold))
        p.drawText(QRectF(lx + 22, info_y, loupe - 22, 22), Qt.AlignVCenter | Qt.AlignLeft, f"{px}, {py}")

    def mouseMoveEvent(self, e):
        self._cursor = e.position().toPoint()
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.reject()
            return
        if e.button() == Qt.LeftButton:
            px, py, _, _ = self._to_physical(e.position().toPoint())
            self.picked_x, self.picked_y = px, py
            self.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(e)


class CoordDialog(QDialog):
    """Hộp thoại sửa tọa độ dòng chuột đang chọn hoặc chèn nhanh thao tác nhấp chuột tại tọa độ."""

    def __init__(self, x: int = 0, y: int = 0, edit_mode: bool = True,
                 has_pair: bool = False, main_window=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chọn tọa độ trên màn hình" if edit_mode else "Thêm thao tác tại tọa độ")
        self.setMinimumWidth(420)
        self._edit_mode = edit_mode
        self._main_window = main_window

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        btn_row = QHBoxLayout()
        self.btn_pick = TextIconButton("target", "Tìm tọa độ trên màn hình (kính lúp)", kind="primary")
        self.btn_pick.clicked.connect(self._start_pick)
        btn_row.addWidget(self.btn_pick)
        root.addLayout(btn_row)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        self.spin_x = QSpinBox()
        self.spin_x.setRange(-20000, 20000)
        self.spin_x.setValue(int(x))
        self.spin_y = QSpinBox()
        self.spin_y.setRange(-20000, 20000)
        self.spin_y.setValue(int(y))
        form.addRow("Tọa độ X:", self.spin_x)
        form.addRow("Tọa độ Y:", self.spin_y)

        self.combo_action: QComboBox | None = None
        self.spin_delay: QDoubleSpinBox | None = None
        self.chk_pair: QCheckBox | None = None
        if not edit_mode:
            self.combo_action = QComboBox()
            for key, text in COORD_ACTIONS.items():
                self.combo_action.addItem(text, key)
            form.addRow("Thao tác:", self.combo_action)
            self.spin_delay = QDoubleSpinBox()
            self.spin_delay.setRange(0.0, 86_400_000.0)
            self.spin_delay.setDecimals(0)
            self.spin_delay.setSuffix(" ms")
            self.spin_delay.setValue(0.0)
            form.addRow("Chờ trước bước:", self.spin_delay)
        elif has_pair:
            self.chk_pair = QCheckBox("Cập nhật đồng bộ thao tác Thả chuột đi kèm")
            self.chk_pair.setChecked(True)
            form.addRow("", self.chk_pair)

        root.addLayout(form)
        self.status_lbl = QLabel("")
        self.status_lbl.setObjectName("Muted")
        self.status_lbl.setWordWrap(True)
        root.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy")
        btn_ok = QPushButton("Cập nhật tọa độ" if edit_mode else "Thêm vào macro")
        btn_ok.setProperty("kind", "primary")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

    def _set_transparent(self, transparent: bool) -> None:
        op = 0.0 if transparent else 1.0
        self.setWindowOpacity(op)
        if self._main_window is not None:
            self._main_window.setWindowOpacity(op)
        QApplication.processEvents()

    def _start_pick(self) -> None:
        self._set_transparent(True)
        QTimer.singleShot(200, self._open_picker)

    def _open_picker(self) -> None:
        try:
            rgb, origin = grab_screen_for_snip()
        except ScreenCaptureError as exc:
            self._set_transparent(False)
            self.status_lbl.setText(str(exc))
            return
        picker = CoordinatePicker(rgb, origin, parent=None)
        accepted = picker.exec() == QDialog.DialogCode.Accepted
        self._set_transparent(False)
        self.raise_()
        self.activateWindow()
        if accepted:
            self.spin_x.setValue(picker.picked_x)
            self.spin_y.setValue(picker.picked_y)
            self.status_lbl.setText(f"Đã chọn tọa độ ({picker.picked_x}, {picker.picked_y}).")

    def coords(self) -> tuple[int, int]:
        return self.spin_x.value(), self.spin_y.value()

    def update_pair(self) -> bool:
        return bool(self.chk_pair and self.chk_pair.isChecked())

    def build_events(self) -> list[dict]:
        """Tạo danh sách thao tác mới khi dùng ở chế độ thêm mới."""
        x, y = self.coords()
        delay = round(float(self.spin_delay.value()), 1) if self.spin_delay else 0.0
        act = self.combo_action.currentData() if self.combo_action else "click_left"
        if act == "move":
            return [{"t": "move", "d": delay, "x": x, "y": y}]
        if act == "click_right":
            return [
                {"t": "md", "d": delay, "b": "right", "x": x, "y": y},
                {"t": "mu", "d": 35.0, "b": "right", "x": x, "y": y},
            ]
        if act == "double_click":
            return [
                {"t": "md", "d": delay, "b": "left", "x": x, "y": y},
                {"t": "mu", "d": 30.0, "b": "left", "x": x, "y": y},
                {"t": "md", "d": 65.0, "b": "left", "x": x, "y": y},
                {"t": "mu", "d": 30.0, "b": "left", "x": x, "y": y},
            ]
        return [
            {"t": "md", "d": delay, "b": "left", "x": x, "y": y},
            {"t": "mu", "d": 35.0, "b": "left", "x": x, "y": y},
        ]


class TextActionDialog(QDialog):
    """Hộp thoại thêm/sửa thao tác Gõ văn bản tiếng Việt Unicode (hỗ trợ {NGAY}, {GIO})."""

    def __init__(self, event: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gõ văn bản tiếng Việt")
        self.setMinimumWidth(460)
        ev = event or {}

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(10)

        lbl = QLabel("Nội dung cần tự động gõ (hỗ trợ đầy đủ tiếng Việt có dấu):")
        lbl.setObjectName("PanelTitle")
        root.addWidget(lbl)

        self.edit_text = QPlainTextEdit(str(ev.get("text") or ""))
        self.edit_text.setPlaceholderText("Ví dụ: Đã ký duyệt ngày {NGAY} lúc {GIO}")
        self.edit_text.setMinimumHeight(96)
        root.addWidget(self.edit_text)

        # Nút chèn biến động nhanh
        vars_row = QHBoxLayout()
        vars_row.setSpacing(6)
        hint = QLabel("Chèn tự động:")
        hint.setObjectName("Faint")
        btn_date = QPushButton("Ngày hiện tại ({NGAY})")
        btn_time = QPushButton("Giờ hiện tại ({GIO})")
        btn_date.clicked.connect(lambda: self.edit_text.insertPlainText("{NGAY}"))
        btn_time.clicked.connect(lambda: self.edit_text.insertPlainText("{GIO}"))
        vars_row.addWidget(hint)
        vars_row.addWidget(btn_date)
        vars_row.addWidget(btn_time)
        vars_row.addStretch(1)
        root.addLayout(vars_row)

        form = QFormLayout()
        self.chk_enter = QCheckBox("Tự nhấn phím Enter sau khi gõ xong")
        self.chk_enter.setChecked(bool(ev.get("enter", False)))
        form.addRow("", self.chk_enter)
        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0.0, 86_400_000.0)
        self.spin_delay.setDecimals(0)
        self.spin_delay.setSuffix(" ms")
        self.spin_delay.setValue(float(ev.get("d", 0.0)))
        form.addRow("Chờ trước bước:", self.spin_delay)
        root.addLayout(form)

        self.err_lbl = QLabel("")
        self.err_lbl.setObjectName("ErrorText")
        root.addWidget(self.err_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy")
        btn_ok = QPushButton("Lưu thao tác" if event else "Thêm vào macro")
        btn_ok.setProperty("kind", "primary")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

    def _on_accept(self) -> None:
        if not self.edit_text.toPlainText():
            self.err_lbl.setText("Vui lòng nhập nội dung văn bản cần gõ.")
            return
        self.accept()

    def result_event(self) -> dict:
        ev = {
            "t": "text",
            "d": round(float(self.spin_delay.value()), 1),
            "text": self.edit_text.toPlainText()[:4000],
        }
        if self.chk_enter.isChecked():
            ev["enter"] = True
        return ev
