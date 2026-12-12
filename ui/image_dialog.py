"""Hộp thoại thêm / chỉnh sửa thao tác Tìm kiếm theo hình ảnh."""
from __future__ import annotations

import base64
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from macro.model import GOTO_MODES, IMAGE_ACTIONS, IMAGE_FAIL_MODES, IMAGE_FOUND_MODES
from ui import theme
from ui.snip_overlay import ScreenSnipper, grab_screen_for_snip
from ui.widgets import TextIconButton
from utils.image_search import (MatchResult, ScreenCaptureError, base64_to_array, file_to_base64, find_on_screen)


class _MatchFlash(QWidget):
    """Khung xanh lá nhấp nháy ngắn (1 giây) chỉ rõ vị trí ảnh vừa tìm thấy trên màn hình."""

    def __init__(self, match: MatchResult):
        super().__init__(
            None,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self._label = f"{int(round(match.score * 100))}%"
        scr = QGuiApplication.primaryScreen()
        dpr = scr.devicePixelRatio() if scr else 1.0
        pad = 6
        lx = int(round(match.x / dpr)) - pad
        ly = int(round(match.y / dpr)) - pad
        lw = max(16, int(round(match.width / dpr))) + pad * 2
        lh = max(16, int(round(match.height / dpr))) + pad * 2
        self._box = QRectF(pad, pad, lw - pad * 2, lh - pad * 2)
        self.setGeometry(QRect(lx, ly, lw, lh))
        QTimer.singleShot(1100, self.close)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#22C55E"), 3))
        p.setBrush(QColor(34, 197, 94, 42))
        p.drawRoundedRect(self._box, 4, 4)
        p.setFont(theme.app_font(8.5, QFont.Bold))
        p.setPen(QColor("#FFFFFF"))
        tag = QRectF(self._box.left(), max(0.0, self._box.top() - 2), 42, 18)
        p.setBrush(QColor("#16A34A"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(tag, 4, 4)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(tag, Qt.AlignCenter, self._label)


_UNIFIED_FOUND_MODES = {
    "act:click_left": "Nhấp chuột trái vào hình",
    "act:double_click": "Nhấp đúp chuột trái vào hình",
    "act:click_right": "Nhấp chuột phải vào hình",
    "act:move": "Di chuyển chuột tới hình",
    "act:wait_only": "Chỉ chờ / chạy bước tiếp theo (không bấm)",
    "jump": "Nhảy tới bước số…",
    "run_macro": "Chạy macro khác…",
    "end_loop": "Kết thúc vòng lặp hiện tại",
    "stop": "Dừng phát macro",
}


class _BranchRow(QWidget):
    """Dòng chọn hành động / nhánh rẽ: chế độ + bước số (kèm gợi ý tên bước) hoặc chọn macro khác."""

    def __init__(self, modes: dict[str, str], default_mode: str,
                 step: int = 1, macro_id: str = "",
                 step_choices: list[tuple[int, str]] | None = None,
                 macro_choices: list[tuple[str, str]] | None = None,
                 allow_click_before: bool = False,
                 click_before: bool = False,
                 click_action: str = "click_left",
                 parent=None):
        super().__init__(parent)
        self._step_map: dict[int, str] = dict(step_choices or [])
        self._macro_choices: list[tuple[str, str]] = list(macro_choices or [])
        self._allow_click_before = allow_click_before
        self._click_action = click_action if click_action in IMAGE_ACTIONS and click_action != "wait_only" else "click_left"

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        self.combo = QComboBox()
        for key, text in modes.items():
            self.combo.addItem(text, key)
        idx = max(0, self.combo.findData(default_mode))
        self.combo.setCurrentIndex(idx)
        top.addWidget(self.combo, 1)

        self.spin_step = QSpinBox()
        self.spin_step.setRange(1, 99999)
        self.spin_step.setPrefix("Bước ")
        self.spin_step.setValue(max(1, int(step)))
        self.spin_step.setFixedWidth(110)
        top.addWidget(self.spin_step)

        self.combo_macro = QComboBox()
        self.combo_macro.setMinimumWidth(180)
        if self._macro_choices:
            for mid, mname in self._macro_choices:
                self.combo_macro.addItem(mname, mid)
            if macro_id:
                mi = self.combo_macro.findData(macro_id)
                if mi >= 0:
                    self.combo_macro.setCurrentIndex(mi)
        else:
            self.combo_macro.addItem("(Chưa có macro khác)", "")
        top.addWidget(self.combo_macro, 1)
        outer.addLayout(top)

        self.step_hint = QLabel("")
        self.step_hint.setObjectName("Faint")
        outer.addWidget(self.step_hint)

        self.chk_click_before = QCheckBox("Nhấp chuột vào hình trước khi thực hiện nhánh này")
        self.chk_click_before.setChecked(bool(click_before))
        self.chk_click_before.setVisible(False)
        outer.addWidget(self.chk_click_before)

        self.combo.currentIndexChanged.connect(self._sync)
        self.spin_step.valueChanged.connect(self._update_step_hint)
        self._sync()

    def _sync(self) -> None:
        m = self.mode()
        self.spin_step.setVisible(m == "jump")
        self.step_hint.setVisible(m == "jump")
        self.combo_macro.setVisible(m == "run_macro")
        self.chk_click_before.setVisible(self._allow_click_before and m in ("jump", "run_macro", "end_loop", "stop"))
        if m == "jump":
            self._update_step_hint()

    def _update_step_hint(self) -> None:
        s = self.spin_step.value()
        desc = self._step_map.get(s)
        if desc:
            self.step_hint.setText(f"→ Bước {s}: {desc}")
        else:
            self.step_hint.setText(f"→ Bước {s} (chưa có trong macro — bạn có thể thêm bước này sau)")

    def mode(self) -> str:
        return str(self.combo.currentData())

    def click_before(self) -> bool:
        return self.chk_click_before.isChecked()

    def click_action(self) -> str:
        return self._click_action

    def step(self) -> int:
        return self.spin_step.value()

    def macro_id(self) -> str:
        return str(self.combo_macro.currentData() or "")

    def macro_name(self) -> str:
        if not self.macro_id():
            return ""
        txt = self.combo_macro.currentText()
        # Bỏ phần hậu tố "(N bước)" nếu có để lưu tên sạch
        i = txt.rfind(" (")
        return txt[:i] if i > 0 and txt.endswith(" bước)") else txt

    def setEnabled(self, enabled: bool) -> None:
        super().setEnabled(enabled)
        self.combo.setEnabled(enabled)
        self.spin_step.setEnabled(enabled)
        self.combo_macro.setEnabled(enabled)
        self.chk_click_before.setEnabled(enabled)


class ImageActionDialog(QDialog):
    """Cho phép chụp vùng ảnh mẫu, chọn vùng tìm kiếm và cấu hình rẽ nhánh Nếu thấy / Không thấy."""

    def __init__(self, event: dict | None = None, main_window=None, wait_preset: bool = False,
                 step_choices: list[tuple[int, str]] | None = None,
                 macro_choices: list[tuple[str, str]] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chờ hình ảnh xuất hiện" if wait_preset else "Tìm kiếm & rẽ nhánh theo hình ảnh")
        self.setMinimumWidth(580)
        self._main_window = main_window

        ev = event or {}
        if event is None and wait_preset:
            ev = {"action": "wait_only", "wait_forever": True}
        self._img_b64: str = str(ev.get("img") or "")
        self._img_w: int = int(ev.get("w") or 0)
        self._img_h: int = int(ev.get("h") or 0)
        raw_reg = ev.get("region")
        self._region: list[int] | None = (
            [int(v) for v in raw_reg] if isinstance(raw_reg, list) and len(raw_reg) == 4 else None
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        # Khung xem trước ảnh mẫu
        preview_box = QFrame()
        preview_box.setObjectName("Panel")
        pl = QVBoxLayout(preview_box)
        pl.setContentsMargins(12, 12, 12, 12)
        pl.setSpacing(8)

        self.preview = QLabel("Chưa có hình ảnh mẫu.\nHãy bấm “Chụp từ màn hình” để kéo chọn vùng ảnh, hoặc chọn file ảnh.")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(130)
        self.preview.setMaximumHeight(200)
        self.preview.setObjectName("Muted")
        pl.addWidget(self.preview)

        self.size_label = QLabel("")
        self.size_label.setAlignment(Qt.AlignCenter)
        self.size_label.setObjectName("Faint")
        pl.addWidget(self.size_label)

        img_btns = QHBoxLayout()
        img_btns.setSpacing(8)
        self.btn_snip = TextIconButton("crop", "Chụp từ màn hình", kind="primary")
        self.btn_file = TextIconButton("image", "Chọn file ảnh…")
        self.btn_test = TextIconButton("search", "Thử tìm ngay")
        self.btn_snip.clicked.connect(lambda: self._start_snip("image"))
        self.btn_file.clicked.connect(self._choose_file)
        self.btn_test.clicked.connect(self._test_find)
        img_btns.addWidget(self.btn_snip)
        img_btns.addWidget(self.btn_file)
        img_btns.addStretch(1)
        img_btns.addWidget(self.btn_test)
        pl.addLayout(img_btns)
        root.addWidget(preview_box)

        # Cấu hình thao tác
        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft)

        self.edit_label = QLineEdit(str(ev.get("label") or ""))
        self.edit_label.setMaxLength(80)
        self.edit_label.setPlaceholderText("Ví dụ: Nút Đăng nhập (tùy chọn)")
        form.addRow("Tên gợi nhớ:", self.edit_label)

        # Vùng tìm kiếm trên màn hình
        reg_row = QWidget()
        rl = QHBoxLayout(reg_row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        self.region_label = QLabel("")
        self.region_label.setObjectName("Muted")
        self.btn_region = TextIconButton("crop", "Chọn vùng tìm…")
        self.btn_region_clear = QPushButton("Toàn màn hình")
        self.btn_region.clicked.connect(lambda: self._start_snip("region"))
        self.btn_region_clear.clicked.connect(self._clear_region)
        rl.addWidget(self.region_label, 1)
        rl.addWidget(self.btn_region)
        rl.addWidget(self.btn_region_clear)
        form.addRow("Vùng tìm kiếm:", reg_row)

        raw_on_found = str(ev.get("on_found", "next"))
        raw_action = str(ev.get("action", "click_left"))
        if raw_on_found == "next":
            default_found = f"act:{raw_action}" if f"act:{raw_action}" in _UNIFIED_FOUND_MODES else "act:click_left"
            click_before = False
        else:
            default_found = raw_on_found
            click_before = (raw_action != "wait_only")

        self.branch_found = _BranchRow(
            _UNIFIED_FOUND_MODES,
            default_mode=default_found,
            step=int(ev.get("found_step", 1)),
            macro_id=str(ev.get("found_macro") or ""),
            step_choices=step_choices,
            macro_choices=macro_choices,
            allow_click_before=True,
            click_before=click_before,
            click_action=raw_action,
            parent=self,
        )
        self.combo_action = self.branch_found.combo
        self.combo_found = self.branch_found.combo
        form.addRow("Khi tìm thấy:", self.branch_found)

        self.spin_found_delay = QDoubleSpinBox()
        self.spin_found_delay.setRange(0.0, 300.0)
        self.spin_found_delay.setDecimals(2)
        self.spin_found_delay.setSingleStep(0.5)
        self.spin_found_delay.setSuffix(" giây")
        self.spin_found_delay.setValue(float(ev.get("found_delay", 0.0)))
        self.spin_found_delay.setToolTip(
            "Sau khi tìm thấy hình ảnh, chờ thêm khoảng thời gian này rồi mới thực hiện hành động (0 = làm ngay lập tức)."
        )
        form.addRow("Đợi trước khi làm:", self.spin_found_delay)

        self.spin_conf = QSpinBox()
        self.spin_conf.setRange(50, 100)
        self.spin_conf.setSuffix(" %")
        self.spin_conf.setValue(int(round(float(ev.get("conf", 0.85)) * 100)))
        self.spin_conf.setToolTip("Mức độ giống nhau tối thiểu giữa hình mẫu và màn hình (mặc định 85%).")
        form.addRow("Độ chính xác:", self.spin_conf)

        self.chk_wait_forever = QCheckBox("Chờ không giới hạn cho tới khi hình xuất hiện")
        self.chk_wait_forever.setToolTip(
            "Macro sẽ đứng chờ tại bước này cho tới khi hình ảnh xuất hiện trên màn hình rồi mới thực hiện mục ‘Khi tìm thấy’."
        )
        self.chk_wait_forever.setChecked(bool(ev.get("wait_forever", False)))
        form.addRow("", self.chk_wait_forever)

        self.spin_timeout = QDoubleSpinBox()
        self.spin_timeout.setRange(0.0, 300.0)
        self.spin_timeout.setDecimals(1)
        self.spin_timeout.setSuffix(" giây")
        self.spin_timeout.setValue(float(ev.get("timeout", 10.0)))
        self.spin_timeout.setToolTip("Đặt 0 giây để chỉ quét 1 lần ngay lập tức rồi rẽ nhánh.")
        form.addRow("Chờ tối đa:", self.spin_timeout)

        fail_labels = {
            k: (v + " và báo lỗi" if k == "stop" else v + " bước này" if k == "skip" else v)
            for k, v in IMAGE_FAIL_MODES.items()
        }
        self.branch_fail = _BranchRow(
            fail_labels,
            default_mode=str(ev.get("on_fail", "stop")),
            step=int(ev.get("fail_step", 1)),
            macro_id=str(ev.get("fail_macro") or ""),
            step_choices=step_choices,
            macro_choices=macro_choices,
            parent=self,
        )
        self.combo_fail = self.branch_fail.combo
        form.addRow("Nếu không thấy:", self.branch_fail)
        self.chk_wait_forever.toggled.connect(self._sync_wait_mode)
        self._sync_wait_mode(self.chk_wait_forever.isChecked())

        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0.0, 86_400_000.0)
        self.spin_delay.setDecimals(0)
        self.spin_delay.setSuffix(" ms")
        self.spin_delay.setValue(float(ev.get("d", 0.0)))
        form.addRow("Chờ trước bước:", self.spin_delay)

        root.addLayout(form)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        root.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy")
        self.btn_ok = QPushButton("Lưu thao tác" if event else "Thêm vào macro")
        self.btn_ok.setProperty("kind", "primary")
        self.btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        self.btn_ok.clicked.connect(self._on_accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(self.btn_ok)
        root.addLayout(btns)

        self._refresh_preview()
        self._refresh_region()

    def _sync_wait_mode(self, forever: bool) -> None:
        self.spin_timeout.setEnabled(not forever)
        self.branch_fail.setEnabled(not forever)

    def _set_status(self, text: str, kind: str = "info") -> None:
        t = theme.tokens()
        col = {"ok": t["ok"], "error": t["rec"], "warn": t["warn"]}.get(kind, t["muted"])
        self.status_lbl.setStyleSheet(f"color: {col};")
        self.status_lbl.setText(text)

    def _refresh_preview(self) -> None:
        has = bool(self._img_b64)
        self.btn_test.setEnabled(has)
        self.btn_ok.setEnabled(has)
        if not has:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Chưa có hình ảnh mẫu.\nHãy bấm “Chụp từ màn hình” để kéo chọn vùng ảnh, hoặc chọn file ảnh.")
            self.size_label.setText("")
            return
        pm = QPixmap()
        pm.loadFromData(base64.b64decode(self._img_b64), "PNG")
        if pm.isNull():
            self._set_status("Ảnh mẫu không hợp lệ.", "error")
            return
        self._img_w, self._img_h = pm.width(), pm.height()
        scaled = pm.scaled(440, 175, Qt.KeepAspectRatio, Qt.SmoothTransformation) if (pm.width() > 440 or pm.height() > 175) else pm
        self.preview.setText("")
        self.preview.setPixmap(scaled)
        self.size_label.setText(f"Kích thước ảnh mẫu: {self._img_w} × {self._img_h} px")

    def _refresh_region(self) -> None:
        if self._region:
            x, y, w_px, h_px = self._region
            self.region_label.setText(f"Vùng ({x}, {y}) — {w_px} × {h_px} px")
            self.btn_region_clear.setEnabled(True)
        else:
            self.region_label.setText("Toàn màn hình")
            self.btn_region_clear.setEnabled(False)

    def _clear_region(self) -> None:
        self._region = None
        self._refresh_region()

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn hình ảnh mẫu", str(Path.home() / "Pictures"),
            "Hình ảnh (*.png *.jpg *.jpeg *.bmp);;Tất cả file (*.*)")
        if not path:
            return
        try:
            b64, w_px, h_px = file_to_base64(path)
        except Exception as exc:
            self._set_status(f"Không mở được file ảnh: {exc}", "error")
            return
        self._img_b64, self._img_w, self._img_h = b64, w_px, h_px
        if not self.edit_label.text().strip():
            self.edit_label.setText(Path(path).stem[:80])
        self._set_status("", "info")
        self._refresh_preview()

    # Tạm làm trong suốt cửa sổ thay vì hide() để KHÔNG làm thoát vòng lặp QDialog.exec().
    def _set_app_transparent(self, transparent: bool) -> None:
        op = 0.0 if transparent else 1.0
        self.setWindowOpacity(op)
        if self._main_window is not None:
            self._main_window.setWindowOpacity(op)
        QApplication.processEvents()

    def _start_snip(self, mode: str) -> None:
        self._set_app_transparent(True)
        QTimer.singleShot(220, lambda: self._open_snipper(mode))

    def _open_snipper(self, mode: str) -> None:
        try:
            rgb, origin = grab_screen_for_snip()
        except ScreenCaptureError as exc:
            self._set_app_transparent(False)
            self._set_status(str(exc), "error")
            return

        snip = ScreenSnipper(rgb, origin, mode=mode, parent=None)
        accepted = snip.exec() == QDialog.DialogCode.Accepted
        self._set_app_transparent(False)
        self.raise_()
        self.activateWindow()

        if not accepted:
            return
        if mode == "image" and snip.captured_b64:
            self._img_b64 = snip.captured_b64
            self._img_w = snip.captured_w
            self._img_h = snip.captured_h
            self._refresh_preview()
            self._set_status(f"Đã chụp vùng ảnh {self._img_w} × {self._img_h} px.", "ok")
        elif mode == "region" and snip.captured_rect:
            self._region = list(snip.captured_rect)
            self._refresh_region()
            x, y, w_px, h_px = self._region
            self._set_status(f"Đã chọn vùng tìm kiếm ({x}, {y}) — {w_px} × {h_px} px.", "ok")

    def _test_find(self) -> None:
        if not self._img_b64:
            return
        # Tạm làm trong suốt để không nhận nhầm chính ảnh preview trong hộp thoại.
        self._set_app_transparent(True)
        QTimer.singleShot(200, self._do_test_find)

    def _do_test_find(self) -> None:
        try:
            arr = base64_to_array(self._img_b64)
            conf = self.spin_conf.value() / 100.0
            region = tuple(self._region) if self._region else None
            match = find_on_screen(arr, confidence=conf, region=region)
        except Exception as exc:
            self._set_app_transparent(False)
            self._set_status(f"Lỗi khi tìm hình ảnh: {exc}", "error")
            return
        self._set_app_transparent(False)
        self.raise_()
        self.activateWindow()
        if match:
            self._flash = _MatchFlash(match)
            self._flash.show()
            self._set_status(
                f"Tìm thấy tại tọa độ ({match.center_x}, {match.center_y}) — độ khớp {int(match.score * 100)}%.",
                "ok")
        else:
            scope = "trong vùng đã chọn" if self._region else "trên màn hình"
            self._set_status(
                f"Không tìm thấy hình {scope} (ngưỡng {self.spin_conf.value()}%). "
                "Thử giảm độ chính xác hoặc kiểm tra lại vùng tìm kiếm.", "warn")

    def _on_accept(self) -> None:
        if not self._img_b64:
            self._set_status("Vui lòng chụp hoặc chọn một hình ảnh mẫu.", "error")
            return
        if self.branch_found.mode() == "run_macro" and not self.branch_found.macro_id():
            self._set_status("Chưa có macro khác để chọn cho mục ‘Khi tìm thấy’. Hãy tạo thêm macro hoặc chọn ‘Nhảy tới bước số…’.", "error")
            return
        if (not self.chk_wait_forever.isChecked()) and self.branch_fail.mode() == "run_macro" and not self.branch_fail.macro_id():
            self._set_status("Chưa có macro khác để chọn cho mục ‘Nếu không thấy’. Hãy tạo thêm macro hoặc chọn ‘Nhảy tới bước số…’.", "error")
            return
        self.accept()

    def result_event(self) -> dict:
        fmode = self.branch_found.mode()
        if fmode.startswith("act:"):
            action = fmode[4:]
            on_found = "next"
        else:
            on_found = fmode
            action = self.branch_found.click_action() if self.branch_found.click_before() else "wait_only"
        on_fail = self.branch_fail.mode()
        ev = {
            "t": "img",
            "d": round(float(self.spin_delay.value()), 1),
            "label": self.edit_label.text().strip(),
            "img": self._img_b64,
            "w": self._img_w,
            "h": self._img_h,
            "action": action,
            "conf": round(self.spin_conf.value() / 100.0, 2),
            "timeout": round(float(self.spin_timeout.value()), 1),
            "on_fail": on_fail,
        }
        found_delay = round(float(self.spin_found_delay.value()), 2)
        if found_delay > 0:
            ev["found_delay"] = found_delay
        if on_found != "next":
            ev["on_found"] = on_found
        if on_found == "jump":
            ev["found_step"] = self.branch_found.step()
        elif on_found == "run_macro":
            ev["found_macro"] = self.branch_found.macro_id()
            ev["found_macro_name"] = self.branch_found.macro_name()
        if on_fail == "jump":
            ev["fail_step"] = self.branch_fail.step()
        elif on_fail == "run_macro":
            ev["fail_macro"] = self.branch_fail.macro_id()
            ev["fail_macro_name"] = self.branch_fail.macro_name()
        if self.chk_wait_forever.isChecked():
            ev["wait_forever"] = True
        if self._region:
            ev["region"] = list(self._region)
        return ev


class GotoActionDialog(QDialog):
    """Hộp thoại thêm / sửa bước Chuyển bước (nhảy bước, chạy macro con, kết thúc vòng, dừng)."""

    def __init__(self, event: dict | None = None,
                 step_choices: list[tuple[int, str]] | None = None,
                 macro_choices: list[tuple[str, str]] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chuyển bước / Rẽ nhánh")
        self.setMinimumWidth(480)
        ev = event or {}

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        tip = QLabel("Dùng để nhảy qua nhánh khác sau khi xong nhánh Nếu thấy, gọi chạy một macro con, "
                     "hoặc kết thúc sớm vòng lặp hiện tại.")
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        root.addWidget(tip)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignLeft)

        self.branch = _BranchRow(
            GOTO_MODES,
            default_mode=str(ev.get("mode", "jump")),
            step=int(ev.get("step", 1)),
            macro_id=str(ev.get("macro") or ""),
            step_choices=step_choices,
            macro_choices=macro_choices,
            parent=self,
        )
        form.addRow("Hành động:", self.branch)

        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setRange(0.0, 86_400_000.0)
        self.spin_delay.setDecimals(0)
        self.spin_delay.setSuffix(" ms")
        self.spin_delay.setValue(float(ev.get("d", 0.0)))
        form.addRow("Chờ trước bước:", self.spin_delay)
        root.addLayout(form)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet(f"color: {theme.tokens()['rec']};")
        root.addWidget(self.status_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("Hủy")
        btn_ok = QPushButton("Lưu bước" if event else "Thêm vào macro")
        btn_ok.setProperty("kind", "primary")
        btn_ok.setDefault(True)
        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

    def _on_accept(self) -> None:
        if self.branch.mode() == "run_macro" and not self.branch.macro_id():
            self.status_lbl.setText("Chưa có macro khác để chọn. Hãy tạo thêm macro hoặc chọn ‘Nhảy tới bước số…’.")
            return
        self.accept()

    def result_event(self) -> dict:
        mode = self.branch.mode()
        ev: dict = {"t": "goto", "d": round(float(self.spin_delay.value()), 1), "mode": mode}
        if mode == "jump":
            ev["step"] = self.branch.step()
        elif mode == "run_macro":
            ev["macro"] = self.branch.macro_id()
            ev["macro_name"] = self.branch.macro_name()
        return ev
