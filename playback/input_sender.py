"""Giả lập thao tác chuột / bàn phím bằng SendInput.

Theo dõi các phím và nút chuột đang được giữ để luôn có thể nhả hết
(release_all) khi dừng, tạm dừng hoặc gặp lỗi -> không để kẹt phím/chuột.
"""
from __future__ import annotations

import ctypes

from utils import winapi as w

_BUTTON_FLAGS = {
    "left": (w.MOUSEEVENTF_LEFTDOWN, w.MOUSEEVENTF_LEFTUP, 0),
    "right": (w.MOUSEEVENTF_RIGHTDOWN, w.MOUSEEVENTF_RIGHTUP, 0),
    "middle": (w.MOUSEEVENTF_MIDDLEDOWN, w.MOUSEEVENTF_MIDDLEUP, 0),
    "x1": (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, 1),
    "x2": (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, 2),
}


class InputBlockedError(RuntimeError):
    """SendInput bị Windows từ chối (thường do UIPI / quyền quản trị)."""


class InputSender:
    def __init__(self) -> None:
        self._keys: dict[int, tuple[int, int]] = {}  # vk -> (scan, ext) đang giữ
        self._buttons: set[str] = set()
        self._suspended_keys: dict[int, tuple[int, int]] = {}
        self._suspended_buttons: set[str] = set()

    # -- tầng thấp ----------------------------------------------------------------
    @staticmethod
    def _send(*inputs: w.INPUT) -> None:
        arr = (w.INPUT * len(inputs))(*inputs)
        sent = w.user32.SendInput(len(inputs), arr, ctypes.sizeof(w.INPUT))
        if sent != len(inputs):
            raise InputBlockedError(ctypes.get_last_error())

    @staticmethod
    def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> w.INPUT:
        inp = w.INPUT(type=w.INPUT_MOUSE)
        inp.mi = w.MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, w.VIETMACRO_SIGNATURE)
        return inp

    @staticmethod
    def _key(vk: int, scan: int, flags: int) -> w.INPUT:
        inp = w.INPUT(type=w.INPUT_KEYBOARD)
        inp.ki = w.KEYBDINPUT(vk & 0xFFFF, scan & 0xFFFF, flags, 0, w.VIETMACRO_SIGNATURE)
        return inp

    @staticmethod
    def _normalize(x: int, y: int) -> tuple[int, int, int, int]:
        vx, vy, vw, vh = w.virtual_screen()
        x = min(max(x, vx), vx + vw - 1)
        y = min(max(y, vy), vy + vh - 1)
        # Công thức làm tròn lên đảm bảo Windows ánh xạ ngược về đúng điểm ảnh.
        nx = ((x - vx) * 65536 + vw - 1) // vw
        ny = ((y - vy) * 65536 + vh - 1) // vh
        return min(nx, 65535), min(ny, 65535), x, y

    # -- thao tác -----------------------------------------------------------------
    def move(self, x: int, y: int) -> None:
        nx, ny, cx, cy = self._normalize(int(x), int(y))
        self._send(self._mouse(w.MOUSEEVENTF_MOVE | w.MOUSEEVENTF_ABSOLUTE | w.MOUSEEVENTF_VIRTUALDESK, nx, ny))

    def button(self, button: str, down: bool, x: int, y: int) -> None:
        down_flag, up_flag, data = _BUTTON_FLAGS.get(button, _BUTTON_FLAGS["left"])
        nx, ny, cx, cy = self._normalize(int(x), int(y))
        flags = w.MOUSEEVENTF_MOVE | w.MOUSEEVENTF_ABSOLUTE | w.MOUSEEVENTF_VIRTUALDESK
        flags |= down_flag if down else up_flag
        self._send(self._mouse(flags, nx, ny, data))
        if down:
            self._buttons.add(button)
        else:
            self._buttons.discard(button)

    def wheel(self, delta: int, horizontal: bool, x: int, y: int) -> None:
        self.move(x, y)
        self._send(self._mouse(w.MOUSEEVENTF_HWHEEL if horizontal else w.MOUSEEVENTF_WHEEL, data=int(delta)))

    def key(self, vk: int, scan: int, ext: int, down: bool) -> None:
        flags = (w.KEYEVENTF_EXTENDEDKEY if ext else 0) | (0 if down else w.KEYEVENTF_KEYUP)
        if not scan:
            scan = w.user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
        self._send(self._key(vk, scan, flags))
        if down:
            self._keys[vk] = (scan, ext)
        else:
            self._keys.pop(vk, None)

    def type_text(self, text: str) -> None:
        """Gõ chuỗi văn bản Unicode (hỗ trợ đầy đủ tiếng Việt có dấu) qua KEYEVENTF_UNICODE."""
        inputs: list[w.INPUT] = []
        for ch in text:
            if ch == "\r":
                continue
            if ch == "\n":
                sc = w.user32.MapVirtualKeyW(0x0D, 0)
                inputs.append(self._key(0x0D, sc, 0))
                inputs.append(self._key(0x0D, sc, w.KEYEVENTF_KEYUP))
                continue
            # Mã hóa UTF-16LE hỗ trợ cả ký tự mở rộng (emoji/surrogate pairs)
            u16 = ch.encode("utf-16-le")
            for i in range(0, len(u16), 2):
                code = u16[i] | (u16[i + 1] << 8)
                inputs.append(self._key(0, code, w.KEYEVENTF_UNICODE))
                inputs.append(self._key(0, code, w.KEYEVENTF_UNICODE | w.KEYEVENTF_KEYUP))
        # Gửi từng lô nhỏ (tối đa 40 sự kiện) để ứng dụng đích nhận kịp không rơi ký tự
        for i in range(0, len(inputs), 40):
            self._send(*inputs[i:i + 40])

    # -- an toàn ------------------------------------------------------------------
    def release_all(self) -> None:
        """Nhả mọi phím/nút đang giữ. Không ném lỗi (dùng trong finally)."""
        for vk, (scan, ext) in list(self._keys.items()):
            try:
                self.key(vk, scan, ext, False)
            except Exception:
                pass
        self._keys.clear()
        for button in list(self._buttons):
            down_flag, up_flag, data = _BUTTON_FLAGS[button]
            try:
                self._send(self._mouse(up_flag, data=data))
            except Exception:
                pass
        self._buttons.clear()

    def suspend(self) -> None:
        """Tạm dừng: nhả phím đang giữ nhưng nhớ lại để nhấn lại khi tiếp tục."""
        self._suspended_keys = dict(self._keys)
        self._suspended_buttons = set(self._buttons)
        self.release_all()

    def restore(self) -> None:
        for vk, (scan, ext) in self._suspended_keys.items():
            self.key(vk, scan, ext, True)
        x, y = w.cursor_pos()
        for button in self._suspended_buttons:
            self.button(button, True, x, y)
        self._suspended_keys = {}
        self._suspended_buttons = set()

    @property
    def holding_anything(self) -> bool:
        return bool(self._keys or self._buttons)
