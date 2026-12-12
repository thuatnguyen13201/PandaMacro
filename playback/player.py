"""Bộ máy phát lại macro chạy trên QThread riêng để giao diện không bị treo."""
from __future__ import annotations

import ctypes
from datetime import datetime
import threading
import time
from typing import Optional

from PySide6.QtCore import QThread, Signal

from playback.input_sender import InputBlockedError, InputSender
from recorder.hooks import HookError, LowLevelHookThread
from utils import winapi as w
from utils.image_search import ScreenCaptureError, ScreenGrabber, base64_to_array, find_on_screen

VK_ESCAPE = 0x1B
try:
    _winmm = ctypes.WinDLL("winmm")
except OSError:
    _winmm = None


class PlaybackOptions:
    def __init__(self, speed: float = 1.0, repeat: int = 1, start_delay: int = 0,
                 esc_emergency: bool = True, transform: Optional[tuple[float, float, float, float, float, float]] = None,
                 follow_app: bool = True, start_index: int = 0):
        self.speed = max(0.05, float(speed))
        self.repeat = max(0, int(repeat))  # 0 = lặp liên tục
        self.start_delay = max(0, int(start_delay))
        self.esc_emergency = esc_emergency
        # (sx, sy, src_x, src_y, dst_x, dst_y): co giãn tọa độ khi đổi độ phân giải
        self.transform = transform
        self.follow_app = bool(follow_app)
        self.start_index = max(0, int(start_index))


class Player(QThread):
    countdown = Signal(int)           # số giây còn lại trước khi bắt đầu
    progress = Signal(int, int, int)  # chỉ số sự kiện, tổng, vòng lặp hiện tại
    loop_changed = Signal(int, int)   # vòng hiện tại (1-based), tổng vòng (0 = liên tục)
    paused_changed = Signal(bool)
    status_message = Signal(str)      # trạng thái chi tiết (vd: đang chờ hình xuất hiện)
    warning = Signal(str)
    failed = Signal(str)
    finished_play = Signal(str)       # "done" | "stopped" | "emergency" | "error"

    def __init__(self, events: list[dict], options: PlaybackOptions, parent=None,
                 macros_map: Optional[dict[str, tuple[str, list[dict]]]] = None):
        super().__init__(parent)
        self._events = [dict(e) for e in events]
        self._opt = options
        self._macros_map: dict[str, tuple[str, list[dict]]] = dict(macros_map) if macros_map else {}
        self._stop = threading.Event()
        self._resume = threading.Event()
        self._resume.set()
        self._reason = "done"
        self._t0 = 0.0
        self.current_loop = 0
        self.completed_loops = 0
        self._sender = InputSender()
        self._image_finder = find_on_screen
        self._grabber: Optional[ScreenGrabber] = None
        self._img_cache: dict[str, object] = {}
        self._app_finder = w.find_app_window
        self._app_activator = w.activate_window
        self._app_rect = w.window_rect
        self._target_hwnd = 0

    # -- điều khiển từ luồng giao diện --------------------------------------------
    @property
    def is_paused(self) -> bool:
        return not self._resume.is_set()

    def pause(self) -> None:
        if self.isRunning() and not self.is_paused:
            self._resume.clear()
            self.paused_changed.emit(True)

    def resume(self) -> None:
        if self.is_paused:
            self._resume.set()
            self.paused_changed.emit(False)

    def stop(self, reason: str = "stopped") -> None:
        if not self._stop.is_set():
            self._reason = reason
        self._stop.set()
        self._resume.set()

    # -- luồng phát -------------------------------------------------------------------
    def _on_key(self, msg: int, vk: int, scan: int, flags: int) -> None:
        # Esc thật (không phải do phần mềm giả lập) -> dừng khẩn cấp.
        if vk == VK_ESCAPE and msg in (w.WM_KEYDOWN, w.WM_SYSKEYDOWN) and not (flags & w.LLKHF_INJECTED):
            self.stop("emergency")

    def _wait_until(self, offset: float) -> bool:
        """Chờ tới mốc t0 + offset. Trả về True nếu bị yêu cầu dừng."""
        while True:
            if self._stop.is_set():
                return True
            if not self._resume.is_set():
                paused_at = time.perf_counter()
                self._sender.suspend()
                self._resume.wait()
                if self._stop.is_set():
                    return True
                self._sender.restore()
                self._t0 += time.perf_counter() - paused_at
                continue
            remaining = self._t0 + offset - time.perf_counter()
            if remaining <= 0:
                return False
            time.sleep(min(remaining, 0.02))

    def _map(self, x: int, y: int) -> tuple[int, int]:
        tf = self._opt.transform
        if not tf:
            return x, y
        sx, sy, ox, oy, nx, ny = tf
        return int(round((x - ox) * sx + nx)), int(round((y - oy) * sy + ny))

    def _map_event(self, ev: dict) -> tuple[int, int]:
        if self._opt.follow_app and self._target_hwnd and "rx" in ev and "ry" in ev:
            rect = self._app_rect(self._target_hwnd)
            if rect and rect[2] > 0 and rect[3] > 0:
                return int(rect[0] + ev["rx"]), int(rect[1] + ev["ry"])
        return self._map(ev["x"], ev["y"])

    def _activate_app(self, ev: dict) -> None:
        if not self._opt.follow_app:
            return
        start = time.perf_counter()
        exe = ev.get("exe", "")
        title = ev.get("title", "")
        cls = ev.get("cls", "")
        hwnd = self._app_finder(exe, title, cls)
        if not hwnd:
            label = f"{exe} ({title})" if title else exe
            raise RuntimeError(
                f"Không tìm thấy ứng dụng “{label}” đang mở. "
                "Hãy mở ứng dụng đó trước khi phát, hoặc tắt tùy chọn “Phát theo ứng dụng đã ghi”."
            )
        self._target_hwnd = hwnd
        self._app_activator(hwnd)
        # Chờ ngắn để cửa sổ kích hoạt hoàn toàn, rồi bù vào _t0 để không lệch nhịp.
        if self._sleep_interruptible(0.08):
            return
        self._t0 += time.perf_counter() - start

    def _execute(self, ev: dict) -> Optional[tuple]:
        t = ev["t"]
        s = self._sender
        if t == "app":
            self._activate_app(ev)
        elif t == "move":
            s.move(*self._map_event(ev))
        elif t in ("md", "mu"):
            x, y = self._map_event(ev)
            s.button(ev.get("b", "left"), t == "md", x, y)
        elif t == "wheel":
            x, y = self._map_event(ev)
            s.wheel(ev.get("delta", 120), bool(ev.get("h")), x, y)
        elif t in ("kd", "ku"):
            s.key(ev["vk"], ev.get("sc", 0), ev.get("ext", 0), t == "kd")
        elif t == "text":
            now_dt = datetime.now()
            txt = str(ev.get("text", "")).replace("{NGAY}", now_dt.strftime("%d/%m/%Y")).replace("{GIO}", now_dt.strftime("%H:%M"))
            if txt:
                s.type_text(txt)
            if ev.get("enter"):
                s.key(0x0D, 0, 0, True)
                if self._sleep_interruptible(0.025):
                    return None
                s.key(0x0D, 0, 0, False)
        elif t == "img":
            return self._execute_image(ev)
        elif t == "goto":
            mode = ev.get("mode", "jump")
            if mode == "jump":
                return ("jump", int(ev.get("step", 1)))
            if mode == "run_macro":
                return ("run_macro", str(ev.get("macro") or ""), str(ev.get("macro_name") or ""))
            if mode == "end_loop":
                return ("end_loop",)
            return ("stop",)
        # "wait": chỉ chờ, không có thao tác.
        return None

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Ngủ tối đa `seconds`, hỗ trợ tạm dừng và dừng ngay. Trả về True nếu bị dừng."""
        deadline = time.perf_counter() + seconds
        while True:
            if self._stop.is_set():
                return True
            if not self._resume.is_set():
                paused_at = time.perf_counter()
                self._sender.suspend()
                self._resume.wait()
                if self._stop.is_set():
                    return True
                self._sender.restore()
                delta = time.perf_counter() - paused_at
                deadline += delta
                self._t0 += delta
                continue
            rem = deadline - time.perf_counter()
            if rem <= 0:
                return False
            time.sleep(min(rem, 0.02))

    def _execute_image(self, ev: dict) -> Optional[tuple]:
        b64 = ev["img"]
        template = self._img_cache.get(b64)
        if template is None:
            template = base64_to_array(b64)
            self._img_cache[b64] = template

        conf = float(ev.get("conf", 0.85))
        wait_forever = bool(ev.get("wait_forever", False))
        timeout = max(0.0, float(ev.get("timeout", 10.0)))
        label = ev.get("label") or f"Ảnh {ev.get('w', '?')}×{ev.get('h', '?')}"
        action = ev.get("action", "click_left")
        on_found = ev.get("on_found", "next")
        on_fail = ev.get("on_fail", "stop")
        raw_reg = ev.get("region")
        region = tuple(int(v) for v in raw_reg) if (isinstance(raw_reg, list) and len(raw_reg) == 4) else None

        start = time.perf_counter()
        elapsed_active = 0.0
        last_status = -1.0
        match = None
        while True:
            if self._stop.is_set():
                return None
            if not self._resume.is_set():
                paused_at = time.perf_counter()
                self._sender.suspend()
                self._resume.wait()
                if self._stop.is_set():
                    return None
                self._sender.restore()
                self._t0 += time.perf_counter() - paused_at
                continue

            t_scan = time.perf_counter()
            try:
                if self._image_finder is find_on_screen:
                    if self._grabber is None:
                        self._grabber = ScreenGrabber()
                    match = find_on_screen(template, conf, region=region, grabber=self._grabber)
                else:
                    match = self._image_finder(template, conf, region) if region is not None else self._image_finder(template, conf)
            except ScreenCaptureError as exc:
                raise RuntimeError(str(exc)) from exc
            elapsed_active += time.perf_counter() - t_scan
            if match is not None:
                break
            if not wait_forever and elapsed_active >= timeout:
                break
            if last_status < 0 or elapsed_active - last_status >= 0.5:
                last_status = elapsed_active
                secs = int(elapsed_active)
                m, sec = divmod(secs, 60)
                if wait_forever:
                    self.status_message.emit(f"Đang chờ hình “{label}” xuất hiện… ({m:02d}:{sec:02d})")
                else:
                    self.status_message.emit(f"Đang chờ hình “{label}” xuất hiện… ({secs}/{int(timeout)}s)")
            wait_step = 0.2 if wait_forever else min(0.2, max(0.02, timeout - elapsed_active))
            t_wait = time.perf_counter()
            if self._sleep_interruptible(wait_step):
                return None
            elapsed_active += time.perf_counter() - t_wait

        if last_status >= 0:
            self.status_message.emit("")

        if match is None:
            self._t0 += time.perf_counter() - start
            if on_fail == "skip":
                self.warning.emit(f"Không tìm thấy hình “{label}” sau {timeout:g} giây — đã bỏ qua bước này.")
                return None
            if on_fail == "jump":
                return ("jump", int(ev.get("fail_step", 1)))
            if on_fail == "run_macro":
                return ("run_macro", str(ev.get("fail_macro") or ""), str(ev.get("fail_macro_name") or ""))
            if on_fail == "end_loop":
                return ("end_loop",)
            raise RuntimeError(f"Không tìm thấy hình “{label}” trên màn hình (khớp ≥{int(conf * 100)}%, chờ {timeout:g} giây).")

        found_delay = max(0.0, float(ev.get("found_delay", 0.0)))
        if found_delay > 0:
            fd_label = f"{found_delay:g}".replace(".", ",")
            self.status_message.emit(f"Đã thấy hình “{label}”, đợi {fd_label} giây trước khi hành động…")
            try:
                if self._sleep_interruptible(found_delay):
                    return None
            finally:
                self.status_message.emit("")

        cx, cy = match.center_x, match.center_y
        s = self._sender
        if action == "move":
            s.move(cx, cy)
        elif action == "click_left":
            s.button("left", True, cx, cy)
            if self._sleep_interruptible(0.03):
                return None
            s.button("left", False, cx, cy)
        elif action == "click_right":
            s.button("right", True, cx, cy)
            if self._sleep_interruptible(0.03):
                return None
            s.button("right", False, cx, cy)
        elif action == "double_click":
            for i in range(2):
                s.button("left", True, cx, cy)
                if self._sleep_interruptible(0.025):
                    return None
                s.button("left", False, cx, cy)
                if i == 0 and self._sleep_interruptible(0.06):
                    return None
        # "wait_only": đã thấy hình, không thực hiện thao tác chuột.
        # Bù toàn bộ thời gian quét + thao tác ảnh vào _t0 để bước sau giữ đúng delay.
        self._t0 += time.perf_counter() - start
        if on_found == "jump":
            return ("jump", int(ev.get("found_step", 1)))
        if on_found == "run_macro":
            return ("run_macro", str(ev.get("found_macro") or ""), str(ev.get("found_macro_name") or ""))
        if on_found == "end_loop":
            return ("end_loop",)
        if on_found == "stop":
            return ("stop",)
        return None

    def _run_sequence(self, events: list[dict], speed: float, loop: int,
                      depth: int = 0, emit_progress: bool = True, start_index: int = 0) -> str:
        """Chạy một danh sách sự kiện có hỗ trợ rẽ nhánh (nhảy bước, chạy macro con, kết thúc vòng, dừng)."""
        total = len(events)
        if total == 0:
            return "continue"
        i = start_index if 0 <= start_index < total else 0
        if i > 0:
            # Khi phát thử từ bước giữa, vẫn kích hoạt ứng dụng đích gần nhất trước đó.
            for prev_ev in reversed(events[:i]):
                if prev_ev.get("t") == "app":
                    self._activate_app(prev_ev)
                    break
        self._t0 = time.perf_counter()
        offset = 0.0
        last_emit = 0.0
        first_step = True
        zero_jump_streak = 0

        while i < total:
            ev = events[i]
            delay_ms = 0.0 if (first_step and i == start_index and start_index > 0) else float(ev.get("d", 0.0))
            first_step = False
            offset += delay_ms / 1000.0 / speed
            if self._wait_until(offset):
                return "aborted"
            flow = self._execute(ev)
            if self._stop.is_set():
                return "aborted"
            now = time.perf_counter()
            if emit_progress and (now - last_emit >= 0.06 or i == total - 1 or flow is not None):
                last_emit = now
                self.progress.emit(i + 1, total, loop)
            if flow is None:
                i += 1
                zero_jump_streak = 0
                continue
            kind = flow[0]
            if kind == "jump":
                target = int(flow[1])
                if target < 1 or target > total:
                    self.warning.emit(f"Bước đích số {target} vượt ngoài phạm vi (macro có {total} bước) — kết thúc nhánh hiện tại.")
                    return "continue"
                if delay_ms == 0.0 and target - 1 <= i:
                    zero_jump_streak += 1
                    if zero_jump_streak >= 16:
                        if self._sleep_interruptible(0.01):
                            return "aborted"
                else:
                    zero_jump_streak = 0
                i = target - 1
                self._t0 = time.perf_counter()
                offset = 0.0
            elif kind == "run_macro":
                _, mid, mname = flow
                if depth >= 8:
                    raise RuntimeError("Gọi lồng quá nhiều macro (tối đa 8 tầng). Hãy kiểm tra lại các nhánh rẽ để tránh vòng lặp vô hạn.")
                sub = self._macros_map.get(mid)
                if sub is None:
                    raise RuntimeError(f"Không tìm thấy macro “{mname or mid}” để chạy nhánh rẽ. Macro này có thể đã bị xóa.")
                sub_name, sub_events = sub
                self.status_message.emit(f"Đang chạy nhánh: {sub_name}…")
                try:
                    sub_res = self._run_sequence(sub_events, speed=speed, loop=loop,
                                                 depth=depth + 1, emit_progress=False, start_index=0)
                finally:
                    self.status_message.emit("")
                if sub_res in ("aborted", "stop_all", "end_loop"):
                    return sub_res
                self._t0 = time.perf_counter()
                offset = 0.0
                zero_jump_streak = 0
                i += 1
            elif kind == "end_loop":
                return "end_loop"
            elif kind == "stop":
                return "stop_all"
            else:
                i += 1
        return "continue"

    def run(self) -> None:
        hook: Optional[LowLevelHookThread] = None
        total = len(self._events)
        high_res = False
        if _winmm is not None:
            try:
                high_res = _winmm.timeBeginPeriod(1) == 0
            except Exception:
                high_res = False
        try:
            if self._opt.esc_emergency:
                hook = LowLevelHookThread(on_keyboard=self._on_key, name="VietMacroEmergency")
                try:
                    hook.start_and_wait()
                except HookError:
                    hook = None
                    self.warning.emit("Không bật được phím Esc dừng khẩn cấp. Hãy dùng phím tắt Dừng phát lại.")

            # Đếm ngược trước khi phát.
            for sec in range(self._opt.start_delay, 0, -1):
                self.countdown.emit(sec)
                self._t0 = time.perf_counter()
                if self._wait_until(1.0):
                    return
            self.countdown.emit(0)

            if w.foreground_needs_admin():
                self.warning.emit("Cửa sổ đang mở chạy bằng quyền quản trị, Windows có thể chặn thao tác. "
                                  "Hãy chạy Panda Macro bằng quyền quản trị (Run as administrator).")

            loop = 0
            speed = self._opt.speed
            while self._opt.repeat == 0 or loop < self._opt.repeat:
                loop += 1
                self.current_loop = loop
                self.loop_changed.emit(loop, self._opt.repeat)
                self._target_hwnd = 0
                start_idx = self._opt.start_index if loop == 1 else 0
                res = self._run_sequence(self._events, speed=speed, loop=loop,
                                         depth=0, emit_progress=True, start_index=start_idx)
                if res == "aborted":
                    return
                self.completed_loops = loop
                self._sender.release_all()  # bảo đảm không giữ phím giữa các vòng
                if res == "stop_all":
                    break
        except InputBlockedError:
            self._reason = "error"
            self.failed.emit("Windows đã chặn thao tác giả lập. Nếu cửa sổ đích chạy quyền quản trị, "
                             "hãy mở Panda Macro bằng 'Run as administrator' rồi thử lại.")
        except Exception as exc:  # lỗi bất ngờ: dừng khẩn cấp, nhả phím
            self._reason = "error"
            self.failed.emit(f"Phát macro bị dừng do lỗi: {exc}")
        finally:
            self._sender.release_all()
            if self._grabber is not None:
                self._grabber.close()
                self._grabber = None
            self._img_cache.clear()
            if high_res and _winmm is not None:
                try:
                    _winmm.timeEndPeriod(1)
                except Exception:
                    pass
            if hook is not None:
                hook.stop()
            reason = self._reason if self._stop.is_set() or self._reason == "error" else "done"
            self.finished_play.emit(reason)
