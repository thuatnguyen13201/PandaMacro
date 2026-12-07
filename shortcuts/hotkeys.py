"""Phím tắt toàn hệ thống bằng RegisterHotKey.

Chạy trên một luồng riêng có hàng đợi message, hoạt động cả khi cửa sổ
thu nhỏ hoặc ẩn xuống khay. Nếu phím tắt đã bị ứng dụng khác chiếm, Windows
trả lỗi và ta báo lại cho người dùng.
"""
from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal

from utils import winapi as w

WM_APP_APPLY = w.WM_APP + 1

ACTIONS = ("record", "pause", "stop_record", "play", "stop_play")
ACTION_LABELS = {
    "record": "Bắt đầu ghi",
    "pause": "Tạm dừng / Tiếp tục",
    "stop_record": "Dừng ghi",
    "play": "Phát macro",
    "stop_play": "Dừng phát lại",
}
DEFAULT_HOTKEYS = {
    "record": [0, 0x75],      # F6
    "pause": [0, 0x76],       # F7
    "stop_record": [0, 0x77], # F8
    "play": [0, 0x78],        # F9
    "stop_play": [0, 0x79],   # F10
}


class HotkeyManager(QObject):
    triggered = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread: threading.Thread | None = None
        self._tid = 0
        self._ready = threading.Event()
        self._done = threading.Event()
        self._pending: dict[str, tuple[int, int]] = {}
        self._results: dict[str, int] = {}
        self._registered: dict[int, str] = {}
        self.enabled = True

    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="VietMacroHotkeys", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)

    def stop(self) -> None:
        if self._thread and self._tid:
            w.user32.PostThreadMessageW(self._tid, w.WM_QUIT, 0, 0)
            self._thread.join(2.0)
        self._thread = None

    def apply(self, mapping: dict[str, tuple[int, int]]) -> dict[str, int]:
        """Đăng ký lại toàn bộ phím tắt. Trả về {hành động: mã lỗi} cho các phím thất bại."""
        if not self._tid:
            return {a: -1 for a in mapping}
        self._pending = {a: (int(m), int(v)) for a, (m, v) in mapping.items()}
        self._done.clear()
        w.user32.PostThreadMessageW(self._tid, WM_APP_APPLY, 0, 0)
        if not self._done.wait(3.0):
            return {a: -1 for a in mapping}
        return dict(self._results)

    # -- luồng phím tắt ---------------------------------------------------------
    def _run(self) -> None:
        self._tid = w.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        w.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._ready.set()
        while w.user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == w.WM_HOTKEY:
                action = self._registered.get(int(msg.wParam))
                if action and self.enabled:
                    self.triggered.emit(action)
            elif msg.message == WM_APP_APPLY:
                self._do_apply()
        self._unregister_all()
        self._tid = 0

    def _unregister_all(self) -> None:
        for hid in list(self._registered):
            w.user32.UnregisterHotKey(None, hid)
        self._registered.clear()

    def _do_apply(self) -> None:
        self._unregister_all()
        results: dict[str, int] = {}
        # Ưu tiên các phím tắt hệ thống (ACTIONS), sau đó đến phím tắt riêng từng macro ('macro:<id>').
        ordered = [a for a in ACTIONS if a in self._pending] + [k for k in self._pending if k not in ACTIONS]
        for idx, action in enumerate(ordered, start=1):
            mods, vk = self._pending.get(action, (0, 0))
            if not vk:
                continue
            if w.user32.RegisterHotKey(None, idx, mods | w.MOD_NOREPEAT, vk):
                self._registered[idx] = action
            else:
                results[action] = ctypes.get_last_error()
        self._results = results
        self._done.set()
