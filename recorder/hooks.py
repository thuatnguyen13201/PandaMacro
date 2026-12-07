"""Luồng hook bàn phím / chuột cấp thấp (WH_KEYBOARD_LL, WH_MOUSE_LL).

Hook chạy trên một luồng riêng có vòng lặp message để không phụ thuộc vào
luồng giao diện: giao diện có bận vẽ cũng không làm chuột/bàn phím bị trễ.
Callback phải xử lý thật nhanh (Windows sẽ bỏ qua hook nếu chậm quá ~300 ms).
"""
from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable, Optional

from utils import winapi as w
from utils.paths import APP_NAME

log = logging.getLogger(APP_NAME)

# on_keyboard(msg, vk, scan, flags) ; on_mouse(msg, x, y, mouse_data, flags)
KeyboardCallback = Callable[[int, int, int, int], None]
MouseCallback = Callable[[int, int, int, int, int], None]


class HookError(RuntimeError):
    pass


class LowLevelHookThread(threading.Thread):
    def __init__(self, on_keyboard: Optional[KeyboardCallback] = None,
                 on_mouse: Optional[MouseCallback] = None, name: str = "VietMacroHook",
                 ignore_own_signature: bool = False):
        super().__init__(daemon=True, name=name)
        self._on_keyboard = on_keyboard
        self._on_mouse = on_mouse
        self._ignore_own_signature = ignore_own_signature
        self._thread_id = 0
        self._ready = threading.Event()
        self._hooks: list[int] = []
        self._err_logged = 0
        self.error: Optional[str] = None
        # Giữ tham chiếu tới callback ctypes để không bị thu gom rác.
        self._kb_proc = w.HOOKPROC(self._keyboard_proc)
        self._ms_proc = w.HOOKPROC(self._mouse_proc)

    # -- vòng đời ---------------------------------------------------------------
    def start_and_wait(self, timeout: float = 3.0) -> None:
        self.start()
        if not self._ready.wait(timeout):
            raise HookError("Hết thời gian chờ khởi tạo hook bàn phím/chuột.")
        if self.error:
            raise HookError(self.error)

    def stop(self, timeout: float = 2.0) -> None:
        if self._thread_id and self.is_alive():
            w.user32.PostThreadMessageW(self._thread_id, w.WM_QUIT, 0, 0)
            self.join(timeout)

    def run(self) -> None:
        self._thread_id = w.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        # Tạo hàng đợi message cho luồng trước khi người khác PostThreadMessage.
        w.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        hmod = w.kernel32.GetModuleHandleW(None)
        try:
            if self._on_keyboard:
                self._install(w.WH_KEYBOARD_LL, self._kb_proc, hmod)
            if self._on_mouse:
                self._install(w.WH_MOUSE_LL, self._ms_proc, hmod)
        except OSError as exc:
            self.error = str(exc)
            self._unhook_all()
            self._ready.set()
            return
        self._ready.set()
        while True:
            res = w.user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if res == 0 or res == -1:
                break
        self._unhook_all()

    def _install(self, kind: int, proc, hmod) -> None:
        # Với WH_KEYBOARD_LL / WH_MOUSE_LL, hMod=None là chuẩn trên Windows 10/11 (cả khi đóng gói PyInstaller).
        handle = w.user32.SetWindowsHookExW(kind, proc, None, 0)
        if not handle and hmod:
            handle = w.user32.SetWindowsHookExW(kind, proc, hmod, 0)
        if not handle:
            err = ctypes.get_last_error()
            raise OSError(f"Windows từ chối cài hook (mã lỗi {err}).")
        self._hooks.append(handle)

    def _unhook_all(self) -> None:
        for h in self._hooks:
            w.user32.UnhookWindowsHookEx(h)
        self._hooks.clear()

    def _log_hook_error(self, label: str, exc: Exception) -> None:
        if self._err_logged < 10:
            self._err_logged += 1
            log.exception("Lỗi trong callback %s: %s", label, exc)

    # -- callback ---------------------------------------------------------------
    def _keyboard_proc(self, n_code, w_param, l_param):
        if n_code == w.HC_ACTION:
            try:
                kb = w.KBDLLHOOKSTRUCT.from_address(l_param)
                if not (self._ignore_own_signature and kb.dwExtraInfo == w.VIETMACRO_SIGNATURE):
                    self._on_keyboard(int(w_param), kb.vkCode, kb.scanCode, kb.flags)
            except Exception as exc:  # không bao giờ để ngoại lệ thoát khỏi hook
                self._log_hook_error("keyboard", exc)
        return w.user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _mouse_proc(self, n_code, w_param, l_param):
        if n_code == w.HC_ACTION:
            try:
                ms = w.MSLLHOOKSTRUCT.from_address(l_param)
                if not (self._ignore_own_signature and ms.dwExtraInfo == w.VIETMACRO_SIGNATURE):
                    self._on_mouse(int(w_param), ms.pt.x, ms.pt.y, ms.mouseData, ms.flags)
            except Exception as exc:
                self._log_hook_error("mouse", exc)
        return w.user32.CallNextHookEx(None, n_code, w_param, l_param)
