"""Các widget tùy biến dùng chung: nút thao tác lớn, nút icon, chấm trạng thái,
thông báo nổi (toast), nút chọn tốc độ và ô bắt phím tắt."""
from __future__ import annotations

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt,
                            QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QWidget)

from ui import theme
from ui.icons import draw_icon, make_icon
from utils import winapi as w
from utils.keynames import MODIFIER_VKS, hotkey_text


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


class _HoverMixin:
    def _init_hover(self) -> None:
        self._hover = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_hover)
        self.setAttribute(Qt.WA_Hover, True)
        theme.bus.changed.connect(self.update)

    def _set_hover(self, v) -> None:
        self._hover = float(v)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, e):
        self._animate_hover(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._animate_hover(0.0)
        super().leaveEvent(e)


class ActionButton(_HoverMixin, QAbstractButton):
    """Nút thao tác chính cỡ lớn: icon + nhãn + phím tắt."""

    def __init__(self, icon: str, text: str, variant: str = "neutral", parent=None):
        super().__init__(parent)
        self._icon = icon
        self._variant = variant  # neutral | record | primary
        self._hotkey = ""
        self._active = False
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFont(theme.app_font(10.5, QFont.DemiBold))
        self._init_hover()

    def set_icon_name(self, name: str) -> None:
        self._icon = name
        self.update()

    def set_hotkey(self, text: str) -> None:
        self._hotkey = text
        self.updateGeometry()
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def setText(self, text: str) -> None:  # noqa: N802 - API Qt
        super().setText(text)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        width = 16 + 20 + 9 + fm.horizontalAdvance(self.text()) + 16
        if self._hotkey:
            small = QFontMetrics(theme.app_font(8.5))
            width += 10 + small.horizontalAdvance(self._hotkey) + 12
        return QSize(max(width, 96), 44)

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        enabled = self.isEnabled()
        if not enabled:
            p.setOpacity(0.42)
        pressed = self.isDown()

        if self._variant == "primary":
            bg = _mix(QColor(t["primary"]), QColor(t["primary_hover"]), self._hover)
            fg = QColor(t["on_primary"])
            icon_c = fg
            border = bg
        elif self._variant == "record" and self._active:
            bg = QColor(t["rec"])
            fg = QColor("#FFFFFF")
            icon_c = fg
            border = bg
        else:
            bg = _mix(QColor(t["surface_alt"]), QColor(t["primary_soft"]), self._hover if enabled else 0)
            fg = QColor(t["text"])
            icon_c = QColor(t["rec"]) if self._variant == "record" else QColor(t["primary"]) if self._icon in ("play", "save") else QColor(t["text"])
            border = _mix(QColor(t["border"]), QColor(t["primary_soft"]), self._hover if enabled else 0)
        if pressed:
            bg = bg.darker(108)
        p.setPen(QPen(border, 1))
        p.setBrush(bg)
        p.drawRoundedRect(r, 10, 10)
        if self.hasFocus() and enabled:
            p.setPen(QPen(QColor(t["primary"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 9, 9)

        x = 16.0
        draw_icon(p, self._icon, QRectF(x, (self.height() - 20) / 2, 20, 20), icon_c)
        x += 29
        p.setPen(fg)
        p.setFont(self.font())
        fm = QFontMetrics(self.font())
        text_w = fm.horizontalAdvance(self.text())
        p.drawText(QRectF(x, 0, text_w + 2, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self._hotkey:
            small = theme.app_font(8.5)
            sfm = QFontMetrics(small)
            cw = sfm.horizontalAdvance(self._hotkey) + 12
            cx = x + text_w + 10
            chip = QRectF(cx, (self.height() - 20) / 2, cw, 20)
            chip_c = QColor(fg)
            chip_c.setAlpha(110 if self._variant == "primary" or self._active else 60)
            p.setPen(QPen(chip_c, 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(chip, 5, 5)
            p.setFont(small)
            txt = QColor(fg)
            txt.setAlpha(220 if self._variant == "primary" or self._active else 160)
            p.setPen(txt)
            p.drawText(chip, Qt.AlignCenter, self._hotkey)


class IconButton(_HoverMixin, QAbstractButton):
    """Nút chỉ có icon (thanh tiêu đề, công cụ nhỏ). variant 'danger' cho nút đóng."""

    def __init__(self, icon: str, tooltip: str, variant: str = "plain", size: QSize = QSize(32, 32), parent=None):
        super().__init__(parent)
        self._icon = icon
        self._variant = variant
        self._size = size
        self._badge = False
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedSize(size)
        self._init_hover()

    def set_icon_name(self, name: str) -> None:
        self._icon = name
        self.update()

    def set_badge(self, visible: bool) -> None:
        self._badge = bool(visible)
        self.update()

    def sizeHint(self) -> QSize:
        return self._size

    def paintEvent(self, _):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.38)
        r = QRectF(self.rect())
        if self._variant == "danger":
            hover_bg = QColor(t["rec"])
            icon_c = _mix(QColor(t["muted"]), QColor("#FFFFFF"), self._hover)
            radius = 0
        else:
            hover_bg = QColor(t["primary_soft"])
            icon_c = _mix(QColor(t["muted"]), QColor(t["text"]), self._hover)
            radius = 8
        if self._hover > 0.01 and self.isEnabled():
            bg = QColor(hover_bg)
            bg.setAlphaF(self._hover * (1.0 if not self.isDown() else 0.8))
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1) if radius else r, radius, radius)
        if self.hasFocus():
            p.setPen(QPen(QColor(t["primary"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 8, 8)
        size = 18 if self.height() >= 30 else 16
        draw_icon(p, self._icon, QRectF((r.width() - size) / 2, (r.height() - size) / 2, size, size), icon_c, 1.6)
        if self._badge:
            p.setPen(QPen(QColor(t["surface"]), 1.5))
            p.setBrush(QColor(t["rec"]))
            p.drawEllipse(QPointF(r.width() - 7.5, 7.5), 4.0, 4.0)


class TextIconButton(QPushButton):
    """QPushButton có icon tự đổi màu theo giao diện."""

    def __init__(self, icon: str, text: str, kind: str = "", parent=None):
        super().__init__(text, parent)
        self._icon_name = icon
        self.setProperty("kind", kind)
        self.setCursor(Qt.PointingHandCursor)
        theme.bus.changed.connect(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        kind = self.property("kind")
        key = "on_primary" if kind == "primary" else "rec" if kind == "danger" else "muted"
        self.setIcon(make_icon(self._icon_name, theme.color(key), 16))
        self.setIconSize(QSize(16, 16))


class StatusDot(QWidget):
    """Chấm trạng thái; nhấp nháy nhẹ khi đang ghi hoặc đang phát."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._state = "idle"
        self._pulse = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1100)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_pulse)
        theme.bus.changed.connect(self.update)

    def _on_pulse(self, v):
        self._pulse = float(v)
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        if state in ("recording", "playing"):
            if self._anim.state() != QVariantAnimation.Running:
                self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 0.0
        self.update()

    def paintEvent(self, _):
        t = theme.tokens()
        c = QColor({"recording": t["rec"], "paused": t["warn"], "playing": t["primary"]}.get(self._state, t["faint"]))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        center = QPointF(7, 7)
        if self._state in ("recording", "playing"):
            halo = QColor(c)
            halo.setAlphaF(0.45 * (1 - self._pulse))
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            rad = 3.5 + 3.5 * self._pulse
            p.drawEllipse(center, rad, rad)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(center, 4, 4)


class Toast(QFrame):
    """Thông báo nổi không chặn thao tác, tự ẩn sau vài giây (thay cho hộp thoại)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 10)
        lay.setSpacing(10)
        self._icon = QLabel()
        self._icon.setFixedSize(18, 18)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setMaximumWidth(520)
        self._close = IconButton("close", "Đóng thông báo", size=QSize(24, 24))
        self._close.clicked.connect(self._fade_out)
        lay.addWidget(self._icon, 0, Qt.AlignTop)
        lay.addWidget(self._text, 1)
        lay.addWidget(self._close, 0, Qt.AlignTop)
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(0.0)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(180)
        self._fade.finished.connect(self._on_fade_finished)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._kind = "info"
        self.hide()
        theme.bus.changed.connect(self._restyle)

    def _restyle(self):
        t = theme.tokens()
        accent = {"error": t["rec"], "success": t["ok"], "warning": t["warn"]}.get(self._kind, t["primary"])
        self.setStyleSheet(
            f"#Toast {{ background: {t['surface']}; border: 1px solid {t['border_strong']};"
            f" border-left: 4px solid {accent}; border-radius: 10px; }}"
        )
        icon = {"error": "warning", "warning": "warning", "success": "check"}.get(self._kind, "info")
        self._icon.setPixmap(make_icon(icon, QColor(accent), 18).pixmap(18, 18))

    def show_message(self, text: str, kind: str = "info", msec: int = 3500) -> None:
        self._kind = kind
        self._restyle()
        self._text.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._fade.stop()
        self._fade.setStartValue(self._effect.opacity())
        self._fade.setEndValue(1.0)
        self._fade.start()
        self._timer.start(msec)

    def _fade_out(self):
        self._fade.stop()
        self._fade.setStartValue(self._effect.opacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self):
        if self._effect.opacity() < 0.05:
            self.hide()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        self.adjustSize()
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 56
        self.move(max(8, x), max(8, y))


class Segmented(QWidget):
    """Nhóm nút chọn một (ví dụ tốc độ 0.5x / 1x / 2x / 5x)."""

    changed = Signal(object)

    def __init__(self, options: list[tuple[str, object]], parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._group = QButtonGroup(self)
        self._values = []
        for i, (label, value) in enumerate(options):
            b = QPushButton(label)
            b.setObjectName("Seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("pos", "first" if i == 0 else "last" if i == len(options) - 1 else "mid")
            self._group.addButton(b, i)
            self._values.append(value)
            lay.addWidget(b)
        self._group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))

    def value(self):
        idx = self._group.checkedId()
        return self._values[idx] if idx >= 0 else None

    def set_value(self, value) -> None:
        for i, v in enumerate(self._values):
            if v == value:
                self._group.button(i).setChecked(True)
                return
        self._group.button(1 if len(self._values) > 1 else 0).setChecked(True)


class HotkeyEdit(QLineEdit):
    """Ô bắt phím tắt: nhấn tổ hợp phím để gán; Backspace/Delete để bỏ phím tắt."""

    changed = Signal()

    def __init__(self, mods: int, vk: int, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setCursor(Qt.PointingHandCursor)
        self.mods, self.vk = mods, vk
        self.setPlaceholderText("Nhấn tổ hợp phím…")
        self._refresh()

    def _refresh(self):
        self.setText(hotkey_text(self.mods, self.vk))

    def set_hotkey(self, mods: int, vk: int) -> None:
        self.mods, self.vk = int(mods), int(vk)
        self._refresh()
        self.changed.emit()

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.setText("")

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self._refresh()

    def keyPressEvent(self, e):
        vk = e.nativeVirtualKey()
        if vk in (0x08, 0x2E) and not e.modifiers():
            self.mods, self.vk = 0, 0
            self.changed.emit()
            self.clearFocus()
            return
        if vk == 0x1B and not e.modifiers():
            self.clearFocus()
            return
        if not vk or vk in MODIFIER_VKS:
            return
        mods = 0
        m = e.modifiers()
        if m & Qt.ControlModifier:
            mods |= w.MOD_CONTROL
        if m & Qt.AltModifier:
            mods |= w.MOD_ALT
        if m & Qt.ShiftModifier:
            mods |= w.MOD_SHIFT
        if m & Qt.MetaModifier:
            mods |= w.MOD_WIN
        self.mods, self.vk = mods, vk
        self.changed.emit()
        self.clearFocus()


def vsep() -> QFrame:
    f = QFrame()
    f.setObjectName("VSep")
    f.setFixedHeight(28)
    return f
