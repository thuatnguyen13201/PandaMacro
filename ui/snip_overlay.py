"""Hộp thoại phủ toàn màn hình cho phép kéo chọn vùng chụp ảnh mẫu hoặc vùng tìm kiếm."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog

from ui import theme
from utils.image_search import ScreenCaptureError, array_to_base64, capture_virtual_screen


def grab_screen_for_snip() -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Chụp màn hình ảo bằng WinAPI GDI; tự chuyển sang Qt nếu GDI bị chặn."""
    try:
        return capture_virtual_screen()
    except ScreenCaptureError:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            raise
        pm = screen.grabWindow(0)
        if pm.isNull():
            raise
        qimg = pm.toImage().convertToFormat(QImage.Format_RGB888)
        w_px, h_px = qimg.width(), qimg.height()
        bpl = qimg.bytesPerLine()
        buf = np.frombuffer(qimg.constBits(), dtype=np.uint8).reshape((h_px, bpl))
        rgb = np.array(buf[:, :w_px * 3].reshape((h_px, w_px, 3)), dtype=np.uint8, copy=True)
        geo = screen.geometry()
        return rgb, (geo.x(), geo.y(), w_px, h_px)


class ScreenSnipper(QDialog):
    """Hộp thoại modal phủ toàn màn hình để người dùng kéo chọn vùng chụp.

    mode:
      - "image": chọn vùng ảnh mẫu cần tìm (trả về captured_b64, captured_w, captured_h, captured_rect)
      - "region": chọn vùng giới hạn tìm kiếm trên màn hình (trả về captured_rect)
    """

    def __init__(self, screen_rgb: np.ndarray, origin: tuple[int, int, int, int], mode: str = "image", parent=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowModality(Qt.ApplicationModal)
        self.setWindowOpacity(1.0)
        self._rgb = screen_rgb
        self._vx, self._vy, self._vw, self._vh = origin
        self._mode = mode
        self._dragging = False
        self._start = QPoint()
        self._end = QPoint()
        self._cursor: QPoint | None = None
        self._warn_text = ""

        self.captured_b64: str = ""
        self.captured_w: int = 0
        self.captured_h: int = 0
        self.captured_rect: tuple[int, int, int, int] | None = None

        h, w_px, _ = screen_rgb.shape
        qimg = QImage(screen_rgb.data, w_px, h, w_px * 3, QImage.Format_RGB888).copy()
        self._pixmap = QPixmap.fromImage(qimg)

        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        # Đặt kích thước phủ toàn màn hình ảo (theo tọa độ logic Qt).
        vrect = QRect()
        for scr in QGuiApplication.screens():
            vrect = vrect.united(scr.geometry())
        self.setGeometry(vrect if not vrect.isEmpty() else QRect(0, 0, w_px, h))

    def showEvent(self, e):
        super().showEvent(e)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.ActiveWindowFocusReason)

    def _selection_rect(self) -> QRect:
        return QRect(self._start, self._end).normalized()

    def _scale(self) -> tuple[float, float]:
        return self._pixmap.width() / max(1, self.width()), self._pixmap.height() / max(1, self.height())

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._pixmap)
        p.fillRect(self.rect(), QColor(12, 18, 28, 125))

        # Đường chữ thập ngắm theo con trỏ chuột trước khi kéo
        if not self._dragging and self._cursor is not None:
            p.setPen(QPen(QColor(96, 165, 250, 170), 1, Qt.DashLine))
            p.drawLine(self._cursor.x(), 0, self._cursor.x(), self.height())
            p.drawLine(0, self._cursor.y(), self.width(), self._cursor.y())

        # Thanh hướng dẫn nổi phía trên
        if self._warn_text:
            hint = self._warn_text
        elif self._mode == "region":
            hint = "Kéo chuột để chọn vùng tìm kiếm trên màn hình   •   Esc hoặc chuột phải để hủy"
        else:
            hint = "Kéo chuột để chọn vùng hình ảnh cần chụp   •   Esc hoặc chuột phải để hủy"

        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(theme.app_font(10.5, QFont.DemiBold))
        fm = p.fontMetrics()
        bw = fm.horizontalAdvance(hint) + 36
        bx = (self.width() - bw) // 2
        banner = QRectF(bx, 18, bw, 38)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 28, 42, 230))
        p.drawRoundedRect(banner, 10, 10)
        p.setPen(QColor("#FBBF24" if self._warn_text else "#FFFFFF"))
        p.drawText(banner, Qt.AlignCenter, hint)

        if self._dragging:
            sel = self._selection_rect()
            if sel.width() > 1 and sel.height() > 1:
                sx, sy = self._scale()
                src = QRectF(sel.x() * sx, sel.y() * sy, sel.width() * sx, sel.height() * sy)
                p.drawPixmap(QRectF(sel), self._pixmap, src)

                accent = QColor("#22C55E" if self._mode == "region" else "#3B82FF")
                p.setPen(QPen(accent, 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(sel)

                px = self._vx + int(round(sel.left() * sx))
                py = self._vy + int(round(sel.top() * sy))
                pw = max(1, int(round(sel.width() * sx)))
                ph = max(1, int(round(sel.height() * sy)))
                tag = f"{pw} × {ph} px  ({px}, {py})"
                p.setFont(theme.app_font(9, QFont.DemiBold))
                tfm = p.fontMetrics()
                tw = tfm.horizontalAdvance(tag) + 16
                ty = sel.top() - 28 if sel.top() > 64 else sel.bottom() + 6
                tx = max(8, min(sel.left(), self.width() - tw - 8))
                pill = QRectF(tx, ty, tw, 24)
                p.setPen(Qt.NoPen)
                p.setBrush(accent.darker(115))
                p.drawRoundedRect(pill, 6, 6)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(pill, Qt.AlignCenter, tag)

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.reject()
            return
        if e.button() == Qt.LeftButton:
            self._warn_text = ""
            self._dragging = True
            self._start = e.position().toPoint()
            self._end = self._start
            self.update()

    def mouseMoveEvent(self, e):
        pt = e.position().toPoint()
        self._cursor = pt
        if self._dragging:
            self._end = pt
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._dragging:
            return
        self._dragging = False
        sel = self._selection_rect()
        sx, sy = self._scale()
        x1 = max(0, min(self._vw - 1, int(round(sel.left() * sx))))
        y1 = max(0, min(self._vh - 1, int(round(sel.top() * sy))))
        x2 = max(x1, min(self._vw, int(round((sel.right() + 1) * sx))))
        y2 = max(y1, min(self._vh, int(round((sel.bottom() + 1) * sy))))
        if x2 - x1 < 4 or y2 - y1 < 4:
            self._warn_text = "Vùng chọn quá nhỏ — hãy nhấn giữ và kéo chuột tạo hình chữ nhật (Esc để hủy)"
            self.update()
            return
        self.captured_rect = (self._vx + x1, self._vy + y1, x2 - x1, y2 - y1)
        if self._mode == "image":
            crop = self._rgb[y1:y2, x1:x2]
            b64, w_px, h_px = array_to_base64(crop)
            self.captured_b64, self.captured_w, self.captured_h = b64, w_px, h_px
        self.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()
        else:
            super().keyPressEvent(e)
