"""Bộ icon vector tự vẽ bằng QPainter (lưới 24×24), đổi màu theo giao diện.

Không phụ thuộc file ảnh ngoài nên sắc nét ở mọi mức DPI và đóng gói gọn.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF)


def _poly(p: QPainter, *pts) -> None:
    p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in pts]))


def draw_icon(p: QPainter, name: str, rect: QRectF, color: QColor, stroke: float = 1.8) -> None:
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(rect.x(), rect.y())
    s = rect.width() / 24.0
    p.scale(s, s)
    pen = QPen(color, stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    fill = QBrush(color)

    if name == "record":
        p.setPen(Qt.NoPen); p.setBrush(fill)
        p.drawEllipse(QPointF(12, 12), 6.5, 6.5)
    elif name == "pause":
        p.setPen(Qt.NoPen); p.setBrush(fill)
        p.drawRoundedRect(QRectF(6.5, 5, 4, 14), 1.2, 1.2)
        p.drawRoundedRect(QRectF(13.5, 5, 4, 14), 1.2, 1.2)
    elif name == "stop":
        p.setPen(Qt.NoPen); p.setBrush(fill)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2.5, 2.5)
    elif name == "play":
        path = QPainterPath(QPointF(8, 5.5)); path.lineTo(18.5, 12); path.lineTo(8, 18.5); path.closeSubpath()
        p.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)); p.setBrush(fill)
        p.drawPath(path)
    elif name == "save":
        path = QPainterPath(); path.moveTo(5, 4.5); path.lineTo(16, 4.5); path.lineTo(19.5, 8); path.lineTo(19.5, 19.5)
        path.lineTo(4.5, 19.5); path.lineTo(4.5, 5); path.closeSubpath()
        p.drawPath(path)
        _poly(p, (8, 4.8), (8, 9), (15, 9), (15, 4.8))
        p.drawRoundedRect(QRectF(7.5, 13, 9, 6.5), 1, 1)
    elif name == "plus":
        p.drawLine(QPointF(12, 5), QPointF(12, 19)); p.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name == "import":
        p.drawLine(QPointF(12, 4), QPointF(12, 14.5)); _poly(p, (7.5, 10), (12, 14.5), (16.5, 10))
        _poly(p, (4.5, 14.5), (4.5, 19.5), (19.5, 19.5), (19.5, 14.5))
    elif name == "export":
        p.drawLine(QPointF(12, 14.5), QPointF(12, 4)); _poly(p, (7.5, 8.5), (12, 4), (16.5, 8.5))
        _poly(p, (4.5, 14.5), (4.5, 19.5), (19.5, 19.5), (19.5, 14.5))
    elif name == "copy":
        p.drawRoundedRect(QRectF(8.5, 8.5, 11, 11), 2, 2)
        path = QPainterPath(); path.moveTo(4.5, 15); path.lineTo(4.5, 6.5); path.quadTo(4.5, 4.5, 6.5, 4.5); path.lineTo(15, 4.5)
        p.drawPath(path)
    elif name == "trash":
        p.drawLine(QPointF(4.5, 7), QPointF(19.5, 7)); _poly(p, (9, 7), (9, 4.5), (15, 4.5), (15, 7))
        _poly(p, (6.5, 7), (7.5, 19.5), (16.5, 19.5), (17.5, 7))
        p.drawLine(QPointF(10.2, 10.5), QPointF(10.2, 16)); p.drawLine(QPointF(13.8, 10.5), QPointF(13.8, 16))
    elif name == "edit":
        path = QPainterPath(); path.moveTo(15.5, 5); path.lineTo(19, 8.5); path.lineTo(9, 18.5); path.lineTo(5, 19)
        path.lineTo(5.5, 15); path.closeSubpath(); p.drawPath(path)
        p.drawLine(QPointF(13.5, 7), QPointF(17, 10.5))
    elif name == "gear":
        p.drawEllipse(QPointF(12, 12), 3, 3)
        p.drawEllipse(QPointF(12, 12), 6.5, 6.5)
        p.setPen(QPen(color, 2.6, Qt.SolidLine, Qt.RoundCap))
        for i in range(8):
            a = math.radians(i * 45 + 22.5)
            p.drawLine(QPointF(12 + 7.2 * math.cos(a), 12 + 7.2 * math.sin(a)),
                       QPointF(12 + 9 * math.cos(a), 12 + 9 * math.sin(a)))
    elif name == "sun":
        p.drawEllipse(QPointF(12, 12), 3.8, 3.8)
        for i in range(8):
            a = math.radians(i * 45)
            p.drawLine(QPointF(12 + 6.5 * math.cos(a), 12 + 6.5 * math.sin(a)),
                       QPointF(12 + 8.5 * math.cos(a), 12 + 8.5 * math.sin(a)))
    elif name == "moon":
        outer = QPainterPath(); outer.addEllipse(QPointF(12, 12), 7.5, 7.5)
        inner = QPainterPath(); inner.addEllipse(QPointF(16.5, 8.5), 6.2, 6.2)
        p.setPen(Qt.NoPen); p.setBrush(fill); p.drawPath(outer.subtracted(inner))
    elif name == "min":
        p.drawLine(QPointF(6.5, 12), QPointF(17.5, 12))
    elif name == "max":
        p.drawRoundedRect(QRectF(6.5, 6.5, 11, 11), 1.5, 1.5)
    elif name == "restore":
        p.drawRoundedRect(QRectF(6, 9, 9, 9), 1.5, 1.5)
        _poly(p, (9, 9), (9, 6), (18, 6), (18, 15), (15, 15))
    elif name == "close":
        p.drawLine(QPointF(7, 7), QPointF(17, 17)); p.drawLine(QPointF(17, 7), QPointF(7, 17))
    elif name == "up":
        _poly(p, (6.5, 14.5), (12, 9), (17.5, 14.5))
    elif name == "down":
        _poly(p, (6.5, 9.5), (12, 15), (17.5, 9.5))
    elif name == "clock":
        p.drawEllipse(QPointF(12, 12), 8, 8); _poly(p, (12, 7.5), (12, 12), (15, 14))
    elif name == "clock_plus":
        p.drawEllipse(QPointF(11, 12), 7, 7); _poly(p, (11, 8.5), (11, 12), (13.5, 13.5))
        p.drawLine(QPointF(19.5, 3.5), QPointF(19.5, 8.5)); p.drawLine(QPointF(17, 6), QPointF(22, 6))
    elif name == "clear":
        p.drawEllipse(QPointF(12, 12), 8, 8)
        p.drawLine(QPointF(9.2, 9.2), QPointF(14.8, 14.8)); p.drawLine(QPointF(14.8, 9.2), QPointF(9.2, 14.8))
    elif name == "mouse":
        p.drawRoundedRect(QRectF(7, 3.5, 10, 17), 5, 5); p.drawLine(QPointF(12, 7), QPointF(12, 10))
    elif name == "keyboard":
        p.drawRoundedRect(QRectF(3, 6.5, 18, 11), 2.2, 2.2)
        p.setPen(QPen(color, 2.0, Qt.SolidLine, Qt.RoundCap))
        for x in (7, 10, 13, 16):
            p.drawPoint(QPointF(x, 10))
        p.setPen(pen); p.drawLine(QPointF(8.5, 14), QPointF(15.5, 14))
    elif name == "wheel":
        p.drawRoundedRect(QRectF(7, 3.5, 10, 17), 5, 5)
        _poly(p, (10, 9), (12, 7), (14, 9)); _poly(p, (10, 13), (12, 15), (14, 13))
    elif name == "search":
        p.drawEllipse(QPointF(10.5, 10.5), 5.5, 5.5); p.drawLine(QPointF(14.5, 14.5), QPointF(19, 19))
    elif name == "check":
        _poly(p, (5.5, 12.5), (10, 17), (18.5, 7.5))
    elif name == "info":
        p.drawEllipse(QPointF(12, 12), 8, 8); p.drawLine(QPointF(12, 11), QPointF(12, 16))
        p.setPen(QPen(color, 2.4, Qt.SolidLine, Qt.RoundCap)); p.drawPoint(QPointF(12, 8))
    elif name == "warning":
        path = QPainterPath(QPointF(12, 4)); path.lineTo(20.5, 19); path.lineTo(3.5, 19); path.closeSubpath()
        p.drawPath(path); p.drawLine(QPointF(12, 10), QPointF(12, 13.5))
        p.setPen(QPen(color, 2.4, Qt.SolidLine, Qt.RoundCap)); p.drawPoint(QPointF(12, 16.3))
    elif name == "image":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.2, 2.2)
        p.drawEllipse(QPointF(9, 9.2), 1.6, 1.6)
        _poly(p, (4.5, 17), (9.5, 12.2), (13, 15.5), (16, 12.8), (19.5, 16.5))
    elif name == "crop":
        _poly(p, (7, 3.5), (7, 17), (20.5, 17))
        _poly(p, (3.5, 7), (17, 7), (17, 20.5))
    elif name == "window":
        p.drawRoundedRect(QRectF(3.5, 4.5, 17, 15), 2.2, 2.2)
        p.drawLine(QPointF(3.5, 9), QPointF(20.5, 9))
        p.setPen(QPen(color, 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawPoint(QPointF(6.5, 6.8)); p.drawPoint(QPointF(9.5, 6.8))
    elif name == "eye":
        path = QPainterPath(QPointF(2.5, 12))
        path.quadTo(QPointF(12, 4.5), QPointF(21.5, 12))
        path.quadTo(QPointF(12, 19.5), QPointF(2.5, 12))
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 2.8, 2.8)
    elif name == "paste":
        p.drawRoundedRect(QRectF(5, 5.5, 14, 15), 2, 2)
        p.drawRoundedRect(QRectF(8.5, 3, 7, 4), 1.2, 1.2)
        p.drawLine(QPointF(8.5, 11.5), QPointF(15.5, 11.5))
        p.drawLine(QPointF(8.5, 15), QPointF(13.5, 15))
    elif name == "target":
        p.drawEllipse(QPointF(12, 12), 6.5, 6.5)
        p.drawLine(QPointF(12, 2.5), QPointF(12, 7.2))
        p.drawLine(QPointF(12, 16.8), QPointF(12, 21.5))
        p.drawLine(QPointF(2.5, 12), QPointF(7.2, 12))
        p.drawLine(QPointF(16.8, 12), QPointF(21.5, 12))
        p.setPen(Qt.NoPen); p.setBrush(fill)
        p.drawEllipse(QPointF(12, 12), 1.8, 1.8)
    elif name == "text":
        p.drawLine(QPointF(5.5, 6), QPointF(18.5, 6))
        p.drawLine(QPointF(12, 6), QPointF(12, 19))
        p.drawLine(QPointF(9, 19), QPointF(15, 19))
    elif name == "broom":
        p.drawLine(QPointF(14.5, 4), QPointF(10.5, 11))
        path = QPainterPath(QPointF(6.5, 11)); path.lineTo(15.5, 11); path.lineTo(18.5, 19.5); path.lineTo(4.5, 19.5); path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(9, 15.5), QPointF(8, 19.5)); p.drawLine(QPointF(13, 15.5), QPointF(14, 19.5))
    elif name == "update":
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 35 * 16, 250 * 16)
        _poly(p, (16.2, 4.5), (19.5, 5.2), (18.4, 8.6))
        p.drawLine(QPointF(12, 15.5), QPointF(12, 9.5))
        _poly(p, (9.5, 12), (12, 9.5), (14.5, 12))
    elif name == "undo":
        _poly(p, (8.5, 6), (4.5, 10), (8.5, 14))
        path = QPainterPath(QPointF(5, 10))
        path.lineTo(14.5, 10)
        path.cubicTo(18.8, 10, 19.5, 17.5, 14.5, 18)
        path.lineTo(9, 18)
        p.drawPath(path)
    elif name == "redo":
        _poly(p, (15.5, 6), (19.5, 10), (15.5, 14))
        path = QPainterPath(QPointF(19, 10))
        path.lineTo(9.5, 10)
        path.cubicTo(5.2, 10, 4.5, 17.5, 9.5, 18)
        path.lineTo(15, 18)
        p.drawPath(path)
    elif name == "branch":
        p.drawEllipse(QPointF(6.5, 6), 2.1, 2.1)
        p.drawEllipse(QPointF(6.5, 18), 2.1, 2.1)
        p.drawEllipse(QPointF(17.5, 12), 2.1, 2.1)
        p.drawLine(QPointF(6.5, 8.2), QPointF(6.5, 15.8))
        path = QPainterPath(QPointF(8.6, 6.2))
        path.cubicTo(13, 6.2, 13, 12, 15.3, 12)
        p.drawPath(path)
    elif name == "end":
        p.drawLine(QPointF(4.5, 12), QPointF(15, 12))
        _poly(p, (11, 7.5), (15.5, 12), (11, 16.5))
        p.drawLine(QPointF(18.5, 6), QPointF(18.5, 18))
    p.restore()


@lru_cache(maxsize=512)
def _icon_cached(name: str, color: str, size: int) -> QIcon:
    icon = QIcon()
    for scale in (1, 2):
        pm = QPixmap(size * scale, size * scale)
        pm.fill(Qt.transparent)
        pm.setDevicePixelRatio(scale)
        p = QPainter(pm)
        draw_icon(p, name, QRectF(0, 0, size, size), QColor(color))
        p.end()
        icon.addPixmap(pm)
    return icon


def make_icon(name: str, color: QColor | str, size: int = 18) -> QIcon:
    return _icon_cached(name, QColor(color).name(QColor.HexArgb), size)


def draw_logo(p: QPainter, rect: QRectF) -> None:
    """Logo Panda Macro: nền xanh dương bo góc, khuôn mặt gấu trúc tối giản và chấm ghi đỏ."""
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(rect.x(), rect.y())
    s = rect.width() / 24.0
    p.scale(s, s)
    grad = QLinearGradient(0, 0, 24, 24)
    grad.setColorAt(0.0, QColor("#2F7BFF"))
    grad.setColorAt(1.0, QColor("#153FB0"))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0.5, 0.5, 23, 23), 6, 6)
    # Hai tai gấu trúc màu tối
    p.setBrush(QColor("#141B29"))
    p.drawEllipse(QPointF(6.5, 7.2), 2.7, 2.7)
    p.drawEllipse(QPointF(17.5, 7.2), 2.7, 2.7)
    # Mặt gấu trúc trắng
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(12, 13.0), 6.8, 5.9)
    # Hai mắt gấu trúc
    p.setBrush(QColor("#141B29"))
    p.save(); p.translate(9.3, 12.2); p.rotate(-18); p.drawEllipse(QPointF(0, 0), 1.9, 1.45); p.restore()
    p.save(); p.translate(14.7, 12.2); p.rotate(18); p.drawEllipse(QPointF(0, 0), 1.9, 1.45); p.restore()
    # Đốm sáng mắt
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QPointF(9.6, 11.8), 0.55, 0.55)
    p.drawEllipse(QPointF(14.4, 11.8), 0.55, 0.55)
    # Mũi
    p.setBrush(QColor("#141B29"))
    p.drawEllipse(QPointF(12, 14.9), 1.25, 0.85)
    # Chấm đỏ nhỏ đặc trưng ghi macro
    p.setPen(QPen(QColor("#FFFFFF"), 1.2))
    p.setBrush(QColor("#FF4B52"))
    p.drawEllipse(QPointF(19.2, 4.8), 2.4, 2.4)
    p.restore()


def logo_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    draw_logo(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def logo_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(size))
    return icon
