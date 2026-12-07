"""Hộp thoại Cài đặt: chung, ghi thao tác, phím tắt, quyền riêng tư."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from settings import autostart
from settings.settings import Settings
from shortcuts.hotkeys import ACTION_LABELS, ACTIONS
from ui.widgets import HotkeyEdit
from utils.keynames import hotkey_text
from utils.paths import APP_DISPLAY_NAME, APP_VERSION, data_dir


def _note(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("Faint")
    lbl.setWordWrap(True)
    return lbl


class SettingsDialog(QDialog):
    """apply_hotkeys(mapping) -> {action: mã lỗi}; được gọi trước khi đóng để kiểm tra trùng."""

    def __init__(self, settings: Settings, apply_hotkeys: Callable[[dict], dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Cài đặt – {APP_DISPLAY_NAME}")
        self.setMinimumWidth(560)
        self.s = settings
        self._apply_hotkeys = apply_hotkeys
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)
        tabs = QTabWidget()
        root.addWidget(tabs)

        # --- Chung ------------------------------------------------------------------
        g = QWidget()
        gl = QVBoxLayout(g)
        gl.setContentsMargins(18, 16, 18, 16)
        gl.setSpacing(10)
        self.chk_autostart = QCheckBox("Khởi động cùng Windows (chạy ẩn dưới khay hệ thống)")
        self.chk_autostart.setChecked(autostart.is_enabled())
        self.chk_tray = QCheckBox("Thu nhỏ xuống khay hệ thống thay vì thanh tác vụ")
        self.chk_tray.setChecked(bool(settings["minimize_to_tray"]))
        self.chk_notify = QCheckBox("Hiện thông báo khi bắt đầu ghi và phát lại")
        self.chk_notify.setChecked(bool(settings["notifications"]))
        self.chk_confirm = QCheckBox("Hỏi xác nhận trước khi phát lại macro")
        self.chk_confirm.setChecked(bool(settings["confirm_before_play"]))
        self.chk_min_action = QCheckBox("Tự thu nhỏ cửa sổ khi bắt đầu ghi hoặc phát")
        self.chk_min_action.setChecked(bool(settings["minimize_on_action"]))
        self.chk_dark = QCheckBox("Dùng giao diện tối")
        self.chk_dark.setChecked(settings["theme"] == "dark")
        self.chk_floating = QCheckBox("Hiện thanh điều khiển mini nổi khi đang ghi hoặc phát")
        self.chk_floating.setChecked(bool(settings["floating_bar"]))
        self.chk_auto_update = QCheckBox("Tự động kiểm tra bản cập nhật mới khi mở Panda Macro")
        self.chk_auto_update.setChecked(bool(settings["auto_check_update"]))
        for c in (self.chk_autostart, self.chk_tray, self.chk_notify, self.chk_confirm,
                  self.chk_min_action, self.chk_dark, self.chk_floating, self.chk_auto_update):
            gl.addWidget(c)
        gl.addStretch(1)
        tabs.addTab(g, "Chung")

        # --- Ghi thao tác -------------------------------------------------------------
        r = QWidget()
        rl = QVBoxLayout(r)
        rl.setContentsMargins(18, 16, 18, 16)
        rl.setSpacing(10)
        self.chk_moves = QCheckBox("Ghi di chuyển chuột")
        self.chk_moves.setChecked(bool(settings["record_mouse_move"]))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(0, 200)
        self.spin_interval.setSuffix(" ms")
        self.spin_interval.setValue(int(settings["move_interval_ms"]))
        form.addRow("Khoảng cách tối thiểu giữa 2 lần ghi di chuyển:", self.spin_interval)
        self.chk_password = QCheckBox("Không ghi phím gõ trong ô mật khẩu")
        self.chk_password.setChecked(bool(settings["skip_password_fields"]))
        self.chk_own = QCheckBox("Không ghi thao tác trên cửa sổ Panda Macro")
        self.chk_own.setChecked(bool(settings["ignore_own_window"]))
        self.chk_ignore_injected = QCheckBox("Bỏ qua thao tác giả lập từ phần mềm khác")
        self.chk_ignore_injected.setChecked(bool(settings["ignore_injected_input"]))
        self.chk_esc = QCheckBox("Nhấn Esc trên bàn phím để dừng khẩn cấp khi đang phát")
        self.chk_esc.setChecked(bool(settings["esc_emergency"]))
        rl.addWidget(self.chk_moves)
        rl.addLayout(form)
        rl.addWidget(_note("Giá trị nhỏ ghi đường chuột mượt hơn nhưng file lớn hơn. Mặc định 8 ms."))
        rl.addWidget(self.chk_password)
        rl.addWidget(_note("Nhận biết ô mật khẩu chuẩn của Windows. Ô mật khẩu trong trình duyệt và ứng dụng "
                           "tự vẽ (Chrome, Electron…) chưa nhận biết được: hãy tạm dừng ghi (F7) trước khi gõ mật khẩu."))
        rl.addWidget(self.chk_own)
        rl.addWidget(self.chk_ignore_injected)
        rl.addWidget(_note("Nên để tắt để ghi được thao tác khi điều khiển qua AnyDesk, UltraViewer, TeamViewer "
                           "hoặc Remote Desktop. Chỉ bật nếu bị ghi trùng thao tác từ phần mềm khác."))
        rl.addWidget(self.chk_esc)
        rl.addStretch(1)
        tabs.addTab(r, "Ghi và phát")

        # --- Phím tắt -----------------------------------------------------------------
        h = QWidget()
        hl = QVBoxLayout(h)
        hl.setContentsMargins(18, 16, 18, 16)
        hform = QFormLayout()
        hform.setVerticalSpacing(10)
        self.hotkey_edits: dict[str, HotkeyEdit] = {}
        for action in ACTIONS:
            mods, vk = settings.hotkey(action)
            ed = HotkeyEdit(mods, vk)
            ed.changed.connect(self._validate_local)
            self.hotkey_edits[action] = ed
            hform.addRow(ACTION_LABELS[action] + ":", ed)
        hl.addLayout(hform)
        hl.addWidget(_note("Nhấp vào ô rồi nhấn tổ hợp phím mới. Backspace để bỏ phím tắt. "
                           "Phím tắt hoạt động cả khi Panda Macro đang thu nhỏ."))
        btn_reset = QPushButton("Khôi phục F6 – F10")
        btn_reset.clicked.connect(self._reset_hotkeys)
        hl.addWidget(btn_reset, 0, Qt.AlignLeft)
        hl.addStretch(1)
        tabs.addTab(h, "Phím tắt")

        # --- Quyền riêng tư -------------------------------------------------------------
        p = QWidget()
        pl = QVBoxLayout(p)
        pl.setContentsMargins(18, 16, 18, 16)
        pl.addWidget(QLabel(f"<b>{APP_DISPLAY_NAME}</b> phiên bản {APP_VERSION}"))
        pl.addWidget(_note("Mọi macro và cài đặt chỉ lưu trên máy tính này, không gửi lên máy chủ nào."))
        path = QLabel(f"Thư mục dữ liệu: {data_dir()}")
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path.setWordWrap(True)
        pl.addWidget(path)
        pl.addWidget(_note("Macro lưu lại phím bạn đã gõ. Không ghi mật khẩu vào macro; nếu lỡ ghi, "
                           "hãy xóa các dòng đó trong bảng thao tác."))
        pl.addStretch(1)
        tabs.addTab(p, "Quyền riêng tư")

        self.error = QLabel("")
        self.error.setObjectName("ErrorText")
        self.error.setWordWrap(True)
        root.addWidget(self.error)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Hủy")
        save = QPushButton("Lưu cài đặt")
        save.setProperty("kind", "primary")
        save.setDefault(True)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        btns.addWidget(cancel)
        btns.addWidget(save)
        root.addLayout(btns)

    def _reset_hotkeys(self):
        for i, action in enumerate(ACTIONS):
            ed = self.hotkey_edits[action]
            ed.mods, ed.vk = 0, 0x75 + i
            ed._refresh()
        self._validate_local()

    def _mapping(self) -> dict:
        return {a: (e.mods, e.vk) for a, e in self.hotkey_edits.items()}

    def _validate_local(self) -> bool:
        seen: dict[tuple[int, int], str] = {}
        for action, combo in self._mapping().items():
            if not combo[1]:
                continue
            if combo in seen:
                self.error.setText(f"Phím tắt {hotkey_text(*combo)} bị trùng giữa “{ACTION_LABELS[seen[combo]]}” "
                                   f"và “{ACTION_LABELS[action]}”. Hãy chọn phím khác.")
                return False
            seen[combo] = action
        self.error.setText("")
        return True

    def _save(self):
        if not self._validate_local():
            return
        mapping = self._mapping()
        errors = self._apply_hotkeys(mapping)
        if errors:
            names = ", ".join(f"{hotkey_text(*mapping[a])} ({ACTION_LABELS[a]})" for a in errors)
            self.error.setText(f"Không đăng ký được phím tắt: {names}. Phím này đang được ứng dụng khác "
                               "sử dụng, hãy chọn tổ hợp khác.")
            return
        try:
            if self.chk_autostart.isChecked() != autostart.is_enabled():
                autostart.set_enabled(self.chk_autostart.isChecked())
        except OSError:
            self.error.setText("Windows không cho phép thay đổi mục khởi động. Hãy kiểm tra phần mềm diệt virus "
                               "hoặc quyền tài khoản rồi thử lại.")
            return
        s = self.s
        s["hotkeys"] = {a: [m, v] for a, (m, v) in mapping.items()}
        s["minimize_to_tray"] = self.chk_tray.isChecked()
        s["notifications"] = self.chk_notify.isChecked()
        s["confirm_before_play"] = self.chk_confirm.isChecked()
        s["minimize_on_action"] = self.chk_min_action.isChecked()
        s["theme"] = "dark" if self.chk_dark.isChecked() else "light"
        s["floating_bar"] = self.chk_floating.isChecked()
        s["auto_check_update"] = self.chk_auto_update.isChecked()
        s["record_mouse_move"] = self.chk_moves.isChecked()
        s["move_interval_ms"] = self.spin_interval.value()
        s["skip_password_fields"] = self.chk_password.isChecked()
        s["ignore_own_window"] = self.chk_own.isChecked()
        s["ignore_injected_input"] = self.chk_ignore_injected.isChecked()
        s["esc_emergency"] = self.chk_esc.isChecked()
        s.save()
        self.accept()
