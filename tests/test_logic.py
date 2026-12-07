"""Kiểm thử logic (chạy được ở mọi môi trường, kể cả không có màn hình tương tác).

- Cài/gỡ hook Windows thật.
- Đưa dữ liệu hook mô phỏng vào bộ ghi để kiểm tra lọc, thứ tự, độ trễ, tạm dừng.
- Phát lại với "bộ gửi giả" để đo nhịp thời gian, tốc độ, lặp, tạm dừng, dừng, nhả phím.
- Đăng ký phím tắt thật và phát hiện trùng phím tắt.

Chạy: python tests/test_logic.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication

from macro.model import Annotator
from playback.input_sender import InputSender
from playback.player import PlaybackOptions, Player
from recorder.recorder import Recorder
from shortcuts.hotkeys import HotkeyManager
from utils import winapi as w

RESULTS = []


def check(name, ok, info=""):
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(sec):
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        QCoreApplication.processEvents()
        time.sleep(0.003)


class FakeSender:
    """Thay InputSender: ghi lại lời gọi kèm thời điểm thay vì gửi vào Windows."""

    def __init__(self):
        self.calls = []
        self.held = {}
        self.released = 0
        self.suspends = 0

    def _log(self, *a):
        self.calls.append((time.perf_counter(),) + a)

    def move(self, x, y): self._log("move", x, y)
    def button(self, b, down, x, y): self._log("btn", b, down, x, y)
    def wheel(self, d, h, x, y): self._log("wheel", d, h, x, y)

    def key(self, vk, sc, ext, down):
        self._log("key", vk, down)
        if down:
            self.held[vk] = 1
        else:
            self.held.pop(vk, None)

    def release_all(self):
        self.released += 1
        self.held.clear()

    def suspend(self): self.suspends += 1
    def restore(self): pass


def run_player(events, **opt):
    p = Player(events, PlaybackOptions(esc_emergency=False, **opt))
    fake = FakeSender()
    p._sender = fake
    reasons = []
    p.finished_play.connect(reasons.append)
    return p, fake, reasons


def wait_player(p, timeout=10):
    t0 = time.perf_counter()
    p.start()
    while p.isRunning() and time.perf_counter() - t0 < timeout:
        pump(0.01)
    pump(0.05)
    return time.perf_counter() - t0


def test_recorder():
    rec = Recorder()
    rec.configure(record_moves=True, move_interval_ms=8, skip_password_fields=False,
                  ignore_own_window=False, record_injected=False, track_apps=False,
                  hotkeys=[(0, 0x75), (w.MOD_CONTROL, 0x52)])
    try:
        rec.start()
        check("Hook: cài hook bàn phím + chuột cấp thấp", rec.is_recording)
    except Exception as exc:
        check("Hook: cài hook bàn phím + chuột cấp thấp", False, str(exc))
        return
    m, k = rec._on_mouse, rec._on_key
    m(w.WM_MOUSEMOVE, 10, 10, 0, 0)
    m(w.WM_MOUSEMOVE, 11, 11, 0, 0)        # < 8 ms -> giữ lại làm "pending"
    m(w.WM_LBUTTONDOWN, 12, 12, 0, 0)      # pending (11,11) phải được chèn trước
    time.sleep(0.03)
    m(w.WM_LBUTTONUP, 12, 12, 0, 0)
    m(w.WM_MOUSEMOVE, 50, 50, 0, w.LLMHF_INJECTED)   # sự kiện giả lập -> bỏ
    k(w.WM_KEYDOWN, 0x75, 0x40, 0)          # F6 = phím tắt -> bỏ
    k(w.WM_KEYUP, 0x75, 0x40, 0)
    k(w.WM_KEYDOWN, 0x52, 0x13, 0)          # R không có Ctrl -> phải ghi (không nhầm với Ctrl+R)
    k(w.WM_KEYUP, 0x52, 0x13, 0)
    k(w.WM_KEYUP, 0x41, 0x1E, 0)            # thả phím chưa nhấn -> bỏ
    k(w.WM_SYSKEYDOWN, 0xA4, 0x38, 0)       # Alt
    k(w.WM_KEYDOWN, 0x2E, 0x53, w.LLKHF_EXTENDED)  # Delete (phím mở rộng)
    k(w.WM_KEYUP, 0x2E, 0x53, w.LLKHF_EXTENDED | 0x80)
    rec.pause()
    k(w.WM_KEYDOWN, 0x42, 0x30, 0)          # lúc tạm dừng -> bỏ
    k(w.WM_SYSKEYUP, 0xA4, 0x38, 0x80)      # nhưng thả Alt đã ghi -> vẫn ghi để không kẹt phím
    m(w.WM_RBUTTONDOWN, 5, 5, 0, 0)
    time.sleep(0.2)
    rec.resume()
    time.sleep(0.02)
    m(w.WM_MOUSEWHEEL, 7, 8, (0xFF88 << 16), 0)  # delta -120
    m(w.WM_XBUTTONDOWN, 7, 8, (2 << 16), 0)
    m(w.WM_XBUTTONUP, 7, 8, (2 << 16), 0)
    time.sleep(0.02)
    m(w.WM_MOUSEMOVE, 99, 99, 0, 0)         # di chuyển cuối -> bị cắt khi dừng
    ev = rec.stop()
    check("Hook: gỡ hook khi dừng", not rec.is_recording)
    seq = [(e["t"], e.get("x", e.get("vk"))) for e in ev]
    expected = [("move", 10), ("move", 11), ("md", 12), ("mu", 12), ("kd", 0x52), ("ku", 0x52),
                ("kd", 0xA4), ("kd", 0x2E), ("ku", 0x2E), ("ku", 0xA4), ("wheel", 7), ("md", 7), ("mu", 7)]
    check("Ghi: lọc & thứ tự sự kiện đúng", seq == expected, str(seq))
    check("Ghi: thao tác đầu có độ trễ 0", ev[0]["d"] == 0)
    mu = ev[3]
    check("Ghi: đo thời gian giữa thao tác", 25 <= mu["d"] <= 80, f"{mu['d']} ms")
    wheel = ev[10]
    check("Ghi: bỏ thời gian tạm dừng khỏi độ trễ", wheel["d"] < 100 and wheel["delta"] == -120, f"{wheel['d']} ms")
    check("Ghi: phím mở rộng & nút chuột phụ", ev[7]["ext"] == 1 and ev[11]["b"] == "x2")

    # Kiểm tra ghi thao tác điều khiển từ xa (AnyDesk / UltraViewer có cờ INJECTED)
    # qua đúng đường luồng hook -> hàng đợi -> worker và lọc gói Unicode VK_PACKET
    rec.configure(record_moves=True, move_interval_ms=0, skip_password_fields=False,
                  ignore_own_window=False, record_injected=True, hotkeys=[], track_apps=False)
    rec.start()
    rec._hook_mouse(w.WM_LBUTTONDOWN, 300, 400, 0, w.LLMHF_INJECTED)
    rec._hook_mouse(w.WM_LBUTTONUP, 300, 400, 0, w.LLMHF_INJECTED)
    rec._hook_key(w.WM_KEYDOWN, 0x41, 0x1E, w.LLKHF_INJECTED)
    rec._hook_key(w.WM_KEYUP, 0x41, 0x1E, w.LLKHF_INJECTED)
    rec._hook_key(w.WM_KEYDOWN, 0xE7, 0, w.LLKHF_INJECTED)  # VK_PACKET (EVKey/Unikey) -> bỏ
    rec._hook_key(w.WM_KEYUP, 0xE7, 0, w.LLKHF_INJECTED)
    remote_ev = rec.stop()
    check("Ghi qua AnyDesk/Remote (cờ INJECTED) qua hàng đợi worker & lọc VK_PACKET",
          [(e["t"], e.get("x", e.get("vk"))) for e in remote_ev]
          == [("md", 300), ("mu", 300), ("kd", 0x41), ("ku", 0x41)],
          str(remote_ev))

    # Ghi liên tục số lượng lớn: 50 000 sự kiện
    rec.configure(record_moves=True, move_interval_ms=0, skip_password_fields=False,
                  ignore_own_window=False, record_injected=False, hotkeys=[])
    rec.start()
    t0 = time.perf_counter()
    for i in range(25000):
        rec._on_key(w.WM_KEYDOWN, 0x41, 0x1E, 0)
        rec._on_key(w.WM_KEYUP, 0x41, 0x1E, 0)
    per = (time.perf_counter() - t0) / 50000 * 1e6
    big = rec.stop()
    check("Hiệu năng: xử lý 50 000 sự kiện, không bỏ sót", len(big) == 50000, f"{per:.1f} µs/sự kiện")


def test_player():
    events = [
        {"t": "move", "d": 0, "x": 1, "y": 1},
        {"t": "md", "d": 100, "b": "left", "x": 2, "y": 2},
        {"t": "mu", "d": 50, "b": "left", "x": 2, "y": 2},
        {"t": "kd", "d": 100, "vk": 65, "sc": 30, "ext": 0},
        {"t": "wait", "d": 150},
        {"t": "ku", "d": 0, "vk": 65, "sc": 30, "ext": 0},
        {"t": "wheel", "d": 100, "delta": -120, "x": 3, "y": 3},
    ]
    p, fake, reasons = run_player(events, speed=1.0, repeat=1)
    elapsed = wait_player(p)
    kinds = [c[1] for c in fake.calls]
    check("Phát: đúng trình tự", kinds == ["move", "btn", "btn", "key", "key", "wheel"], str(kinds))
    t0 = fake.calls[0][0]
    rel = [round((c[0] - t0) * 1000) for c in fake.calls]
    exp = [0, 100, 150, 250, 400, 500]
    err = max(abs(a - b) for a, b in zip(rel, exp))
    check("Phát: giữ nguyên khoảng thời gian (sai số ≤ 15 ms)", err <= 15, f"{rel} / sai {err} ms")
    check("Phát: báo hoàn thành và nhả phím", reasons == ["done"] and fake.released >= 1)

    p, fake, _ = run_player(events, speed=2.0, repeat=1)
    wait_player(p)
    t0 = fake.calls[0][0]
    total = (fake.calls[-1][0] - t0) * 1000
    check("Phát: tốc độ 2x", abs(total - 250) <= 20, f"{total:.0f} ms (chuẩn 250)")
    p, fake, _ = run_player(events, speed=5.0, repeat=1)
    wait_player(p)
    total = (fake.calls[-1][0] - fake.calls[0][0]) * 1000
    check("Phát: tốc độ 5x", abs(total - 100) <= 15, f"{total:.0f} ms (chuẩn 100)")
    p, fake, _ = run_player(events, speed=0.5, repeat=1)
    wait_player(p)
    total = (fake.calls[-1][0] - fake.calls[0][0]) * 1000
    check("Phát: tốc độ 0.5x", abs(total - 1000) <= 25, f"{total:.0f} ms (chuẩn 1000)")

    p, fake, _ = run_player(events[:3], speed=1.0, repeat=4)
    loops = []
    loop_signals = []
    p.progress.connect(lambda i, n, l: loops.append(l))
    p.loop_changed.connect(lambda cur, tot: loop_signals.append((cur, tot)))
    wait_player(p)
    check("Phát: lặp số lần (4) & phát tín hiệu đếm vòng lặp",
          len(fake.calls) == 12 and max(loops) == 4 and p.completed_loops == 4
          and loop_signals == [(1, 4), (2, 4), (3, 4), (4, 4)],
          f"{len(fake.calls)} thao tác, completed={p.completed_loops}, sig={loop_signals}")

    p, fake, reasons = run_player([{"t": "wait", "d": 30}, {"t": "move", "d": 0, "x": 1, "y": 1}], repeat=0)
    p.start()
    pump(0.5)
    n = len(fake.calls)
    p.stop()
    p.wait(1000)
    pump(0.05)
    check("Phát: lặp liên tục tới khi dừng", n >= 8 and reasons == ["stopped"], f"{n} vòng")

    p, fake, reasons = run_player([{"t": "kd", "d": 0, "vk": 16, "sc": 0, "ext": 0}] +
                                  [{"t": "move", "d": 100, "x": i, "y": i} for i in range(10)])
    p.start()
    pump(0.35)
    p.pause()
    pump(0.05)
    n = len(fake.calls)
    pump(0.5)
    check("Phát: tạm dừng (nhả phím tạm thời)", len(fake.calls) == n and fake.suspends == 1)
    p.resume()
    t_res = time.perf_counter()
    pump(0.15)
    check("Phát: tiếp tục từ vị trí đã dừng", len(fake.calls) == n + 1 or len(fake.calls) == n + 2,
          f"{n} -> {len(fake.calls)}")
    t = time.perf_counter()
    p.stop()
    p.wait(1000)
    stop_ms = (time.perf_counter() - t) * 1000
    pump(0.05)
    check("Phát: dừng ngay lập tức", stop_ms < 60 and reasons == ["stopped"] and not fake.held, f"{stop_ms:.0f} ms")

    p, fake, _ = run_player([{"t": "md", "d": 0, "b": "left", "x": 100, "y": 50}],
                            transform=(0.5, 2.0, 0, 0, 10, 20))
    wait_player(p)
    check("Phát: co giãn tọa độ khi đổi độ phân giải", fake.calls[0][4:6] == (60, 120), str(fake.calls[0]))

    p, fake, reasons = run_player([{"t": "move", "d": 0, "x": 1, "y": 1}], start_delay=1)
    cds = []
    p.countdown.connect(cds.append)
    el = wait_player(p)
    check("Phát: chờ trước khi phát", cds[:1] == [1] and el >= 0.95, f"{cds} {el:.2f}s")

    class Boom(FakeSender):
        def button(self, *a):
            raise RuntimeError("giả lập lỗi")
    p, _, reasons = run_player([{"t": "kd", "d": 0, "vk": 17, "sc": 0, "ext": 0},
                                {"t": "md", "d": 0, "b": "left", "x": 1, "y": 1}])
    boom = Boom()
    p._sender = boom
    errs = []
    p.failed.connect(errs.append)
    wait_player(p)
    check("Xử lý lỗi: dừng khẩn cấp + nhả phím khi lỗi", reasons == ["error"] and errs and not boom.held, str(errs))


def test_normalize():
    bad = 0
    for vw in (1366, 1920, 2560, 3840, 5760):
        for x in range(0, vw, 7):
            n = ((x * 65536) + vw - 1) // vw
            if (n * vw) // 65536 != x:
                bad += 1
    check("Phát: công thức tọa độ tuyệt đối ánh xạ đúng từng điểm ảnh", bad == 0, f"sai {bad}")


def test_hotkeys():
    hm = HotkeyManager()
    hm.start()
    combo = w.MOD_CONTROL | w.MOD_ALT | w.MOD_SHIFT
    err = hm.apply({"play": (combo, 0x7E), "stop_play": (combo, 0x7F)})
    check("Phím tắt: đăng ký RegisterHotKey", not err, str(err))
    hm2 = HotkeyManager()
    hm2.start()
    err2 = hm2.apply({"play": (combo, 0x7E)})
    check("Phím tắt: phát hiện bị trùng", err2.get("play") == w.ERROR_HOTKEY_ALREADY_REGISTERED, str(err2))
    hm.stop()
    err3 = hm2.apply({"play": (combo, 0x7E)})
    check("Phím tắt: giải phóng khi dừng", not err3, str(err3))
    hm2.stop()


def test_annotator():
    a = Annotator()
    out = [a.annotate(e)[1:] for e in [
        {"t": "kd", "d": 0, "vk": 0xA2}, {"t": "kd", "d": 10, "vk": 0x43}, {"t": "ku", "d": 10, "vk": 0x43},
        {"t": "ku", "d": 10, "vk": 0xA2},
        {"t": "md", "d": 0, "b": "left", "x": 5, "y": 5}, {"t": "mu", "d": 50, "b": "left", "x": 5, "y": 5},
        {"t": "md", "d": 80, "b": "left", "x": 6, "y": 5}, {"t": "mu", "d": 600, "b": "left", "x": 6, "y": 5},
        {"t": "wheel", "d": 0, "delta": 240, "x": 0, "y": 0}, {"t": "wait", "d": 1500},
    ]]
    check("Hiển thị: tổ hợp phím Ctrl + C", out[1] == ("Nhấn phím", "Ctrl + C"), str(out[1]))
    check("Hiển thị: nhận biết nhấp đúp", "Nhấp đúp" in out[6][1], str(out[6]))
    check("Hiển thị: nhấn giữ chuột", "giữ 0,6 giây" in out[7][1], str(out[7]))
    check("Hiển thị: cuộn & chờ", out[8][1] == "Cuộn lên 2 nấc" and out[9][1] == "Chờ 1,5 giây", f"{out[8]} {out[9]}")


def main():
    app = QCoreApplication(sys.argv)
    test_normalize()
    test_annotator()
    test_recorder()
    test_player()
    test_hotkeys()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
