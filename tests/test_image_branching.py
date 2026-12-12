"""Kiểm thử chức năng Rẽ nhánh theo hình ảnh (Nếu thấy → làm A, Không thấy → làm B)
và bước Chuyển bước / Chạy macro con (goto).

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_image_branching.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from PySide6.QtWidgets import QApplication

from macro.model import Annotator, Macro, MacroFormatError, validate_event
from playback.player import PlaybackOptions, Player
from ui.event_table import EventPanel
from ui.image_dialog import GotoActionDialog, ImageActionDialog
from utils.image_search import MatchResult, array_to_base64

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


class FakeSender:
    def __init__(self):
        self.log: list[tuple] = []

    def move(self, x, y):
        self.log.append(("move", x, y))

    def button(self, btn, down, x, y):
        self.log.append(("btn", btn, down, x, y))

    def wheel(self, delta, h, x, y):
        self.log.append(("wheel", delta, h, x, y))

    def key(self, vk, sc, ext, down):
        self.log.append(("key", vk, down))

    def type_text(self, text):
        self.log.append(("text", text))

    def suspend(self):
        pass

    def restore(self):
        pass

    def release_all(self):
        pass


def _make_sample_b64() -> str:
    arr = np.zeros((16, 16, 3), dtype=np.uint8)
    arr[4:12, 4:12] = [30, 140, 255]
    return array_to_base64(arr)[0]


def _run_player(events, finder, macros_map=None, repeat=1, start_index=0):
    opts = PlaybackOptions(speed=1.0, repeat=repeat, start_delay=0,
                           esc_emergency=False, follow_app=False, start_index=start_index)
    p = Player(events, opts, macros_map=macros_map)
    sender = FakeSender()
    p._sender = sender
    p._image_finder = finder
    done_reasons, fails, warns = [], [], []
    p.finished_play.connect(done_reasons.append)
    p.failed.connect(fails.append)
    p.warning.connect(warns.append)
    p.start()
    p.wait(5000)
    QApplication.processEvents()
    return sender.log, p.completed_loops, done_reasons, fails, warns


def test_model_and_annotator(b64: str):
    # 1. Lưu/đọc JSON rẽ nhánh đầy đủ (nhảy bước & chạy macro con)
    ev_jump = {
        "t": "img", "d": 0.0, "label": "Nút OK", "img": b64, "w": 16, "h": 16,
        "action": "click_left", "conf": 0.85, "timeout": 0.0,
        "on_found": "jump", "found_step": 4,
        "on_fail": "jump", "fail_step": 6,
    }
    ev_macro = {
        "t": "img", "d": 0.0, "label": "Popup", "img": b64, "w": 16, "h": 16,
        "action": "wait_only", "conf": 0.85, "timeout": 0.0,
        "on_found": "run_macro", "found_macro": "m_a", "found_macro_name": "Nhánh A",
        "on_fail": "run_macro", "fail_macro": "m_b", "fail_macro_name": "Nhánh B",
    }
    ev_goto = {"t": "goto", "d": 10.0, "mode": "jump", "step": 7}
    ev_goto_end = {"t": "goto", "d": 0.0, "mode": "end_loop"}
    m = Macro(name="Test rẽ nhánh", events=[ev_jump, ev_macro, ev_goto, ev_goto_end])
    m2 = Macro.from_dict(m.to_dict())
    check("Model: lưu/đọc JSON giữ nguyên on_found/on_fail/goto",
          m2.events[0]["on_found"] == "jump" and m2.events[0]["found_step"] == 4
          and m2.events[0]["on_fail"] == "jump" and m2.events[0]["fail_step"] == 6
          and m2.events[1]["found_macro"] == "m_a" and m2.events[1]["fail_macro"] == "m_b"
          and m2.events[2]["t"] == "goto" and m2.events[2]["step"] == 7)

    # 2. Tương thích ngược với sự kiện img cũ (không có on_found)
    old_img = {"t": "img", "d": 0.0, "img": b64, "w": 16, "h": 16, "action": "click_left", "on_fail": "skip"}
    v_old = validate_event(old_img, 0)
    check("Model: tương thích ngược sự kiện img cũ (không chứa on_found mặc định)",
          "on_found" not in v_old and v_old["on_fail"] == "skip")

    # 3. Báo lỗi khi thiếu macro đích
    bad = False
    try:
        validate_event({"t": "img", "img": b64, "on_fail": "run_macro"}, 0)
    except MacroFormatError:
        bad = True
    check("Model: báo MacroFormatError khi chọn run_macro nhưng thiếu macro đích", bad)

    # 4. Annotator hiển thị rõ nhánh rẽ tiếng Việt
    ann = Annotator()
    _, k0, d0 = ann.annotate(m2.events[0])
    _, k1, d1 = ann.annotate(m2.events[1])
    _, k2, d2 = ann.annotate(m2.events[2])
    check("Annotator: mô tả rõ nhánh Thấy / Không thấy và Chuyển bước",
          k0 == "Rẽ nhánh ảnh" and "bước 4" in d0 and "bước 6" in d0
          and "Nhánh A" in d1 and "Nhánh B" in d1
          and k2 == "Chuyển bước" and "bước số 7" in d2,
          f"{k0}: {d0}")


def test_player_if_else_jump(b64: str):
    # Macro gồm 5 bước:
    # Bước 1: Tìm hình (timeout=0): Nếu thấy -> nhấp + chạy bước 2 (next); Nếu không thấy -> nhảy bước 4
    # Bước 2: Gõ "THAY_HINH"
    # Bước 3: Goto -> nhảy bước 5 (bỏ qua nhánh Không thấy!)
    # Bước 4: Gõ "KHONG_THAY"
    # Bước 5: Gõ "KET_THUC"
    events = [
        {"t": "img", "d": 0.0, "label": "Nút A", "img": b64, "w": 16, "h": 16,
         "action": "click_left", "conf": 0.85, "timeout": 0.0,
         "on_found": "next", "on_fail": "jump", "fail_step": 4},
        {"t": "text", "d": 0.0, "text": "THAY_HINH"},
        {"t": "goto", "d": 0.0, "mode": "jump", "step": 5},
        {"t": "text", "d": 0.0, "text": "KHONG_THAY"},
        {"t": "text", "d": 0.0, "text": "KET_THUC"},
    ]

    # Trường hợp 1: TÌM THẤY HÌNH -> nhấp hình + gõ THAY_HINH + nhảy qua bước 4 -> gõ KET_THUC
    found_match = MatchResult(x=100, y=200, width=16, height=16, score=0.98)
    log1, loops1, reasons1, fails1, _ = _run_player(events, lambda *_: found_match)
    texts1 = [x[1] for x in log1 if x[0] == "text"]
    clicked1 = any(x[0] == "btn" and x[3] == 108 and x[4] == 208 for x in log1)
    check("Player (Nhảy bước): khi TÌM THẤY -> bấm hình, chạy nhánh A, bỏ qua nhánh B",
          clicked1 and texts1 == ["THAY_HINH", "KET_THUC"] and reasons1 == ["done"] and not fails1,
          f"texts={texts1}, clicked={clicked1}")

    # Trường hợp 2: KHÔNG THẤY HÌNH -> nhảy thẳng bước 4 -> gõ KHONG_THAY -> gõ KET_THUC
    log2, loops2, reasons2, fails2, _ = _run_player(events, lambda *_: None)
    texts2 = [x[1] for x in log2 if x[0] == "text"]
    clicked2 = any(x[0] == "btn" for x in log2)
    check("Player (Nhảy bước): khi KHÔNG THẤY -> không bấm, nhảy sang nhánh B",
          (not clicked2) and texts2 == ["KHONG_THAY", "KET_THUC"] and reasons2 == ["done"] and not fails2,
          f"texts={texts2}")

    # Trường hợp 3: Chạy thử từ start_index=1 (bước 2) vẫn giữ đúng bước đích số 5
    log3, _, reasons3, fails3, _ = _run_player(events, lambda *_: None, start_index=1)
    texts3 = [x[1] for x in log3 if x[0] == "text"]
    check("Player (Phát từ dòng 2): giữ đúng số thứ tự bước đích khi nhảy bước 5",
          texts3 == ["THAY_HINH", "KET_THUC"] and reasons3 == ["done"] and not fails3,
          f"texts={texts3}")


def test_player_if_else_submacros(b64: str):
    macros_map = {
        "m_a": ("Nhánh Có Hình", [{"t": "text", "d": 0.0, "text": "MACRO_A"}]),
        "m_b": ("Nhánh Không Có Hình", [{"t": "text", "d": 0.0, "text": "MACRO_B"}]),
        "m_loop": ("Đệ quy lỗi", [{"t": "goto", "d": 0.0, "mode": "run_macro", "macro": "m_loop", "macro_name": "Đệ quy lỗi"}]),
    }
    events = [
        {"t": "img", "d": 0.0, "label": "Kiểm tra", "img": b64, "w": 16, "h": 16,
         "action": "wait_only", "conf": 0.85, "timeout": 0.0,
         "on_found": "run_macro", "found_macro": "m_a", "found_macro_name": "Nhánh Có Hình",
         "on_fail": "run_macro", "fail_macro": "m_b", "fail_macro_name": "Nhánh Không Có Hình"},
        {"t": "text", "d": 0.0, "text": "SAU_NHANH"},
    ]
    found_match = MatchResult(x=50, y=50, width=16, height=16, score=0.95)
    log_a, _, r_a, f_a, _ = _run_player(events, lambda *_: found_match, macros_map=macros_map)
    log_b, _, r_b, f_b, _ = _run_player(events, lambda *_: None, macros_map=macros_map)
    ta = [x[1] for x in log_a if x[0] == "text"]
    tb = [x[1] for x in log_b if x[0] == "text"]
    check("Player (Macro con): thấy hình chạy Macro A, không thấy chạy Macro B rồi tiếp tục",
          ta == ["MACRO_A", "SAU_NHANH"] and tb == ["MACRO_B", "SAU_NHANH"] and r_a == ["done"] and r_b == ["done"],
          f"A={ta}, B={tb}")

    # Kết thúc vòng lặp (end_loop) khi không thấy ở lần 1, thấy ở lần 2 (repeat=2)
    calls = {"n": 0}
    def finder_2nd(*_):
        calls["n"] += 1
        return found_match if calls["n"] >= 2 else None

    ev_endloop = [
        {"t": "img", "d": 0.0, "label": "Đợi", "img": b64, "w": 16, "h": 16,
         "action": "wait_only", "conf": 0.85, "timeout": 0.0,
         "on_found": "next", "on_fail": "end_loop"},
        {"t": "text", "d": 0.0, "text": "DA_THAY_LAN_2"},
    ]
    log_el, loops_el, r_el, f_el, _ = _run_player(ev_endloop, finder_2nd, repeat=2)
    tel = [x[1] for x in log_el if x[0] == "text"]
    check("Player (Kết thúc vòng): không thấy vòng 1 bỏ sang vòng 2, vòng 2 chạy tiếp",
          loops_el == 2 and tel == ["DA_THAY_LAN_2"] and r_el == ["done"] and not f_el,
          f"loops={loops_el}, texts={tel}")

    # Dừng phát sạch (on_found='stop') dù repeat=5
    ev_stop = [
        {"t": "img", "d": 0.0, "label": "Xong", "img": b64, "w": 16, "h": 16,
         "action": "wait_only", "conf": 0.85, "timeout": 0.0,
         "on_found": "stop", "on_fail": "skip"},
        {"t": "text", "d": 0.0, "text": "KHONG_CHAY"},
    ]
    log_st, loops_st, r_st, f_st, _ = _run_player(ev_stop, lambda *_: found_match, repeat=5)
    check("Player (Dừng phát): on_found='stop' dừng sạch sau vòng 1, reason='done'",
          loops_st == 1 and log_st == [] and r_st == ["done"] and not f_st,
          f"loops={loops_st}, reasons={r_st}")

    # Bảo vệ chống đệ quy vô hạn (> 8 tầng)
    ev_rec = [{"t": "goto", "d": 0.0, "mode": "run_macro", "macro": "m_loop", "macro_name": "Đệ quy lỗi"}]
    _, _, r_rec, f_rec, _ = _run_player(ev_rec, lambda *_: None, macros_map=macros_map)
    check("Player (An toàn): chặn gọi lồng quá 8 tầng với thông báo tiếng Việt rõ ràng",
          r_rec == ["error"] and bool(f_rec) and "8 tầng" in f_rec[0], f"fails={f_rec}")


def test_dialogs(b64: str):
    steps = [(1, "Nhấp chuột trái"), (2, "Gõ văn bản")]
    macros = [("m1", "Macro Nhánh A (3 bước)"), ("m2", "Macro Nhánh B (2 bước)")]

    ev = {
        "t": "img", "d": 0.0, "label": "Nút X", "img": b64, "w": 16, "h": 16,
        "action": "click_left", "conf": 0.85, "timeout": 2.0, "found_delay": 1.25,
        "on_found": "run_macro", "found_macro": "m1", "found_macro_name": "Macro Nhánh A",
        "on_fail": "jump", "fail_step": 2,
    }
    dlg = ImageActionDialog(event=ev, step_choices=steps, macro_choices=macros)
    out = dlg.result_event()
    check("ImageActionDialog: gộp 1 mục Khi tìm thấy nạp/xuất đúng run_macro + click trước + found_delay",
          out["on_found"] == "run_macro" and out["found_macro"] == "m1"
          and out["found_macro_name"] == "Macro Nhánh A"
          and out["action"] == "click_left" and dlg.branch_found.click_before()
          and out["on_fail"] == "jump" and out["fail_step"] == 2
          and out.get("found_delay") == 1.25,
          str({k: out.get(k) for k in ("action", "on_found", "found_macro", "on_fail", "fail_step", "found_delay")}))
    # Tắt checkbox "nhấp trước" -> xuất action=wait_only
    dlg.branch_found.chk_click_before.setChecked(False)
    out_noclick = dlg.result_event()
    check("ImageActionDialog: bỏ chọn nhấp trước -> xuất action=wait_only",
          out_noclick["action"] == "wait_only" and out_noclick["on_found"] == "run_macro")
    dlg.close()

    gdlg = GotoActionDialog(event={"t": "goto", "d": 50.0, "mode": "run_macro", "macro": "m2"},
                            step_choices=steps, macro_choices=macros)
    gout = gdlg.result_event()
    check("GotoActionDialog: nạp và xuất đúng bước chạy macro con",
          gout["t"] == "goto" and gout["mode"] == "run_macro"
          and gout["macro"] == "m2" and gout["macro_name"] == "Macro Nhánh B",
          str(gout))
    gdlg.close()


def test_found_delay(b64: str):
    # 1. Model validate + Annotator hiển thị thời gian đợi sau khi tìm thấy
    ev = {
        "t": "img", "d": 0.0, "label": "Nút Xác nhận", "img": b64, "w": 16, "h": 16,
        "action": "click_left", "conf": 0.85, "timeout": 0.0, "found_delay": 0.25,
        "on_fail": "skip",
    }
    v = validate_event(ev, 0)
    v_zero = validate_event({**ev, "found_delay": 0.0}, 0)
    ann = Annotator()
    _, _, desc = ann.annotate(v)
    check("FoundDelay Model & Annotator: lưu found_delay > 0, bỏ khi = 0 và hiển thị mô tả",
          v.get("found_delay") == 0.25 and "found_delay" not in v_zero and "0,25 giây" in desc,
          f"desc={desc}")

    # 2. Player thực sự đợi >= 0.25s sau khi thấy ảnh rồi mới bấm chuột
    found_match = MatchResult(x=100, y=100, width=16, height=16, score=0.99)
    t_found = {}
    t_click = {}

    class TimedSender(FakeSender):
        def button(self, btn, down, x, y):
            if down and "t" not in t_click:
                t_click["t"] = time.perf_counter()
            super().button(btn, down, x, y)

    def finder_record(*_):
        t_found["t"] = time.perf_counter()
        return found_match

    opts = PlaybackOptions(speed=1.0, repeat=1, start_delay=0, esc_emergency=False, follow_app=False)
    p = Player([ev], opts)
    sender = TimedSender()
    p._sender = sender
    p._image_finder = finder_record
    statuses: list[str] = []
    p.status_message.connect(statuses.append)
    p.start()
    p.wait(5000)
    QApplication.processEvents()
    waited = t_click.get("t", 0.0) - t_found.get("t", 0.0)
    has_wait_status = any("đợi 0,25 giây" in s for s in statuses)
    check("FoundDelay Player: đợi đúng khoảng thời gian sau khi thấy ảnh rồi mới bấm",
          0.22 <= waited <= 0.65 and has_wait_status and len(sender.log) == 2,
          f"waited={waited:.3f}s, statuses={statuses}")

    # 3. Khi KHÔNG thấy ảnh thì KHÔNG đợi found_delay
    t0 = time.perf_counter()
    log_nf, _, r_nf, f_nf, _ = _run_player([ev], lambda *_: None)
    dt_nf = time.perf_counter() - t0
    check("FoundDelay Player: không đợi found_delay khi không tìm thấy ảnh",
          dt_nf < 0.15 and log_nf == [] and r_nf == ["done"] and not f_nf,
          f"dt={dt_nf:.3f}s")


def test_end_button_loop_flow(b64: str):
    # Mô phỏng đúng kịch bản người dùng:
    # Bước 1: Tìm hình ảnh -> thấy: chạy tiếp bước 2; không thấy: nhảy bước 4 (giống bước 57)
    # Bước 2: Quy trình chính (giống bước 2..55)
    # Bước 3: Bấm nút End trên EventPanel -> chèn bước End (Hết vòng) (giống bước 56)
    # Bước 4: Quy trình khi không thấy ảnh (giống bước 57+)
    panel = EventPanel()
    ev_list = [
        {"t": "img", "d": 0.0, "label": "Ảnh mục tiêu", "img": b64, "w": 16, "h": 16,
         "action": "wait_only", "conf": 0.85, "timeout": 0.0,
         "on_found": "next", "on_fail": "jump", "fail_step": 4},
        {"t": "text", "d": 0.0, "text": "QUY_TRINH_CHINH"},
        {"t": "text", "d": 0.0, "text": "NHANH_KHONG_THAY"},
    ]
    panel.model.set_events(ev_list)
    panel.set_editing_enabled(True)
    panel.select_source_rows([1])  # chọn bước 2
    panel.btn_add_end.click()      # bấm 1 chạm nút End -> chèn ngay thành bước 3!
    inserted = panel.model.events[2]
    ann = Annotator()
    _, k_end, d_end = ann.annotate(inserted)
    check("Nút End 1 chạm: chèn bước End (Hết vòng) ngay sau dòng đang chọn",
          len(panel.model.events) == 4 and inserted["t"] == "goto" and inserted["mode"] == "end_loop"
          and k_end == "End (Hết vòng)" and "Kết thúc vòng lặp" in d_end,
          f"row3={inserted}, label={k_end}")

    # Chạy 2 vòng lặp: Vòng 1 thấy ảnh -> chạy QUY_TRINH_CHINH rồi gặp End (KHÔNG rơi xuống bước 4);
    # Vòng 2 không thấy ảnh -> nhảy thẳng bước 4 chạy NHANH_KHONG_THAY!
    found_match = MatchResult(x=20, y=20, width=16, height=16, score=0.99)
    calls = {"n": 0}
    def finder_alt(*_):
        calls["n"] += 1
        return found_match if calls["n"] == 1 else None

    log, loops, reasons, fails, _ = _run_player(panel.model.events, finder_alt, repeat=2)
    texts = [x[1] for x in log if x[0] == "text"]
    check("Player + Nút End: vòng 1 thấy ảnh dừng vòng ở End (không chạy bước 4), vòng 2 không thấy nhảy sang bước 4",
          loops == 2 and texts == ["QUY_TRINH_CHINH", "NHANH_KHONG_THAY"] and reasons == ["done"] and not fails,
          f"loops={loops}, texts={texts}")
    panel.close()


def main():
    app = QApplication(sys.argv)
    b64 = _make_sample_b64()
    test_model_and_annotator(b64)
    test_player_if_else_jump(b64)
    test_player_if_else_submacros(b64)
    test_dialogs(b64)
    test_found_delay(b64)
    test_end_button_loop_flow(b64)
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
