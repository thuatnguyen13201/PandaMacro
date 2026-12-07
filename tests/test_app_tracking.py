"""Kiểm thử sửa lỗi Toast RuntimeWarning và tính năng ghi/phát theo ứng dụng.

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_app_tracking.py
"""
from __future__ import annotations

import sys
import tempfile
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication, QWidget

from macro.model import Annotator, Macro
from macro.storage import MacroStore
from playback.player import PlaybackOptions, Player
from recorder.recorder import Recorder
from ui.widgets import Toast
from utils import winapi as w

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(sec: float) -> None:
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


class FakeSender:
    def __init__(self):
        self.calls = []

    def move(self, x, y): self.calls.append(("move", x, y))
    def button(self, b, down, x, y): self.calls.append(("btn", b, down, x, y))
    def wheel(self, d, h, x, y): self.calls.append(("wheel", d, h, x, y))
    def key(self, vk, sc, ext, down): self.calls.append(("key", vk, down))
    def release_all(self): pass
    def suspend(self): pass
    def restore(self): pass


def test_toast_no_warning():
    host = QWidget()
    host.resize(600, 400)
    host.show()
    toast = Toast(host)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        toast.show_message("Thông báo 1", "info", msec=50)
        pump(0.15)
        toast._fade_out()
        pump(0.25)
        toast.show_message("Thông báo 2", "success", msec=50)
        pump(0.15)
        toast._fade_out()
        pump(0.25)
    runtime_warns = [x for x in caught if issubclass(x.category, RuntimeWarning)]
    check("Toast: không phát sinh RuntimeWarning khi ẩn/hiện nhiều lần", len(runtime_warns) == 0, str(runtime_warns))
    host.close()


def test_record_and_playback_apps():
    notepad_rec = {"hwnd": 1001, "exe": "notepad.exe", "title": "Ghi chú - Notepad", "cls": "Notepad",
                   "rect": (100, 100, 600, 400)}
    chrome_rec = {"hwnd": 2002, "exe": "chrome.exe", "title": "Google Chrome", "cls": "Chrome_WidgetWin_1",
                  "rect": (500, 50, 900, 700)}
    current_win = [notepad_rec]

    rec = Recorder()
    rec.configure(record_moves=True, move_interval_ms=0, skip_password_fields=False,
                  ignore_own_window=False, record_injected=False, hotkeys=[], track_apps=True)
    rec._window_provider = lambda kind, x, y: current_win[0]
    rec.start()
    # Thao tác trong Notepad tại (150, 180) -> rx=50, ry=80
    rec._on_mouse(w.WM_LBUTTONDOWN, 150, 180, 0, 0)
    rec._on_mouse(w.WM_LBUTTONUP, 150, 180, 0, 0)
    rec._on_key(w.WM_KEYDOWN, 0x41, 0, 0)
    rec._on_key(w.WM_KEYUP, 0x41, 0, 0)
    # Chuyển sang Chrome và nhấp tại (620, 120) -> rx=120, ry=70
    current_win[0] = chrome_rec
    rec._on_mouse(w.WM_LBUTTONDOWN, 620, 120, 0, 0)
    rec._on_mouse(w.WM_LBUTTONUP, 620, 120, 0, 0)
    # Quay lại Notepad và gõ phím B
    current_win[0] = notepad_rec
    rec._on_key(w.WM_KEYDOWN, 0x42, 0, 0)
    rec._on_key(w.WM_KEYUP, 0x42, 0, 0)
    events = rec.stop()

    app_events = [e for e in events if e["t"] == "app"]
    check("Ghi ứng dụng: tự chèn sự kiện 'app' khi đổi ứng dụng (3 lần)",
          [e["exe"] for e in app_events] == ["notepad.exe", "chrome.exe", "notepad.exe"],
          str([e["exe"] for e in app_events]))
    md_events = [e for e in events if e["t"] == "md"]
    check("Ghi ứng dụng: lưu tọa độ tương đối (rx, ry) theo cửa sổ",
          (md_events[0]["rx"], md_events[0]["ry"]) == (50, 80)
          and (md_events[1]["rx"], md_events[1]["ry"]) == (120, 70),
          str([(e.get("rx"), e.get("ry")) for e in md_events]))

    # Lưu / mở JSON + thuộc tính Macro.apps + Annotator
    with tempfile.TemporaryDirectory() as tmp:
        store = MacroStore(Path(tmp))
        m = Macro(name="Đa ứng dụng", events=events)
        check("Macro.apps: liệt kê ứng dụng duy nhất theo thứ tự", m.apps == ["notepad.exe", "chrome.exe"], str(m.apps))
        store.save(m)
        loaded = MacroStore(Path(tmp)).load_all()[0]
        check("Lưu/mở: giữ nguyên sự kiện 'app' và (rx, ry)",
              loaded.apps == ["notepad.exe", "chrome.exe"] and loaded.events[1]["rx"] == 50)
    ann = Annotator()
    _, kind, detail = ann.annotate(app_events[0])
    check("Hiển thị: mô tả dòng Ứng dụng tiếng Việt",
          kind == "Ứng dụng" and "notepad.exe" in detail and "Ghi chú" in detail, f"{kind} | {detail}")

    # Phát lại theo ứng dụng: giả lập cửa sổ Notepad bị kéo sang (400, 300), Chrome kéo sang (20, 40)
    rects = {1001: (400, 300, 600, 400), 2002: (20, 40, 900, 700)}
    activated = []
    p = Player(events, PlaybackOptions(esc_emergency=False, follow_app=True))
    fake = FakeSender()
    p._sender = fake
    p._app_finder = lambda exe, title, cls: 1001 if exe == "notepad.exe" else 2002 if exe == "chrome.exe" else 0
    p._app_activator = lambda hwnd: (activated.append(hwnd), True)[1]
    p._app_rect = lambda hwnd: rects.get(hwnd)
    r = []
    p.finished_play.connect(r.append)
    p.start()
    while p.isRunning():
        pump(0.01)
    pump(0.05)
    btns = [c for c in fake.calls if c[0] == "btn" and c[2] is True]
    check("Phát theo ứng dụng: kích hoạt đúng thứ tự cửa sổ",
          r == ["done"] and activated == [1001, 2002, 1001], str(activated))
    check("Phát theo ứng dụng: dịch tọa độ chuột theo vị trí mới của cửa sổ",
          btns == [("btn", "left", True, 450, 380), ("btn", "left", True, 140, 110)], str(btns))

    # Không tìm thấy ứng dụng đang mở -> dừng & báo lỗi rõ ràng
    p2 = Player(events, PlaybackOptions(esc_emergency=False, follow_app=True))
    p2._sender = FakeSender()
    p2._app_finder = lambda *_: 0
    errs, r2 = [], []
    p2.failed.connect(errs.append)
    p2.finished_play.connect(r2.append)
    p2.start()
    while p2.isRunning():
        pump(0.01)
    pump(0.05)
    check("Phát theo ứng dụng: báo lỗi rõ khi ứng dụng chưa mở",
          r2 == ["error"] and errs and "notepad.exe" in errs[0], str(errs))

    # Tắt follow_app -> dùng tọa độ gốc màn hình, không yêu cầu ứng dụng phải mở
    p3 = Player(events, PlaybackOptions(esc_emergency=False, follow_app=False))
    fake3 = FakeSender()
    p3._sender = fake3
    p3._app_finder = lambda *_: 0
    r3 = []
    p3.finished_play.connect(r3.append)
    p3.start()
    while p3.isRunning():
        pump(0.01)
    pump(0.05)
    btns3 = [c for c in fake3.calls if c[0] == "btn" and c[2] is True]
    check("Tắt phát theo ứng dụng: dùng tọa độ gốc màn hình",
          r3 == ["done"] and btns3 == [("btn", "left", True, 150, 180), ("btn", "left", True, 620, 120)], str(btns3))


def main():
    app = QApplication(sys.argv)
    test_toast_no_warning()
    test_record_and_playback_apps()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
