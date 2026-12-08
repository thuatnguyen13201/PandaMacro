"""Kiểm thử các tính năng mới của Panda Macro v1.2.0:
- Hoàn tác / Làm lại (Ctrl+Z / Ctrl+Y) trong EventModel & EventPanel
- Thanh điều khiển mini nổi (FloatingMiniBar)
- Phím tắt riêng cho từng macro (Macro.hotkey, MacroListPanel, HotkeyManager, MainWindow)
- Cập nhật 1 chạm trỏ thẳng GitHub thuatnguyen13201/PandaMacro

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_v12_features.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from macro.model import Macro
from macro.storage import MacroStore
from settings.settings import Settings
from shortcuts.hotkeys import HotkeyManager
from ui import theme
from ui.event_table import EventModel, EventPanel
from ui.floating_bar import FloatingMiniBar
from ui.macro_list import MacroListPanel
from ui.main_window import MainWindow
from ui.update_dialog import UpdateDialog
from ui.widgets import HotkeyEdit
from utils import winapi as w
from utils.paths import APP_VERSION
from utils.updater import DEFAULT_UPDATE_REPO, ReleaseInfo

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def test_undo_redo():
    panel = EventPanel()
    m = panel.model
    base = [
        {"t": "move", "x": 10, "y": 20, "d": 100.0},
        {"t": "md", "b": "left", "x": 100, "y": 200, "d": 50.0},
        {"t": "mu", "b": "left", "x": 100, "y": 200, "d": 20.0},
    ]
    m.set_events([dict(e) for e in base])
    panel.set_editing_enabled(True)
    check("Undo/Redo: trạng thái ban đầu chưa có lịch sử",
          not m.can_undo() and not m.can_redo() and not panel.btn_undo.isEnabled() and not panel.btn_redo.isEnabled())

    # 1. Xóa dòng rồi hoàn tác / làm lại
    m.delete_rows([1])
    check("Undo/Redo: xóa dòng bật nút Hoàn tác",
          len(m.events) == 2 and m.can_undo() and panel.btn_undo.isEnabled())
    m.undo()
    check("Undo/Redo: hoàn tác khôi phục đủ 3 thao tác",
          len(m.events) == 3 and m.events[1]["t"] == "md" and m.can_redo() and panel.btn_redo.isEnabled())
    m.redo()
    check("Undo/Redo: làm lại áp dụng lại bước xóa",
          len(m.events) == 2 and m.can_undo() and not m.can_redo())
    m.undo()

    # 2. Đổi tọa độ, di chuyển dòng, dọn move
    m.set_coords([1, 2], 555, 666)
    m.move_rows([0], 3)
    m.clean_mouse_moves()
    check("Undo/Redo: sau chuỗi sửa (đổi tọa độ + kéo thả + dọn move)",
          len(m.events) == 2 and m.events[0]["x"] == 555)
    m.undo()  # khôi phục move
    m.undo()  # khôi phục vị trí dòng
    m.undo()  # khôi phục tọa độ 100, 200
    check("Undo/Redo: hoàn tác liên tiếp 3 bước về đúng trạng thái gốc",
          len(m.events) == 3 and m.events[0]["t"] == "move" and m.events[1]["x"] == 100)

    # 3. Giới hạn 30 bước lịch sử
    for i in range(40):
        m.set_delay_rows([0], float(i + 1))
    steps = 0
    while m.undo():
        steps += 1
    check("Undo/Redo: giới hạn tối đa 30 bước trong lịch sử", steps == 30, f"steps={steps}")

    # 4. Đổi macro xóa sạch lịch sử cũ
    m.set_events([{"t": "wait", "d": 100.0}])
    check("Undo/Redo: nạp macro mới đặt lại lịch sử sạch", not m.can_undo() and not m.can_redo())
    panel.close()


def test_floating_mini_bar():
    bar = FloatingMiniBar()
    check("MiniBar: không cướp tiêu điểm và luôn nổi trên cùng",
          bool(bar.testAttribute(Qt.WA_ShowWithoutActivating))
          and bool(bar.windowFlags() & Qt.WindowStaysOnTopHint))
    hits = []
    bar.pause_clicked.connect(lambda: hits.append("pause"))
    bar.stop_clicked.connect(lambda: hits.append("stop"))
    bar.open_clicked.connect(lambda: hits.append("open"))

    bar.update_status("recording", "Đang ghi • 12 bước", paused=False)
    bar.show_bar()
    bar.btn_pause.click()
    bar.update_status("paused", "Đã tạm dừng ghi", paused=True)
    bar.btn_stop.click()
    bar.btn_open.click()
    theme.set_theme("light")
    theme.set_theme("dark")
    bar.hide()
    check("MiniBar: cập nhật trạng thái, đổi theme và phát đủ 3 tín hiệu",
          hits == ["pause", "stop", "open"] and not bar.isVisible(), f"hits={hits}")
    bar.close()


def test_per_macro_hotkey():
    m1 = Macro(name="Farm nhanh", events=[{"t": "wait", "d": 10.0}], hotkey=[w.MOD_CONTROL | w.MOD_ALT, 0x31])
    d = m1.to_dict()
    m2 = Macro.from_dict(d)
    m3 = m1.copy("Farm nhanh (bản sao)")
    check("Phím tắt macro: lưu/đọc JSON giữ hotkey, nhân bản xóa hotkey về [0, 0]",
          m2.hotkey == [w.MOD_CONTROL | w.MOD_ALT, 0x31] and m3.hotkey == [0, 0],
          f"m2={m2.hotkey}, m3={m3.hotkey}")

    ed = HotkeyEdit(w.MOD_CONTROL, 0x31)
    ed.set_hotkey(0, 0)
    check("HotkeyEdit.set_hotkey: xóa sạch phím tắt thành công", ed.mods == 0 and ed.vk == 0)

    ml = MacroListPanel()
    ml.set_macros([m1, m3])
    req = []
    ml.hotkey_requested.connect(req.append)
    ml.select(m1.id)
    ml.btn_hotkey.click()
    check("MacroListPanel: nút gán phím tắt phát đúng macro_id", req == [m1.id], f"req={req}")
    ml.close()

    # Đăng ký thật với HotkeyManager cho phím tắt hệ thống + macro:<id>
    mgr = HotkeyManager()
    mgr.start()
    try:
        combo1 = (w.MOD_CONTROL | w.MOD_ALT | w.MOD_SHIFT, 0x7A)  # Ctrl+Alt+Shift+F11
        combo2 = (w.MOD_CONTROL | w.MOD_ALT | w.MOD_SHIFT, 0x7B)  # Ctrl+Alt+Shift+F12
        errs = mgr.apply({"record": combo1, f"macro:{m1.id}": combo2})
        check("HotkeyManager: đăng ký song song phím hệ thống và phím riêng macro:<id>",
              errs == {}, f"errs={errs}")
        mgr.apply({})
    finally:
        mgr.stop()


def test_one_click_update_and_mainwindow():
    from utils.updater import parse_version
    check("Phiên bản & repo mặc định: >= v1.2.0 & thuatnguyen13201/PandaMacro",
          parse_version(APP_VERSION) >= (1, 2, 0) and DEFAULT_UPDATE_REPO == "thuatnguyen13201/PandaMacro")

    import os
    old_appdata = os.environ.get("APPDATA")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["APPDATA"] = tmp
        try:
            s = Settings()
            store = MacroStore(Path(tmp) / "macros")
            check("Settings mặc định: update_source trỏ GitHub & floating_bar bật",
                  s["update_source"] == DEFAULT_UPDATE_REPO and s["floating_bar"] is True)

            # UpdateDialog không còn ô nhập URL thủ công
            rel = ReleaseInfo(version="9.9.9", download_url="https://example.com/PandaMacro.exe", notes="Ghi chú mới")
            dlg = UpdateDialog(s, cached_release=rel)
            check("UpdateDialog: 1 nút tải cập nhật ngay, không có ô nhập URL thủ công",
                  not hasattr(dlg, "edit_source") and dlg.btn_install.isEnabled() and "9.9.9" in dlg.status_lbl.text())
            dlg.close()

            # MainWindow tích hợp mini_bar và _all_hotkey_mapping
            m = Macro(name="Test HK", events=[{"t": "wait", "d": 10.0}], hotkey=[w.MOD_CONTROL | w.MOD_ALT, 0x32])
            store.save(m)
            win = MainWindow(s, store)
            mapping = win._all_hotkey_mapping()
            check("MainWindow: ánh xạ hotkey bao gồm macro:<id> và có mini_bar",
                  f"macro:{m.id}" in mapping and mapping[f"macro:{m.id}"] == (w.MOD_CONTROL | w.MOD_ALT, 0x32)
                  and hasattr(win, "mini_bar"))
            win.shutdown()
            win.close()
        finally:
            if old_appdata is None:
                os.environ.pop("APPDATA", None)
            else:
                os.environ["APPDATA"] = old_appdata


def main():
    app = QApplication(sys.argv)
    test_undo_redo()
    test_floating_mini_bar()
    test_per_macro_hotkey()
    test_one_click_update_and_mainwindow()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
