"""Bộ máy ghi thao tác chuột và bàn phím.

Mỗi sự kiện được lưu thành dict gọn nhẹ:
    {"t": loại, "d": độ trễ so với sự kiện trước (ms), ...dữ liệu}
Loại: move, md (nhấn chuột), mu (thả chuột), wheel, kd (nhấn phím), ku (thả phím), app.

Luồng hook chỉ đẩy sự kiện thô vào hàng đợi (< 2 µs) để không bao giờ bị Windows
gỡ hook do timeout; luồng xử lý riêng đọc hàng đợi, lọc và gắn tên ứng dụng.
"""
from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from typing import Iterable, Optional

from recorder.hooks import HookError, LowLevelHookThread
from utils import winapi as w
from utils.paths import APP_NAME

log = logging.getLogger(APP_NAME)

VK_PACKET = 0xE7  # Gói Unicode do bộ gõ tiếng Việt tạo ra (không phải phím vật lý)
_BUTTON_DOWN = {w.WM_LBUTTONDOWN: "left", w.WM_RBUTTONDOWN: "right", w.WM_MBUTTONDOWN: "middle"}
_BUTTON_UP = {w.WM_LBUTTONUP: "left", w.WM_RBUTTONUP: "right", w.WM_MBUTTONUP: "middle"}
_MOD_VKS = {
    w.MOD_CONTROL: (0x11,),
    w.MOD_SHIFT: (0x10,),
    w.MOD_ALT: (0x12,),
    w.MOD_WIN: (0x5B, 0x5C),
}


def _current_mod_mask() -> int:
    mask = 0
    for flag, vks in _MOD_VKS.items():
        if any(w.key_is_down(v) for v in vks):
            mask |= flag
    return mask


class Recorder:
    """Ghi thao tác toàn hệ thống. An toàn luồng: hook và xử lý tách luồng riêng."""

    def __init__(self) -> None:
        self.record_moves = True
        self.move_interval_ms = 8.0
        self.skip_password_fields = True
        self.ignore_own_window = True
        # Mặc định True để hỗ trợ AnyDesk, UltraViewer, TeamViewer, Remote Desktop & driver chuột.
        self.record_injected = True
        self.track_apps = True
        self.hotkeys: list[tuple[int, int]] = []  # (mods, vk) cần loại khỏi bản ghi

        self._lock = threading.Lock()
        self._events: list[dict] = []
        self._thread: Optional[LowLevelHookThread] = None
        self._worker: Optional[threading.Thread] = None
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._paused = False
        self._last_t: Optional[float] = None
        self._last_move_t = 0.0
        self._pending_move: Optional[tuple[int, int, float]] = None
        self._pressed_keys: set[int] = set()
        self._pressed_buttons: set[str] = set()
        self._pid_exe: dict[int, str] = {}
        self._hwnd_meta: dict[int, tuple[int, str, str, str]] = {}
        self._active_hwnd = 0
        self._active_app: Optional[tuple[str, str, str]] = None  # (exe_low, cls_low, title)
        self._active_rect: Optional[tuple[int, int, int, int]] = None
        self._window_provider = None  # dùng cho kiểm thử: fn(kind, x, y) -> dict | None
        self.suppressed_password_keys = 0
        self.stats: dict[str, int] = {
            "raw": 0, "ignored_own": 0, "ignored_injected": 0, "dropped_trailing_moves": 0,
        }
        self.started_at = 0.0
        self._active_time = 0.0
        self._resumed_at = 0.0

    # -- trạng thái -----------------------------------------------------------
    @property
    def is_recording(self) -> bool:
        return self._thread is not None

    @property
    def is_paused(self) -> bool:
        return self._paused

    def elapsed(self) -> float:
        """Thời gian ghi thực tế (giây), không tính lúc tạm dừng."""
        if not self.is_recording:
            return self._active_time
        if self._paused:
            return self._active_time
        return self._active_time + (time.perf_counter() - self._resumed_at)

    def count(self) -> int:
        return len(self._events)

    def events_since(self, index: int) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self._events[index:]]

    # -- điều khiển -----------------------------------------------------------
    def configure(self, *, record_moves: bool, move_interval_ms: float, skip_password_fields: bool,
                  ignore_own_window: bool, record_injected: bool, hotkeys: Iterable[tuple[int, int]],
                  track_apps: bool = True) -> None:
        self.record_moves = record_moves
        self.move_interval_ms = max(0.0, float(move_interval_ms))
        self.skip_password_fields = skip_password_fields
        self.ignore_own_window = ignore_own_window
        self.record_injected = record_injected
        self.track_apps = track_apps
        self.hotkeys = [(m, v) for m, v in hotkeys if v]

    def start(self) -> None:
        if self.is_recording:
            return
        with self._lock:
            self._events = []
        self._queue = queue.SimpleQueue()
        self._paused = False
        self._last_t = None
        self._last_move_t = 0.0
        self._pending_move = None
        self._pressed_keys.clear()
        self._pressed_buttons.clear()
        self._pid_exe.clear()
        self._hwnd_meta.clear()
        self._active_hwnd = 0
        self._active_app = None
        self._active_rect = None
        self.suppressed_password_keys = 0
        self.stats = {"raw": 0, "ignored_own": 0, "ignored_injected": 0, "dropped_trailing_moves": 0}
        self.started_at = time.time()
        self._active_time = 0.0
        self._resumed_at = time.perf_counter()

        worker = threading.Thread(target=self._run_worker, name="VietMacroRecWorker", daemon=True)
        worker.start()
        self._worker = worker

        thread = LowLevelHookThread(
            self._hook_key, self._hook_mouse, name="VietMacroRecorder", ignore_own_signature=True,
        )
        try:
            thread.start_and_wait()
        except HookError:
            thread.stop()
            self._queue.put(None)
            worker.join(1.0)
            self._worker = None
            raise
        self._thread = thread

    def pause(self) -> None:
        if self.is_recording and not self._paused:
            self._active_time += time.perf_counter() - self._resumed_at
            self._paused = True
            self._pending_move = None

    def resume(self) -> None:
        if self.is_recording and self._paused:
            now = time.perf_counter()
            self._resumed_at = now
            # Bỏ qua khoảng thời gian tạm dừng: sự kiện kế tiếp tính trễ từ lúc tiếp tục.
            self._last_t = now
            self._paused = False

    def stop(self) -> list[dict]:
        """Dừng ghi, giải phóng hook, xử lý nốt hàng đợi và trả về danh sách sự kiện."""
        thread, self._thread = self._thread, None
        if thread is None:
            return []
        if not self._paused:
            self._active_time += time.perf_counter() - self._resumed_at
        thread.stop()
        worker, self._worker = self._worker, None
        if worker is not None:
            self._queue.put(None)
            worker.join(2.0)
        self._paused = False
        with self._lock:
            events = self._events
            self._events = []
        # Bỏ các lần di chuyển chuột ở cuối (thường là lúc rê chuột tới nút Dừng).
        dropped = 0
        while events and events[-1]["t"] == "move":
            events.pop()
            dropped += 1
        self.stats["dropped_trailing_moves"] = dropped
        if events:
            events[0]["d"] = 0.0
        return events

    # -- luồng hook siêu nhẹ (< 2 µs) & luồng worker xử lý ----------------------
    def _hook_key(self, msg: int, vk: int, scan: int, flags: int) -> None:
        self._queue.put(("k", msg, vk, scan, flags, _current_mod_mask(), time.perf_counter()))

    def _hook_mouse(self, msg: int, x: int, y: int, data: int, flags: int) -> None:
        self._queue.put(("m", msg, x, y, data, flags, time.perf_counter()))

    def _run_worker(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                break
            try:
                if item[0] == "k":
                    _, msg, vk, scan, flags, mod_mask, t = item
                    self._on_key(msg, vk, scan, flags, t=t, mod_mask=mod_mask)
                else:
                    _, msg, x, y, data, flags, t = item
                    self._on_mouse(msg, x, y, data, flags, t=t)
            except Exception as exc:
                log.exception("Lỗi xử lý sự kiện ghi: %s", exc)

    # -- xử lý sự kiện ----------------------------------------------------------
    def _resolve_window(self, kind: str, x: int = 0, y: int = 0) -> Optional[dict]:
        """Lấy thông tin cửa sổ đích có dùng cache."""
        if not self.track_apps:
            return None
        if self._window_provider is not None:
            return self._window_provider(kind, x, y)
        hwnd = w.root_window_at(x, y) if kind == "mouse" else w.foreground_root_window()
        if not hwnd:
            return None
        meta = self._hwnd_meta.get(hwnd)
        if meta is None:
            pid = w.window_pid(hwnd)
            if not pid or (self.ignore_own_window and pid == w.OWN_PID):
                return None
            exe = self._pid_exe.get(pid)
            if exe is None:
                exe = w.process_exe_name(pid)
                self._pid_exe[pid] = exe
            if not exe:
                return None
            title = w.window_title(hwnd)
            cls = w.window_class(hwnd)
            meta = (pid, exe, title, cls)
            if len(self._hwnd_meta) > 256:
                self._hwnd_meta.clear()
            self._hwnd_meta[hwnd] = meta
        pid, exe, title, cls = meta
        if self.ignore_own_window and pid == w.OWN_PID:
            return None
        rect = w.window_rect(hwnd)
        return {"hwnd": hwnd, "exe": exe, "title": title, "cls": cls, "rect": rect}

    def _track_app(self, kind: str, t: float, x: int = 0, y: int = 0) -> Optional[tuple[int, int, int, int]]:
        """Nếu người dùng chuyển sang ứng dụng/cửa sổ khác, chèn sự kiện 'app'."""
        info = self._resolve_window(kind, x, y)
        if not info:
            return None
        hwnd = info["hwnd"]
        exe = info["exe"]
        title = info.get("title", "")
        cls = info.get("cls", "")
        rect = info.get("rect")
        key = (exe.lower(), cls.lower(), title)
        if hwnd != self._active_hwnd and key != self._active_app:
            self._active_hwnd = hwnd
            self._active_app = key
            self._active_rect = rect
            self._append({"t": "app", "exe": exe, "title": title[:120], "cls": cls[:80]}, t)
        else:
            self._active_hwnd = hwnd
            self._active_rect = rect
        return rect

    def _append(self, ev: dict, t: float) -> None:
        with self._lock:
            if self._pending_move is not None and ev["t"] not in ("move", "app"):
                px, py, pt = self._pending_move
                self._pending_move = None
                mv = {"t": "move", "x": px, "y": py}
                if self._active_rect:
                    mv["rx"] = px - self._active_rect[0]
                    mv["ry"] = py - self._active_rect[1]
                self._push(mv, pt)
            self._push(ev, t)

    def _push(self, ev: dict, t: float) -> None:
        ev["d"] = 0.0 if self._last_t is None else round(max(0.0, (t - self._last_t) * 1000.0), 1)
        self._last_t = t
        self._events.append(ev)

    def _hotkey_match(self, vk: int, mod_mask: Optional[int] = None) -> bool:
        mask = _current_mod_mask() if mod_mask is None else mod_mask
        for mods, hvk in self.hotkeys:
            if vk == hvk and mods == mask:
                return True
        return False

    def _on_key(self, msg: int, vk: int, scan: int, flags: int,
                t: Optional[float] = None, mod_mask: Optional[int] = None) -> None:
        if t is None:
            t = time.perf_counter()
        self.stats["raw"] += 1
        if vk == VK_PACKET or not 0 < vk < 256:
            return
        if (flags & w.LLKHF_INJECTED) and not self.record_injected:
            self.stats["ignored_injected"] += 1
            return
        ext = 1 if flags & w.LLKHF_EXTENDED else 0
        if msg in (w.WM_KEYDOWN, w.WM_SYSKEYDOWN):
            if self._paused or self._hotkey_match(vk, mod_mask):
                return
            if self.ignore_own_window and w.is_own_window_foreground():
                self.stats["ignored_own"] += 1
                return
            if self.skip_password_fields and w.is_password_field_focused():
                self.suppressed_password_keys += 1
                return
            self._pressed_keys.add(vk)
            self._track_app("key", t)
            self._append({"t": "kd", "vk": vk, "sc": scan, "ext": ext}, t)
        elif msg in (w.WM_KEYUP, w.WM_SYSKEYUP):
            # Chỉ ghi thả phím nếu đã ghi lần nhấn tương ứng -> không bao giờ kẹt phím.
            if vk in self._pressed_keys:
                self._pressed_keys.discard(vk)
                self._append({"t": "ku", "vk": vk, "sc": scan, "ext": ext}, t)

    def _on_mouse(self, msg: int, x: int, y: int, data: int, flags: int,
                  t: Optional[float] = None) -> None:
        if t is None:
            t = time.perf_counter()
        self.stats["raw"] += 1
        if (flags & w.LLMHF_INJECTED) and not self.record_injected:
            self.stats["ignored_injected"] += 1
            return
        if msg == w.WM_MOUSEMOVE:
            if self._paused or not self.record_moves:
                return
            if (t - self._last_move_t) * 1000.0 < self.move_interval_ms:
                self._pending_move = (x, y, t)  # giữ lại vị trí cuối, sẽ chèn trước sự kiện kế tiếp
                return
            if self.ignore_own_window and w.is_own_window_at(x, y):
                self._pending_move = None
                self.stats["ignored_own"] += 1
                return
            self._last_move_t = t
            with self._lock:
                self._pending_move = None
                mv = {"t": "move", "x": x, "y": y}
                if self._active_rect:
                    mv["rx"] = x - self._active_rect[0]
                    mv["ry"] = y - self._active_rect[1]
                self._push(mv, t)
            return

        button = _BUTTON_DOWN.get(msg)
        if button is None and msg == w.WM_XBUTTONDOWN:
            button = "x1" if (data >> 16) & 0xFFFF == 1 else "x2"
        if button is not None:
            if self._paused:
                return
            if self.ignore_own_window and w.is_own_window_at(x, y):
                self.stats["ignored_own"] += 1
                return
            rect = self._track_app("mouse", t, x, y)
            self._pressed_buttons.add(button)
            ev = {"t": "md", "b": button, "x": x, "y": y}
            if rect:
                ev["rx"] = x - rect[0]
                ev["ry"] = y - rect[1]
            self._append(ev, t)
            return

        button = _BUTTON_UP.get(msg)
        if button is None and msg == w.WM_XBUTTONUP:
            button = "x1" if (data >> 16) & 0xFFFF == 1 else "x2"
        if button is not None:
            if button in self._pressed_buttons:
                self._pressed_buttons.discard(button)
                ev = {"t": "mu", "b": button, "x": x, "y": y}
                if self._active_rect:
                    ev["rx"] = x - self._active_rect[0]
                    ev["ry"] = y - self._active_rect[1]
                self._append(ev, t)
            return

        if msg in (w.WM_MOUSEWHEEL, w.WM_MOUSEHWHEEL):
            if self._paused:
                return
            if self.ignore_own_window and w.is_own_window_at(x, y):
                self.stats["ignored_own"] += 1
                return
            rect = self._track_app("mouse", t, x, y)
            delta = ctypes.c_short((data >> 16) & 0xFFFF).value
            ev = {"t": "wheel", "delta": delta, "x": x, "y": y}
            if rect:
                ev["rx"] = x - rect[0]
                ev["ry"] = y - rect[1]
            if msg == w.WM_MOUSEHWHEEL:
                ev["h"] = 1
            self._append(ev, t)
