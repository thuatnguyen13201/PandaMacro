"""Kiểm thử giao diện tự động (chạy trên dữ liệu tạm, không đụng dữ liệu thật).

Chạy: python tests/test_ui.py [thư_mục_ảnh]
Dựng cửa sổ chính, bấm thử các nút, chụp ảnh giao diện sáng/tối.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="vietmacro_ui_")
os.environ["APPDATA"] = TMP  # dữ liệu tạm

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

RESULTS = []


def check(name, ok, info=""):
    RESULTS.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def pump(sec=0.05):
    end = time.perf_counter() + sec
    while time.perf_counter() < end:
        QApplication.processEvents()
        time.sleep(0.005)


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(TMP)
    out_dir.mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    from macro.model import Macro
    from macro.storage import MacroStore
    from settings.settings import Settings
    from ui import theme
    from ui.main_window import MainWindow

    app.setFont(theme.app_font(10))
    t0 = time.perf_counter()
    settings = Settings()
    settings["confirm_before_play"] = False
    settings["start_delay"] = 0
    settings["ignore_own_window"] = False
    store = MacroStore()
    win = MainWindow(settings, store)
    win.show()
    pump(0.5)
    check("Khởi động cửa sổ chính", win.isVisible(), f"{(time.perf_counter() - t0) * 1000:.0f} ms")
    check("Trạng thái trống: nút Phát bị khóa khi chưa có macro", not win.btn_play.isEnabled())
    win.grab().save(str(out_dir / "ui_empty.png"))

    # Tạo macro mới qua nút "+"
    win.macro_list.btn_new.click()
    pump(0.2)
    check("Tạo macro mới", win.current is not None and win.current.name.startswith("Macro mới"))
    m = win.current
    ep = win.event_panel
    ep.name_edit.setText("Đăng nhập hệ thống")
    ep.name_edit.editingFinished.emit()
    pump(0.1)
    check("Đặt tên macro (lưu ngay)", store.macros[m.id].name == "Đăng nhập hệ thống")

    # Ghi thật (cài hook), bỏ qua hộp thoại chọn macro để kiểm thử tự động không bị chặn
    win.start_recording(ask_target=False)
    pump(0.3)
    check("Nhấn Ghi: chuyển trạng thái đang ghi (đỏ)", win.state == "recording"
          and win.status_bar.property("state") == "recording")
    win.grab().save(str(out_dir / "ui_recording.png"))
    win.btn_pause.click()
    pump(0.05)
    check("Tạm dừng ghi", win.state == "rec_paused" and win.btn_pause.text() == "Tiếp tục")
    win.btn_pause.click()
    pump(0.05)
    check("Tiếp tục ghi", win.state == "recording")
    # Mô phỏng dữ liệu từ hook (môi trường kiểm thử không có thao tác người dùng thật)
    from utils import winapi as w
    rec = win.recorder
    rec.track_apps = False
    rec._on_mouse(w.WM_MOUSEMOVE, 400, 300, 0, 0)
    time.sleep(0.02)
    rec._on_mouse(w.WM_LBUTTONDOWN, 420, 310, 0, 0)
    time.sleep(0.05)
    rec._on_mouse(w.WM_LBUTTONUP, 420, 310, 0, 0)
    for vk in (0xA2, 0x41):
        rec._on_key(w.WM_KEYDOWN, vk, 0, 0)
    for vk in (0x41, 0xA2):
        time.sleep(0.01)
        rec._on_key(w.WM_KEYUP, vk, 0, 0)
    rec._on_mouse(w.WM_MOUSEWHEEL, 420, 310, (0xFF88 << 16), 0)
    pump(0.35)
    check("Bảng cập nhật trực tiếp khi đang ghi", ep.model.rowCount() == 8, str(ep.model.rowCount()))
    win.btn_stop.click()
    pump(0.2)
    check("Dừng ghi: lưu vào macro đang chọn (macro trống)", win.state == "idle" and win.current is m
          and m.count == 8 and (Path(TMP) / "VietMacro" / "macros" / f"{m.id}.json").exists(), str(m.count))
    detail = ep.model.index(4, 4).data()
    check("Hiển thị tổ hợp phím Ctrl + A", detail == "Ctrl + A", str(detail))

    # Chỉnh sửa
    ep.select_source_rows([2])
    ep.btn_add_wait.click()
    pump(0.1)
    app.focusWidget().clearFocus() if app.focusWidget() else None
    pump(0.05)
    check("Thêm thời gian chờ", m.events[3]["t"] == "wait" and m.events[3]["d"] == 1000)
    ep.select_source_rows([3])
    ep.btn_up.click()
    pump(0.05)
    check("Di chuyển thao tác lên", m.events[2]["t"] == "wait")
    ep.btn_down.click()
    pump(0.05)
    check("Di chuyển thao tác xuống", m.events[3]["t"] == "wait")
    ep.model.setData(ep.model.index(3, 2), "250")
    check("Sửa thời gian chờ trực tiếp trong bảng", m.events[3]["d"] == 250)
    ep.select_source_rows([3])
    ep.btn_delete.click()
    pump(0.05)
    check("Xóa một thao tác", m.count == 8 and all(e["t"] != "wait" for e in m.events))
    ep.chk_hide_moves.setChecked(True)
    pump(0.05)
    check("Ẩn di chuyển chuột", ep.proxy.rowCount() == 7, str(ep.proxy.rowCount()))
    ep.chk_hide_moves.setChecked(False)
    pump(0.8)  # chờ lưu tự động
    reloaded = MacroStore().load_all()
    check("Lưu tự động khi có thay đổi", any(x.id == m.id and x.count == 8 for x in reloaded))

    # Nhân bản
    win.macro_list.btn_dup.click()
    pump(0.2)
    check("Nhân bản macro", len(store.macros) == 2 and win.current.name.endswith("bản sao"))
    win.macro_list.select(m.id)
    pump(0.1)
    check("Mở macro đã lưu từ danh sách", win.current is m and ep.model.rowCount() == 8)

    # Phát lại: gắn một tín hiệu xác nhận player đã khởi chạy và kết thúc sạch sẽ
    win.btn_play.click()
    started = win.state in ("playing", "countdown") or win.player is not None
    for _ in range(100):
        pump(0.03)
        if win.state == "idle":
            break
    win.grab().save(str(out_dir / "ui_after_play.png"))
    check("Phát lại: chạy và kết thúc, không treo giao diện", started and win.state == "idle")
    check("Phát lại: không kẹt phím Ctrl sau khi phát", not w.key_is_down(0xA2))

    # Theme tối
    win.toggle_theme()
    pump(0.2)
    win.grab().save(str(out_dir / "ui_dark.png"))
    check("Chuyển giao diện tối", theme.name() == "dark" and settings["theme"] == "dark")
    win.toggle_theme()
    pump(0.1)
    win.grab().save(str(out_dir / "ui_light.png"))

    # Xóa toàn bộ thao tác (bỏ qua hộp xác nhận)
    win._confirm = lambda *a, **k: True
    ep.btn_clear.click()
    pump(0.1)
    check("Xóa toàn bộ thao tác", m.count == 0 and not win.btn_play.isEnabled())
    win.toast_msg("Thông báo thử nghiệm", "success")
    pump(0.3)
    check("Hiện thông báo nổi", win.toast.isVisible())

    win.macro_list.btn_delete.click()
    pump(0.2)
    check("Xóa macro", m.id not in store.macros and len(store.macros) == 1)

    # Phím tắt đã đăng ký
    errors = win._apply_hotkeys_from_settings()
    check("Phím tắt F6–F10 đăng ký được", not errors, str(errors))

    win.shutdown()
    win.hide()
    print(f"\nẢnh chụp: {out_dir}")
    print(f"Kết quả: {sum(RESULTS)}/{len(RESULTS)} đạt")
    sys.exit(0 if all(RESULTS) else 1)


if __name__ == "__main__":
    main()
