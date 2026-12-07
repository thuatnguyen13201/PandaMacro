"""Kiểm thử chức năng Tìm kiếm theo hình ảnh (thuật toán, lưu trữ, phát lại, giao diện).

Chạy: python -X utf8 tests/test_image_search.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog

from macro.model import Annotator, Macro, MacroFormatError
from macro.storage import MacroStore
from playback.player import PlaybackOptions, Player
from ui.image_dialog import ImageActionDialog
from ui.snip_overlay import ScreenSnipper
from utils.image_search import MatchResult, array_to_base64, base64_to_array, find_template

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

    def move(self, x, y): self.calls.append((time.perf_counter(), "move", x, y))
    def button(self, b, down, x, y): self.calls.append((time.perf_counter(), "btn", b, down, x, y))
    def wheel(self, d, h, x, y): self.calls.append((time.perf_counter(), "wheel", d, h, x, y))
    def key(self, vk, sc, ext, down): self.calls.append((time.perf_counter(), "key", vk, down))
    def release_all(self): pass
    def suspend(self): pass
    def restore(self): pass


def make_button_patch(w: int, h: int, color: tuple[int, int, int]) -> np.ndarray:
    arr = np.full((h, w, 3), color, dtype=np.uint8)
    # Vẽ viền + chữ/hình bên trong để có cấu trúc rõ ràng
    arr[0:2, :, :] = 255
    arr[-2:, :, :] = 30
    arr[:, 0:2, :] = 255
    arr[:, -2:, :] = 30
    arr[h // 3:2 * h // 3, w // 4:3 * w // 4, :] = 245
    return arr


def test_matching():
    rng = np.random.default_rng(42)
    screen = rng.integers(30, 120, size=(1080, 1920, 3), dtype=np.uint8)
    tpl = make_button_patch(96, 36, (29, 95, 217))  # nút xanh dương
    # Đặt một nút khác màu (đỏ) cùng cấu trúc tại (200, 150) để thử chống khớp nhầm
    screen[150:186, 200:296] = make_button_patch(96, 36, (220, 50, 55))
    # Đặt nút thật tại (1234, 678)
    screen[678:714, 1234:1330] = tpl

    t0 = time.perf_counter()
    res = find_template(screen, tpl, confidence=0.90, screen_origin=(-1920, 0))
    ms = (time.perf_counter() - t0) * 1000
    check("Tìm hình: khớp chính xác trên 1080p + tọa độ đa màn hình",
          res is not None and (res.x, res.y) == (-1920 + 1234, 678) and res.score > 0.99,
          f"{res} ({ms:.0f} ms)")
    check("Tìm hình: tốc độ quét 1080p siêu nhanh (< 220 ms)", ms < 220, f"{ms:.0f} ms")

    # Ca khó: 15 nút màu xám/đỏ cùng hình dáng + 1 nút màu xanh duy nhất -> tìm đúng nút màu xanh
    crowded = rng.integers(30, 120, size=(1080, 1920, 3), dtype=np.uint8)
    for idx in range(15):
        cy = 40 + (idx // 5) * 120
        cx = 50 + (idx % 5) * 260
        crowded[cy:cy + 36, cx:cx + 96] = make_button_patch(96, 36, (120, 120, 125) if idx % 2 == 0 else (220, 50, 55))
    crowded[820:856, 1420:1516] = tpl
    res_crowd = find_template(crowded, tpl, confidence=0.90)
    check("Tìm hình: phân biệt đúng nút màu xanh giữa 15 nút cùng hình dáng khác màu",
          res_crowd is not None and (res_crowd.x, res_crowd.y) == (1420, 820), str(res_crowd))

    # Nhiễu nhẹ
    noisy = screen.copy()
    noise = rng.integers(-6, 7, size=tpl.shape, dtype=np.int16)
    noisy[678:714, 1234:1330] = np.clip(tpl.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    res2 = find_template(noisy, tpl, confidence=0.85)
    check("Tìm hình: chịu được nhiễu nhẹ (±6)", res2 is not None and (res2.x, res2.y) == (1234, 678),
          f"score={res2.score:.3f}" if res2 else "None")

    # Xóa nút xanh, chỉ còn nút đỏ -> không được khớp nhầm!
    only_red = screen.copy()
    only_red[678:714, 1234:1330] = rng.integers(30, 120, size=tpl.shape, dtype=np.uint8)
    res3 = find_template(only_red, tpl, confidence=0.85)
    check("Tìm hình: không khớp nhầm hình khác màu", res3 is None, str(res3))

    # Tìm trong vùng cố định (region)
    res_in = find_template(screen, tpl, confidence=0.90, region=(1200, 650, 200, 120))
    check("Tìm hình: tìm trong vùng cố định (trúng)",
          res_in is not None and (res_in.x, res_in.y) == (1234, 678), str(res_in))
    res_out = find_template(screen, tpl, confidence=0.90, region=(0, 0, 500, 500))
    check("Tìm hình: giới hạn vùng không khớp ngoài vùng", res_out is None, str(res_out))

    # Ảnh mẫu đơn sắc
    solid_scr = np.full((200, 300, 3), (40, 40, 40), dtype=np.uint8)
    solid_tpl = np.full((20, 30, 3), (20, 200, 80), dtype=np.uint8)
    solid_scr[80:100, 120:150] = solid_tpl
    res4 = find_template(solid_scr, solid_tpl, confidence=0.95)
    check("Tìm hình: hỗ trợ ảnh đơn sắc", res4 is not None and (res4.x, res4.y) == (120, 80), str(res4))


def test_storage_and_annotator():
    tpl = make_button_patch(40, 20, (29, 95, 217))
    b64, w_px, h_px = array_to_base64(tpl)
    arr = base64_to_array(b64)
    check("Ảnh mẫu: mã hóa/giải mã base64 giữ nguyên pixel", np.array_equal(arr, tpl))

    ev = {
        "t": "img", "d": 100, "label": "Nút Lưu", "img": b64, "w": w_px, "h": h_px,
        "action": "click_left", "conf": 0.85, "timeout": 5.0, "on_fail": "stop",
    }
    ann = Annotator()
    _, kind, detail = ann.annotate(ev)
    check("Hiển thị: mô tả thao tác tìm hình ảnh",
          kind == "Tìm hình ảnh" and "Nút Lưu" in detail and "Nhấp chuột trái" in detail, f"{kind} | {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        store = MacroStore(Path(tmp))
        m = Macro(name="Macro có ảnh", events=[ev])
        store.save(m)
        loaded = MacroStore(Path(tmp)).load_all()[0]
        check("Lưu/mở: giữ nguyên sự kiện tìm hình ảnh", loaded.events[0]["img"] == b64 and loaded.events[0]["label"] == "Nút Lưu")

    try:
        Macro.from_dict({"format": "vietmacro", "version": 1, "events": [{"t": "img", "img": "x"}]})
        check("Kiểm tra lỗi: từ chối sự kiện ảnh thiếu dữ liệu", False)
    except MacroFormatError:
        check("Kiểm tra lỗi: từ chối sự kiện ảnh thiếu dữ liệu", True)


def test_playback_image():
    tpl = make_button_patch(20, 20, (10, 100, 200))
    b64, w_px, h_px = array_to_base64(tpl)

    # 1. Tìm thấy trễ sau 2 lần quét -> double_click đúng tâm & giữ nhịp bước sau
    ev_dc = {"t": "img", "d": 0, "label": "Biểu tượng", "img": b64, "w": w_px, "h": h_px,
             "action": "double_click", "conf": 0.85, "timeout": 2.0, "on_fail": "stop"}
    ev_after = {"t": "move", "d": 150, "x": 9, "y": 9}
    p = Player([ev_dc, ev_after], PlaybackOptions(esc_emergency=False))
    fake = FakeSender()
    p._sender = fake
    tries = [0]

    def finder(_arr, _conf):
        tries[0] += 1
        return MatchResult(500, 300, 20, 20, 0.99) if tries[0] >= 2 else None

    p._image_finder = finder
    reasons = []
    p.finished_play.connect(reasons.append)
    p.start()
    while p.isRunning():
        pump(0.01)
    pump(0.05)
    btns = [c for c in fake.calls if c[1] == "btn"]
    moves = [c for c in fake.calls if c[1] == "move"]
    gap_ms = (moves[0][0] - btns[-1][0]) * 1000 if btns and moves else -1
    check("Phát tìm hình: chờ hình xuất hiện + nhấp đúp đúng tâm (510, 310)",
          reasons == ["done"] and len(btns) == 4 and btns[0][4:6] == (510, 310),
          f"tries={tries[0]}, btns={len(btns)}, pos={btns[0][4:6] if btns else None}")
    check("Phát tìm hình: bù thời gian chờ để giữ delay bước sau (~150 ms)",
          80 <= gap_ms <= 260, f"{gap_ms:.0f} ms")

    # 2. Không thấy -> on_fail="skip"
    ev_skip = dict(ev_dc, action="click_left", timeout=0.1, on_fail="skip")
    p2 = Player([ev_skip, ev_after], PlaybackOptions(esc_emergency=False))
    fake2 = FakeSender()
    p2._sender = fake2
    p2._image_finder = lambda *_: None
    warns, r2 = [], []
    p2.warning.connect(warns.append)
    p2.finished_play.connect(r2.append)
    p2.start()
    while p2.isRunning():
        pump(0.01)
    pump(0.05)
    check("Phát tìm hình: không thấy -> bỏ qua và tiếp tục",
          r2 == ["done"] and len(warns) == 1 and any(c[1] == "move" for c in fake2.calls), str(warns))

    # 3. Không thấy -> on_fail="stop"
    ev_stop = dict(ev_dc, timeout=0.1, on_fail="stop")
    p3 = Player([ev_stop, ev_after], PlaybackOptions(esc_emergency=False))
    fake3 = FakeSender()
    p3._sender = fake3
    p3._image_finder = lambda *_: None
    errs, r3 = [], []
    p3.failed.connect(errs.append)
    p3.finished_play.connect(r3.append)
    p3.start()
    while p3.isRunning():
        pump(0.01)
    pump(0.05)
    check("Phát tìm hình: không thấy -> dừng và báo lỗi",
          r3 == ["error"] and errs and not fake3.calls, str(errs))

    # 4. Chờ không giới hạn (wait_forever=True, action="wait_only"):
    #    chỉ khi hình xuất hiện mới chạy bước tiếp theo (kể cả khi timeout đặt rất nhỏ)
    ev_wait = {"t": "img", "d": 0, "label": "Màn hình chính", "img": b64, "w": w_px, "h": h_px,
               "action": "wait_only", "conf": 0.85, "timeout": 0.05, "on_fail": "stop", "wait_forever": True}
    ev_next = {"t": "kd", "d": 0, "vk": 0x41, "sc": 0, "ext": 0}
    p_wait = Player([ev_wait, ev_next], PlaybackOptions(esc_emergency=False))
    fake_w = FakeSender()
    p_wait._sender = fake_w
    scans = [0]
    appeared = [False]
    next_before_appear = [False]

    def wait_finder(_arr, _conf):
        scans[0] += 1
        if fake_w.calls:
            next_before_appear[0] = True
        if scans[0] >= 4:
            appeared[0] = True
            return MatchResult(10, 20, 20, 20, 0.99)
        return None

    p_wait._image_finder = wait_finder
    statuses, r_w = [], []
    p_wait.status_message.connect(statuses.append)
    p_wait.finished_play.connect(r_w.append)
    p_wait.start()
    while p_wait.isRunning():
        pump(0.01)
    pump(0.05)
    check("Chờ hình xuất hiện: đứng chờ tới khi thấy hình rồi mới chạy bước tiếp theo",
          r_w == ["done"] and appeared[0] and not next_before_appear[0]
          and len(fake_w.calls) == 1 and fake_w.calls[0][1] == "key",
          f"scans={scans[0]}, calls={fake_w.calls}")
    check("Chờ hình xuất hiện: cập nhật trạng thái đang chờ và xóa khi thấy",
          any("Đang chờ hình" in s for s in statuses) and statuses[-1] == "", str(statuses))

    # 5. Dừng ngay trong lúc đang chờ vô hạn
    ev_long = dict(ev_wait)
    p4 = Player([ev_long], PlaybackOptions(esc_emergency=False))
    p4._sender = FakeSender()
    p4._image_finder = lambda *_: None
    r4 = []
    p4.finished_play.connect(r4.append)
    p4.start()
    pump(0.15)
    t_s = time.perf_counter()
    p4.stop()
    p4.wait(1000)
    stop_ms = (time.perf_counter() - t_s) * 1000
    pump(0.05)
    check("Phát tìm hình: dừng ngay lập tức khi đang chờ (< 100 ms)",
          stop_ms < 100 and r4 == ["stopped"], f"{stop_ms:.0f} ms")


def test_dialog():
    tpl = make_button_patch(32, 18, (29, 95, 217))
    b64, w_px, h_px = array_to_base64(tpl)
    ev = {"t": "img", "d": 50, "label": "Nút OK", "img": b64, "w": w_px, "h": h_px,
          "action": "click_right", "conf": 0.9, "timeout": 12.5, "on_fail": "skip",
          "region": [100, 200, 400, 300]}
    dlg = ImageActionDialog(event=ev)
    out = dlg.result_event()
    check("Giao diện: hộp thoại nạp và xuất cấu hình hình ảnh + vùng tìm đúng",
          out["label"] == "Nút OK" and out["action"] == "click_right"
          and out["conf"] == 0.9 and out["timeout"] == 12.5 and out["on_fail"] == "skip"
          and out.get("region") == [100, 200, 400, 300]
          and out["w"] == 32 and out["h"] == 18 and dlg.btn_ok.isEnabled(), str(out))
    # Kiểm tra tạm làm trong suốt không làm đóng dialog
    dlg.show()
    pump(0.05)
    dlg._set_app_transparent(True)
    visible_while_transparent = dlg.isVisible() and dlg.windowOpacity() == 0.0
    dlg._set_app_transparent(False)
    check("Giao diện: tạm ẩn bằng opacity không đóng dialog",
          visible_while_transparent and dlg.isVisible() and dlg.windowOpacity() == 1.0)
    dlg.close()

    # Kiểm tra chế độ preset "Chờ hình ảnh xuất hiện"
    dlg_wait = ImageActionDialog(wait_preset=True)
    dlg_wait._img_b64, dlg_wait._img_w, dlg_wait._img_h = b64, w_px, h_px
    out_w = dlg_wait.result_event()
    check("Giao diện: preset Chờ hình ảnh bật sẵn wait_only + wait_forever",
          out_w["action"] == "wait_only" and out_w.get("wait_forever") is True
          and not dlg_wait.spin_timeout.isEnabled() and not dlg_wait.combo_fail.isEnabled(), str(out_w))
    dlg_wait.close()

    # Kiểm tra kéo chọn vùng chụp trên ScreenSnipper (mode="image" & mode="region")
    fake_screen = np.zeros((400, 600, 3), dtype=np.uint8)
    fake_screen[50:150, 100:250] = (29, 95, 217)
    for mode in ("image", "region"):
        snip = ScreenSnipper(fake_screen, (0, 0, 600, 400), mode=mode)
        snip.resize(600, 400)
        snip.show()
        pump(0.05)
        press = QMouseEvent(QEvent.MouseButtonPress, QPointF(100, 50), QPointF(100, 50), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        move = QMouseEvent(QEvent.MouseMove, QPointF(249, 149), QPointF(249, 149), Qt.NoButton, Qt.LeftButton, Qt.NoModifier)
        rel = QMouseEvent(QEvent.MouseButtonRelease, QPointF(249, 149), QPointF(249, 149), Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
        snip.mousePressEvent(press)
        snip.mouseMoveEvent(move)
        snip.mouseReleaseEvent(rel)
        pump(0.05)
        ok_rect = snip.captured_rect == (100, 50, 150, 100) and snip.result() == QDialog.DialogCode.Accepted
        if mode == "image":
            check("Chụp màn hình: kéo chọn vùng ảnh mẫu thành công",
                  ok_rect and bool(snip.captured_b64) and (snip.captured_w, snip.captured_h) == (150, 100),
                  f"rect={snip.captured_rect}, size=({snip.captured_w},{snip.captured_h})")
        else:
            check("Chụp màn hình: kéo chọn vùng tìm kiếm thành công", ok_rect, f"rect={snip.captured_rect}")
        snip.close()


def main():
    app = QApplication(sys.argv)
    test_matching()
    test_storage_and_annotator()
    test_playback_image()
    test_dialog()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
