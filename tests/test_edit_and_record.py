"""Kiểm thử 3 tính năng mới:
1. Hộp thoại chọn macro khi bấm Ghi & quay tiếp (nối cuối / chèn giữa).
2. Sao chép / Dán / Nhân bản thao tác (kể cả dán sang macro khác).
3. Kéo thả bằng chuột (1 dòng, nhiều dòng bôi đen, khi ẩn di chuyển chuột) và nút Lên/Xuống nhiều dòng.

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_edit_and_record.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="vietmacro_edit_")
os.environ["APPDATA"] = TMP

from PySide6.QtCore import QModelIndex, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from macro.model import Macro  # noqa: E402
from macro.storage import MacroStore  # noqa: E402
from settings.settings import Settings  # noqa: E402
from ui.event_table import EventPanel  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.record_dialog import RecordTargetDialog  # noqa: E402
from utils import winapi as w  # noqa: E402

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(sec: float = 0.05) -> None:
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def make_events(n: int) -> list[dict]:
    return [{"t": "kd", "d": float(i * 10), "vk": 0x41 + i, "sc": 0, "ext": 0} for i in range(n)]


def test_record_dialog_and_append():
    m1 = Macro(name="Macro Một", events=make_events(3))
    m2 = Macro(name="Macro Hai", events=make_events(2))

    # 1. Dialog chọn tạo mới
    dlg = RecordTargetDialog([m1, m2], current=m1, selected_row=1)
    dlg.rb_new.setChecked(True)
    dlg.edit_name.setText("Kịch bản mới")
    check("Hộp thoại ghi: chọn tạo macro mới", dlg.selection() == ("new", "Kịch bản mới", None), str(dlg.selection()))

    # 2. Dialog chọn quay tiếp vào cuối macro khác
    dlg.rb_append.setChecked(True)
    dlg.combo_macro.setCurrentIndex(1)  # m2
    check("Hộp thoại ghi: chọn quay tiếp vào cuối macro có sẵn",
          dlg.selection() == ("append", m2.id, None), str(dlg.selection()))

    # 3. Dialog chọn chèn ngay sau dòng đang chọn của macro hiện tại
    dlg.combo_macro.setCurrentIndex(0)  # m1
    dlg.combo_pos.setCurrentIndex(1)    # chèn sau dòng 2 (index 1 -> insert_at 2)
    check("Hộp thoại ghi: chọn chèn ngay sau dòng đang chọn",
          dlg.selection() == ("append", m1.id, 2), str(dlg.selection()))
    dlg.close()

    # 4. Tích hợp MainWindow: quay tiếp nối cuối + chèn giữa
    settings = Settings()
    settings["ignore_own_window"] = False
    store = MacroStore()
    store.save(m1)
    store.save(m2)
    win = MainWindow(settings, store)
    win._load_macros(select_id=m1.id)
    pump(0.1)
    m1 = store.macros[m1.id]
    m2 = store.macros[m2.id]

    # Quay tiếp nối vào cuối m1 (đang có A, B, C -> quay thêm X, Y)
    win._begin_recording(target_macro=m1, insert_at=None)
    win.recorder.track_apps = False
    win.recorder._on_key(w.WM_KEYDOWN, 0x58, 0, 0)  # X
    win.recorder._on_key(w.WM_KEYUP, 0x58, 0, 0)
    pump(0.25)
    check("Quay tiếp: bảng hiển thị trực tiếp thao tác cũ + mới",
          win.event_panel.model.rowCount() == 5, str(win.event_panel.model.rowCount()))
    win.finish_recording(save=True)
    pump(0.1)
    vks_end = [e["vk"] for e in m1.events]
    check("Quay tiếp: nối vào cuối macro và tự lưu",
          vks_end == [0x41, 0x42, 0x43, 0x58, 0x58] and MacroStore().load_all(), str(vks_end))

    # Quay tiếp chèn sau thao tác số 1 (insert_at=1 -> chèn Z giữa A và B)
    win._begin_recording(target_macro=m1, insert_at=1)
    win.recorder.track_apps = False
    win.recorder._on_key(w.WM_KEYDOWN, 0x5A, 0, 0)  # Z
    win.recorder._on_key(w.WM_KEYUP, 0x5A, 0, 0)
    win.finish_recording(save=True)
    pump(0.1)
    vks_mid = [e["vk"] for e in m1.events]
    check("Quay tiếp: chèn đúng vị trí giữa macro",
          vks_mid == [0x41, 0x5A, 0x5A, 0x42, 0x43, 0x58, 0x58], str(vks_mid))

    # 5. Sao chép từ m1 -> dán vào chính m1 và dán xuyên sang m2
    ep = win.event_panel
    ep.select_source_rows([0, 1])  # A, Z
    copied = ep.copy_selected()
    check("Sao chép: sao chép 2 thao tác đang chọn", copied == 2 and ep.btn_paste.isEnabled())
    pasted = ep.paste_events()
    vks_p1 = [e["vk"] for e in m1.events]
    check("Dán: dán ngay sau vùng đang chọn và chọn các dòng vừa dán",
          pasted == 2 and vks_p1[:4] == [0x41, 0x5A, 0x41, 0x5A] and ep.selected_rows() == [2, 3],
          f"vks={vks_p1[:5]}, sel={ep.selected_rows()}")

    # Dán sang m2
    win.macro_list.select(m2.id)
    pump(0.1)
    ep.select_source_rows([1])  # dòng cuối của m2 (A, B)
    pasted2 = ep.paste_events()
    vks_m2 = [e["vk"] for e in m2.events]
    check("Sao chép/Dán xuyên macro: dán thao tác từ Macro Một sang Macro Hai",
          pasted2 == 2 and vks_m2 == [0x41, 0x42, 0x41, 0x5A], str(vks_m2))

    # Nhân bản nhanh (Ctrl+D)
    ep.select_source_rows([0, 1])
    duped = ep.duplicate_selected()
    check("Nhân bản thao tác (Ctrl+D)",
          duped == 2 and [e["vk"] for e in m2.events] == [0x41, 0x42, 0x41, 0x42, 0x41, 0x5A])

    win.shutdown()
    win.close()


def test_drag_drop_and_multi_move():
    panel = EventPanel()
    panel.name_edit.setEnabled(True)
    panel.set_editing_enabled(True)
    # 5 thao tác: A, B, C, D, E
    events = make_events(5)
    panel.model.set_events(events)

    # Kéo thả 1 dòng: kéo E (dòng 4) thả lên vị trí 1 (trước B) -> A, E, B, C, D
    mime1 = panel.proxy.mimeData([panel.proxy.index(4, 0)])
    ok1 = panel.proxy.dropMimeData(mime1, Qt.MoveAction, 1, 0, QModelIndex())
    pump(0.05)
    check("Kéo thả: kéo 1 dòng từ dưới lên trên",
          ok1 and [e["vk"] for e in events] == [0x41, 0x45, 0x42, 0x43, 0x44] and panel.selected_rows() == [1],
          f"vks={[chr(e['vk']) for e in events]}, sel={panel.selected_rows()}")

    # Kéo thả nhiều dòng đang bôi đen: kéo [1, 2] (E, B) thả xuống cuối (row=5) -> A, C, D, E, B
    mime2 = panel.proxy.mimeData([panel.proxy.index(1, 0), panel.proxy.index(2, 0)])
    ok2 = panel.proxy.dropMimeData(mime2, Qt.MoveAction, 5, 0, QModelIndex())
    pump(0.05)
    check("Kéo thả: kéo khối nhiều dòng đang bôi đen xuống cuối",
          ok2 and [e["vk"] for e in events] == [0x41, 0x43, 0x44, 0x45, 0x42] and panel.selected_rows() == [3, 4],
          f"vks={[chr(e['vk']) for e in events]}, sel={panel.selected_rows()}")

    # Nút Lên di chuyển cả khối nhiều dòng đang bôi đen ([3, 4] -> [2, 3])
    panel._move(-1)
    check("Nút Lên: đưa cả khối nhiều dòng lên trên",
          [e["vk"] for e in events] == [0x41, 0x43, 0x45, 0x42, 0x44] and panel.selected_rows() == [2, 3],
          f"vks={[chr(e['vk']) for e in events]}, sel={panel.selected_rows()}")

    # Kéo thả khi bật "Ẩn di chuyển chuột"
    mixed = [
        {"t": "kd", "d": 0, "vk": 0x41, "sc": 0, "ext": 0},   # 0: A (hiện)
        {"t": "move", "d": 5, "x": 1, "y": 1},                # 1: move (ẩn)
        {"t": "kd", "d": 5, "vk": 0x42, "sc": 0, "ext": 0},   # 2: B (hiện)
        {"t": "kd", "d": 5, "vk": 0x43, "sc": 0, "ext": 0},   # 3: C (hiện)
    ]
    panel.model.set_events(mixed)
    panel.chk_hide_moves.setChecked(True)
    pump(0.05)
    # Trên proxy: dòng 0 = A, dòng 1 = B, dòng 2 = C. Kéo C (proxy 2) lên đầu (proxy 0).
    mime3 = panel.proxy.mimeData([panel.proxy.index(2, 0)])
    ok3 = panel.proxy.dropMimeData(mime3, Qt.MoveAction, 0, 0, QModelIndex())
    pump(0.05)
    check("Kéo thả khi đang bật 'Ẩn di chuyển chuột'",
          ok3 and mixed[0]["vk"] == 0x43 and mixed[1]["vk"] == 0x41,
          str([(e["t"], e.get("vk")) for e in mixed]))
    panel.close()


def main():
    app = QApplication(sys.argv)
    test_record_dialog_and_append()
    test_drag_drop_and_multi_move()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
