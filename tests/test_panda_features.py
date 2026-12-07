"""Kiểm thử các tính năng mới của Panda Macro:
- Thương hiệu Panda Macro & tương thích ngược định dạng vietmacro cũ
- Bộ chọn tọa độ CoordinatePicker (kính lúp 4×) & click vào cột X/Y
- Gõ văn bản tiếng Việt Unicode (hỗ trợ {NGAY}, {GIO} + Enter)
- Dọn di chuyển chuột thừa (giữ nguyên tổng thời lượng)

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_panda_features.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog

from macro.model import Annotator, Macro
from macro.storage import MacroStore
from playback.player import PlaybackOptions, Player
from ui.coord_picker import CoordDialog, CoordinatePicker, TextActionDialog
from ui.event_table import COL_X, EventPanel
from utils.paths import APP_DISPLAY_NAME, APP_NAME

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(sec: float = 0.05) -> None:
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


class FakeTextSender:
    def __init__(self):
        self.typed = []
        self.keys = []

    def type_text(self, txt): self.typed.append(txt)
    def key(self, vk, sc, ext, down): self.keys.append((vk, down))
    def move(self, x, y): pass
    def button(self, b, down, x, y): pass
    def wheel(self, d, h, x, y): pass
    def release_all(self): pass
    def suspend(self): pass
    def restore(self): pass


def test_rebrand_and_compat():
    check("Thương hiệu: đổi tên sang Panda Macro",
          APP_NAME == "PandaMacro" and APP_DISPLAY_NAME == "Panda Macro")
    # Đọc file định dạng vietmacro cũ vẫn thành công
    legacy = {"format": "vietmacro", "version": 1, "name": "Macro cũ", "events": [{"t": "wait", "d": 100}]}
    m = Macro.from_dict(legacy)
    check("Tương thích ngược: mở được file định dạng vietmacro cũ",
          m.name == "Macro cũ" and m.to_dict()["format"] == "pandamacro")


def test_coordinate_picker_and_table_click():
    scr = np.full((400, 600, 3), (30, 80, 180), dtype=np.uint8)
    picker = CoordinatePicker(scr, (-100, 50, 600, 400))
    picker.resize(600, 400)
    picker.show()
    pump(0.05)
    mv = QMouseEvent(QEvent.MouseMove, QPointF(250, 120), QPointF(250, 120), Qt.NoButton, Qt.NoButton, Qt.NoModifier)
    pr = QMouseEvent(QEvent.MouseButtonPress, QPointF(250, 120), QPointF(250, 120), Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    picker.mouseMoveEvent(mv)
    picker.mousePressEvent(pr)
    pump(0.05)
    check("Chọn tọa độ kính lúp: lấy đúng tọa độ vật lý đa màn hình",
          picker.result() == QDialog.DialogCode.Accepted and (picker.picked_x, picker.picked_y) == (150, 170),
          f"({picker.picked_x}, {picker.picked_y})")
    picker.close()

    # CoordDialog tạo thao tác nhấp đúp
    dlg = CoordDialog(320, 480, edit_mode=False)
    dlg.combo_action.setCurrentIndex(1)  # double_click
    built = dlg.build_events()
    check("Hộp thoại tọa độ: tạo đúng chuỗi 4 sự kiện nhấp đúp tại (320, 480)",
          len(built) == 4 and all((e["x"], e["y"]) == (320, 480) for e in built))
    dlg.close()

    # Click vào ô tọa độ X trong bảng phát tín hiệu pick_coord_requested
    panel = EventPanel()
    panel.name_edit.setEnabled(True)
    panel.set_editing_enabled(True)
    events = [
        {"t": "move", "d": 100, "x": 10, "y": 10},
        {"t": "move", "d": 150, "x": 20, "y": 20},
        {"t": "md", "d": 50, "b": "left", "x": 100, "y": 200, "rx": 10, "ry": 20},
        {"t": "mu", "d": 40, "b": "left", "x": 100, "y": 200},
    ]
    panel.model.set_events(events)
    picked_rows = []
    panel.pick_coord_requested.connect(picked_rows.append)
    panel._on_cell_clicked(panel.proxy.index(2, COL_X))
    check("Bảng thao tác: click vào cột Tọa độ X phát yêu cầu chọn tọa độ", picked_rows == [2], str(picked_rows))

    # Cập nhật tọa độ đồng bộ cho cặp md + mu
    panel.model.set_coords([2, 3], 555, 666)
    check("Cập nhật tọa độ: đổi cả X, Y và xóa rx, ry cũ",
          (events[2]["x"], events[2]["y"]) == (555, 666) and "rx" not in events[2]
          and (events[3]["x"], events[3]["y"]) == (555, 666))

    # Dọn di chuyển chuột thừa: giữ nguyên tổng thời lượng 340 ms
    before_dur = sum(e["d"] for e in events)
    removed = panel.model.clean_mouse_moves()
    after_dur = sum(e["d"] for e in events)
    check("Dọn chuột thừa: xóa 2 bước move & bảo toàn tổng thời lượng",
          removed == 2 and len(events) == 2 and abs(before_dur - after_dur) < 0.1 and events[0]["d"] == 300.0,
          f"removed={removed}, dur {before_dur}->{after_dur}")
    panel.close()


def test_unicode_text_action():
    dlg = TextActionDialog()
    dlg.edit_text.setPlainText("Đã ký duyệt ngày {NGAY}")
    dlg.chk_enter.setChecked(True)
    ev = dlg.result_event()
    dlg.close()

    ann = Annotator()
    _, kind, detail = ann.annotate(ev)
    check("Gõ chữ: mô tả tiếng Việt trên bảng", kind == "Gõ văn bản" and "+ Enter" in detail, f"{kind} | {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        store = MacroStore(Path(tmp))
        m = Macro(name="Test gõ chữ", events=[ev])
        store.save(m)
        loaded = MacroStore(Path(tmp)).load_all()[0]
        check("Gõ chữ: lưu/mở JSON giữ nguyên tiếng Việt có dấu", loaded.events[0]["text"] == ev["text"])

    p = Player([ev], PlaybackOptions(esc_emergency=False))
    fake = FakeTextSender()
    p._sender = fake
    reasons = []
    p.finished_play.connect(reasons.append)
    p.start()
    while p.isRunning():
        pump(0.01)
    pump(0.05)
    today = datetime.now().strftime("%d/%m/%Y")
    check("Phát gõ chữ: thay thế {NGAY} và tự nhấn Enter",
          reasons == ["done"] and fake.typed == [f"Đã ký duyệt ngày {today}"]
          and fake.keys == [(0x0D, True), (0x0D, False)],
          f"typed={fake.typed}, keys={fake.keys}")


def main():
    app = QApplication(sys.argv)
    test_rebrand_and_compat()
    test_coordinate_picker_and_table_click()
    test_unicode_text_action()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
