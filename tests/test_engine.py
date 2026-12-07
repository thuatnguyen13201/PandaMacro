"""Kiểm thử tích hợp THẬT cho bộ máy ghi / phát / phím tắt / lưu trữ.

Chạy: python tests/test_engine.py
Script sẽ mở một cửa sổ thử nghiệm luôn nằm trên cùng, rồi dùng SendInput để
tạo thao tác thật vào cửa sổ đó (chỉ gõ phím khi cửa sổ thử đang được focus).
Bộ ghi được bật chế độ record_injected để nhận các thao tác giả lập này.
"""
from __future__ import annotations

import json
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget, QLabel

from macro.model import Macro, MacroFormatError
from macro.storage import MacroStore
from playback.input_sender import InputSender
from playback.player import PlaybackOptions, Player
from recorder.recorder import Recorder
from shortcuts.hotkeys import HotkeyManager
from utils import winapi as w

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok, info))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(seconds: float) -> None:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


class TestWindow(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        self.clicks = 0
        self.right_clicks = 0
        self.wheel_total = 0
        lay = QVBoxLayout(self)
        self.edit = QLineEdit()
        lay.addWidget(QLabel("Cửa sổ kiểm thử Việt Macro"))
        lay.addWidget(self.edit)
        self.setStyleSheet("background:#fff;font-size:16px")
        self.setGeometry(220, 220, 420, 260)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicks += 1
        elif e.button() == Qt.RightButton:
            self.right_clicks += 1

    def wheelEvent(self, e):
        self.wheel_total += e.angleDelta().y()


def physical(widget: QWidget, lx: int, ly: int) -> tuple[int, int]:
    """Tọa độ logic Qt -> tọa độ vật lý (pixel thật) dùng cho WinAPI."""
    import ctypes
    from ctypes import wintypes
    top = widget.window()
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(top.winId())), ctypes.byref(rect))
    off = widget.mapTo(top, widget.rect().topLeft()) if widget is not top else widget.rect().topLeft()
    dpr = top.devicePixelRatioF()
    return int(rect.left + (off.x() + lx) * dpr), int(rect.top + (off.y() + ly) * dpr)


def test_cursor_precision():
    s = InputSender()
    vx, vy, vw, vh = w.virtual_screen()
    misses = []
    rnd = random.Random(1)
    for _ in range(60):
        x = rnd.randint(vx, vx + vw - 1)
        y = rnd.randint(vy, vy + vh - 1)
        s.move(x, y)
        time.sleep(0.01)
        got = w.cursor_pos()
        if got != (x, y):
            misses.append(((x, y), got))
    check("Phát lại: đặt chuột đúng điểm ảnh (60 điểm ngẫu nhiên)", not misses, f"sai {len(misses)}: {misses[:3]}")


def test_record_and_playback(app: QApplication):
    win = TestWindow()
    win.show()
    win.raise_()
    win.activateWindow()
    pump(0.4)
    s = InputSender()
    ex, ey = physical(win, 200, 0)
    ex, ey = physical(win.edit, 30, win.edit.height() // 2)
    bx, by = physical(win, 300, 200)

    rec = Recorder()
    rec.configure(record_moves=True, move_interval_ms=0, skip_password_fields=True,
                  ignore_own_window=False, record_injected=True, hotkeys=[(0, 0x75)])
    rec.start()
    pump(0.1)
    # Di chuyển + nhấp trái vào ô nhập
    for i in range(5):
        s.move(bx - 40 + i * 10, by)
        pump(0.02)
    s.button("left", True, ex, ey)
    pump(0.03)
    s.button("left", False, ex, ey)
    pump(0.2)
    focused = w.is_own_window_foreground() and win.edit.hasFocus()
    typed = False
    if focused:
        for vk in (0x41, 0x42, 0x43):  # a b c
            s.key(vk, 0, 0, True)
            pump(0.02)
            s.key(vk, 0, 0, False)
            pump(0.02)
        # Shift + 1 -> "!"
        s.key(0xA0, 0, 0, True); pump(0.02)
        s.key(0x31, 0, 0, True); pump(0.02)
        s.key(0x31, 0, 0, False); pump(0.02)
        s.key(0xA0, 0, 0, False); pump(0.02)
        typed = True
    # F6 là phím tắt -> không được ghi
    s.key(0x75, 0, 0, True); pump(0.02); s.key(0x75, 0, 0, False); pump(0.02)
    # Nhấp phải + cuộn chuột trên cửa sổ thử
    s.button("right", True, bx, by); pump(0.03); s.button("right", False, bx, by); pump(0.03)
    s.wheel(-240, False, bx, by); pump(0.05)
    # Tạm dừng: các thao tác lúc tạm dừng không được ghi
    rec.pause()
    s.move(bx + 5, by + 5); pump(0.05)
    s.key(0x7C, 0, 0, True); s.key(0x7C, 0, 0, False); pump(0.05)  # F13
    rec.resume()
    s.move(bx, by); pump(0.05)
    s.button("left", True, bx, by); pump(0.03); s.button("left", False, bx, by); pump(0.1)
    events = rec.stop()
    pump(0.1)

    types = [e["t"] for e in events]
    check("Ghi: bộ ghi nhận sự kiện", len(events) > 0, f"{len(events)} sự kiện")
    check("Ghi: di chuyển chuột", types.count("move") >= 5, f"{types.count('move')} lần")
    downs = [e for e in events if e["t"] == "md"]
    check("Ghi: nhấp trái/phải đúng tọa độ",
          len(downs) == 3 and (downs[0]["x"], downs[0]["y"]) == (ex, ey) and downs[1]["b"] == "right",
          str([(d["b"], d["x"], d["y"]) for d in downs]))
    check("Ghi: cuộn chuột", any(e["t"] == "wheel" and e["delta"] == -240 for e in events))
    kd = [e["vk"] for e in events if e["t"] == "kd"]
    if typed:
        check("Ghi: phím và tổ hợp Shift", kd == [0x41, 0x42, 0x43, 0xA0, 0x31], str(kd))
    else:
        print("SKIP gõ phím: cửa sổ thử không nhận được focus")
    check("Ghi: loại bỏ phím tắt F6", 0x75 not in kd)
    check("Ghi: tạm dừng không ghi thao tác", 0x7C not in kd and not any(e.get("x") == bx + 5 for e in events))
    check("Ghi: thứ tự & độ trễ không âm", all(e["d"] >= 0 for e in events) and events[0]["d"] == 0)
    order_ok = types.index("md") < types.index("mu") and types.index("wheel") > types.index("md")
    check("Ghi: bảo toàn thứ tự", order_ok)

    # ---- Phát lại vào cửa sổ thử -------------------------------------------------
    win.edit.clear()
    clicks_before, right_before, wheel_before = win.clicks, win.right_clicks, win.wheel_total
    w.user32.SetCursorPos(10, 10)
    pump(0.1)
    rec_duration = sum(e["d"] for e in events) / 1000
    player = Player(events, PlaybackOptions(speed=1.0, repeat=1, start_delay=0, esc_emergency=True))
    done = []
    player.finished_play.connect(done.append)
    t0 = time.perf_counter()
    player.start()
    while player.isRunning() or not done:
        pump(0.01)
        if time.perf_counter() - t0 > 10:
            break
    play_time = time.perf_counter() - t0
    pump(0.2)
    check("Phát: kết thúc bình thường", done == ["done"], str(done))
    check("Phát: giữ nhịp thời gian (sai lệch < 0.25s)", abs(play_time - rec_duration) < 0.25,
          f"ghi {rec_duration:.3f}s / phát {play_time:.3f}s")
    if typed:
        check("Phát: gõ đúng nội dung bàn phím", win.edit.text() == "abc!", repr(win.edit.text()))
    check("Phát: nhấp chuột trái/phải thực hiện được",
          win.clicks - clicks_before >= 1 and win.right_clicks - right_before == 1,
          f"trái +{win.clicks - clicks_before}, phải +{win.right_clicks - right_before}")
    check("Phát: cuộn chuột", win.wheel_total - wheel_before == -240, str(win.wheel_total - wheel_before))
    check("Phát: vị trí chuột cuối cùng", w.cursor_pos() == (bx, by), str(w.cursor_pos()))
    check("Phát: không kẹt phím Shift", not w.key_is_down(0xA0) and not w.key_is_down(0x10))

    # ---- Tạm dừng / dừng giữa chừng / lặp ------------------------------------------
    long_events = [{"t": "move", "d": 0, "x": bx, "y": by}] + [{"t": "wait", "d": 400}] * 10
    p2 = Player(long_events, PlaybackOptions(speed=2.0, repeat=0, start_delay=0, esc_emergency=False))
    prog = []
    reason = []
    p2.progress.connect(lambda i, n, loop: prog.append((i, loop)))
    p2.finished_play.connect(reason.append)
    p2.start()
    pump(0.5)
    p2.pause()
    pump(0.1)
    snap = len(prog)
    pump(0.6)
    check("Phát: tạm dừng giữ nguyên vị trí", len(prog) == snap and p2.is_paused)
    p2.resume()
    pump(0.5)
    check("Phát: tiếp tục từ vị trí đang dừng", len(prog) > snap)
    t_stop = time.perf_counter()
    p2.stop()
    p2.wait(2000)
    pump(0.05)
    check("Phát: dừng ngay lập tức (< 100 ms)", time.perf_counter() - t_stop < 0.1 and reason == ["stopped"],
          f"{(time.perf_counter() - t_stop) * 1000:.0f} ms, {reason}")

    p3 = Player([{"t": "wait", "d": 30}], PlaybackOptions(speed=1, repeat=3, esc_emergency=False))
    loops = []
    p3.progress.connect(lambda i, n, loop: loops.append(loop))
    p3.start()
    p3.wait(3000)
    pump(0.1)
    check("Phát: lặp đúng 3 lần", max(loops or [0]) == 3, str(sorted(set(loops))))

    # Dừng khi đang giữ phím -> phải nhả hết phím
    hold = [{"t": "kd", "d": 0, "vk": 0x7D, "sc": 0, "ext": 0}, {"t": "wait", "d": 3000}]
    p4 = Player(hold, PlaybackOptions(esc_emergency=False))
    p4.start()
    pump(0.3)
    held = w.key_is_down(0x7D)
    p4.stop()
    p4.wait(2000)
    pump(0.1)
    check("An toàn: nhả phím đang giữ khi dừng", held and not w.key_is_down(0x7D), f"giữ={held}")

    # Esc thật dừng khẩn cấp: mô phỏng không được (Esc giả lập bị bỏ qua có chủ đích)
    p5 = Player([{"t": "wait", "d": 1500}], PlaybackOptions(esc_emergency=True))
    r5 = []
    p5.finished_play.connect(r5.append)
    p5.start()
    pump(0.3)
    s.key(0x1B, 0, 0, True); s.key(0x1B, 0, 0, False)
    pump(0.2)
    check("An toàn: Esc giả lập không kích hoạt dừng khẩn cấp", p5.isRunning())
    p5.stop(); p5.wait(2000)
    win.close()


def test_hotkeys(app):
    hm = HotkeyManager()
    hm.start()
    got = []
    hm.triggered.connect(got.append)
    # Tổ hợp hiếm để không đụng phần mềm khác: Ctrl+Alt+Shift+F15
    combo = w.MOD_CONTROL | w.MOD_ALT | w.MOD_SHIFT
    errors = hm.apply({"play": (combo, 0x7E), "stop_play": (combo, 0x7F)})
    check("Phím tắt: đăng ký thành công", not errors, str(errors))
    s = InputSender()
    for vk in (0xA2, 0xA4, 0xA0):
        s.key(vk, 0, 0, True)
    s.key(0x7E, 0, 0, True); s.key(0x7E, 0, 0, False)
    s.key(0x7F, 0, 0, True); s.key(0x7F, 0, 0, False)
    for vk in (0xA0, 0xA4, 0xA2):
        s.key(vk, 0, 0, False)
    pump(0.4)
    check("Phím tắt: kích hoạt toàn hệ thống", got == ["play", "stop_play"], str(got))
    # Trùng phím tắt: một tiến trình/luồng khác đã giữ tổ hợp này
    hm2 = HotkeyManager()
    hm2.start()
    err2 = hm2.apply({"play": (combo, 0x7E)})
    check("Phím tắt: phát hiện phím tắt bị trùng", err2.get("play") == w.ERROR_HOTKEY_ALREADY_REGISTERED, str(err2))
    hm2.stop()
    hm.stop()


def test_storage():
    with tempfile.TemporaryDirectory() as tmp:
        store = MacroStore(Path(tmp))
        m = Macro(name="Thử nghiệm tiếng Việt", events=[
            {"t": "move", "d": 0, "x": 1, "y": 2},
            {"t": "kd", "d": 12.5, "vk": 65, "sc": 30, "ext": 0},
            {"t": "ku", "d": 40, "vk": 65, "sc": 30, "ext": 0},
        ])
        store.save(m)
        dup = store.duplicate(m)
        (Path(tmp) / "hong.json").write_text("{ không phải json", encoding="utf-8")
        (Path(tmp) / "sai.json").write_text(json.dumps({"format": "khac"}), encoding="utf-8")
        store2 = MacroStore(Path(tmp))
        loaded = {x.id: x for x in store2.load_all()}
        check("Lưu/mở: đọc lại macro giữ nguyên dữ liệu",
              m.id in loaded and loaded[m.id].events == m.events and loaded[m.id].name == m.name)
        check("Lưu/mở: nhân bản macro", dup.id in loaded and loaded[dup.id].name.endswith("bản sao"))
        check("Lưu/mở: phát hiện file hỏng", len(store2.load_errors) == 2, "; ".join(store2.load_errors))
        out = Path(tmp) / "xuat" / "macro.json"
        out.parent.mkdir()
        store2.export(loaded[m.id], out)
        imported = store2.import_file(out)
        check("Xuất/nhập: macro nhập có id mới và đủ dữ liệu",
              imported.id != m.id and imported.events == m.events)
        bad = Path(tmp) / "xuat" / "bad.json"
        bad.write_text(json.dumps({"format": "vietmacro", "version": 1, "events": [{"t": "kd", "vk": 999}]}), encoding="utf-8")
        try:
            store2.import_file(bad)
            check("Xuất/nhập: từ chối macro không hợp lệ", False)
        except MacroFormatError as exc:
            check("Xuất/nhập: từ chối macro không hợp lệ", True, str(exc))
        store2.delete(m.id)
        check("Quản lý: xóa macro", not (Path(tmp) / f"{m.id}.json").exists())


def main():
    app = QApplication(sys.argv)
    test_storage()
    test_cursor_precision()
    test_hotkeys(app)
    test_record_and_playback(app)
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
