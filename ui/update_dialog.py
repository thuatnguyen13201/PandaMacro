"""Hộp thoại cập nhật 1 chạm cho Panda Macro (tự kết nối tới thuatnguyen13201/PandaMacro)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
                               QPushButton, QVBoxLayout)

from settings.settings import Settings
from ui import theme
from ui.widgets import TextIconButton
from utils.paths import APP_DISPLAY_NAME, APP_VERSION, data_dir
from utils.updater import (DEFAULT_UPDATE_REPO, ReleaseInfo, UpdateChecker, UpdateDownloader, is_newer,
                           launch_self_replace)


def _fmt_mb(num: int) -> str:
    return f"{num / (1024 * 1024):.1f} MB".replace(".", ",")


class UpdateDialog(QDialog):
    """Tự động kiểm tra bản mới trên GitHub và cho phép bấm 'Tải và cập nhật ngay'."""

    restart_requested = Signal()

    def __init__(self, settings: Settings, cached_release: ReleaseInfo | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Cập nhật – {APP_DISPLAY_NAME}")
        self.setMinimumWidth(480)
        self.s = settings
        self._source = str(settings["update_source"] or "").strip() or DEFAULT_UPDATE_REPO
        self._release: ReleaseInfo | None = cached_release
        self._checker: UpdateChecker | None = None
        self._downloader: UpdateDownloader | None = None
        self.restart_pending: bool = False

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 14)
        root.setSpacing(12)

        # Thẻ thông tin phiên bản hiện tại
        card = QFrame()
        card.setObjectName("Panel")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(6)
        head = QHBoxLayout()
        title = QLabel(f"{APP_DISPLAY_NAME}  v{APP_VERSION}")
        title.setObjectName("PanelTitle")
        self.btn_check = TextIconButton("update", "Kiểm tra lại")
        self.btn_check.clicked.connect(self.start_check)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.btn_check)
        cl.addLayout(head)

        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        cl.addWidget(self.status_lbl)
        root.addWidget(card)

        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setReadOnly(True)
        self.notes_edit.setMaximumHeight(160)
        self.notes_edit.setPlaceholderText("Nội dung thay đổi của phiên bản mới.")
        self.notes_edit.hide()
        root.addWidget(self.notes_edit)

        # Tiến trình tải
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.hide()
        self.progress_lbl = QLabel("")
        self.progress_lbl.setObjectName("Faint")
        self.progress_lbl.hide()
        root.addWidget(self.progress_bar)
        root.addWidget(self.progress_lbl)

        # Nút hành động chính: Tải và cập nhật ngay
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_close = QPushButton("Đóng")
        self.btn_install = QPushButton("Tải và cập nhật ngay")
        self.btn_install.setProperty("kind", "primary")
        self.btn_install.setDefault(True)
        self.btn_install.setEnabled(False)
        self.btn_close.clicked.connect(self._on_close)
        self.btn_install.clicked.connect(self._start_download)
        btns.addWidget(self.btn_close)
        btns.addWidget(self.btn_install)
        root.addLayout(btns)

        if cached_release is not None and is_newer(cached_release.version, APP_VERSION):
            self._show_release(True, cached_release)
        else:
            self.start_check()

    def _set_status(self, text: str, kind: str = "info") -> None:
        t = theme.tokens()
        col = {"ok": t["ok"], "error": t["rec"], "warn": t["warn"], "primary": t["primary"]}.get(kind, t["muted"])
        weight = " font-weight: 600;" if kind in ("ok", "primary", "error") else ""
        self.status_lbl.setStyleSheet(f"color: {col};{weight}")
        self.status_lbl.setText(text)
        self.adjustSize()

    def start_check(self) -> None:
        if (self._checker and self._checker.isRunning()) or (self._downloader and self._downloader.isRunning()):
            return
        self._release = None
        self.btn_check.setEnabled(False)
        self.btn_install.setEnabled(False)
        self.notes_edit.hide()
        self._set_status("Đang kiểm tra phiên bản mới trên GitHub…", "info")

        checker = UpdateChecker(self._source, self)
        checker.checked.connect(self._on_checked)
        checker.failed.connect(self._on_check_failed)
        self._checker = checker
        checker.start()

    def _on_checked(self, has_update: bool, info: ReleaseInfo) -> None:
        self.btn_check.setEnabled(True)
        self._show_release(has_update, info)

    def _show_release(self, has_update: bool, info: ReleaseInfo) -> None:
        self._release = info
        if has_update:
            size_txt = f" ({_fmt_mb(info.size)})" if info.size else ""
            self._set_status(f"Đã có phiên bản mới v{info.version}{size_txt}!", "primary")
            self.btn_install.setEnabled(True)
            if info.notes:
                self.notes_edit.setPlainText(info.notes)
                self.notes_edit.show()
        else:
            self._set_status(f"Bạn đang dùng phiên bản mới nhất (v{APP_VERSION}).", "ok")
            self.btn_install.setEnabled(False)
            self.notes_edit.hide()

    def _on_check_failed(self, msg: str) -> None:
        self.btn_check.setEnabled(True)
        self._set_status(msg, "error")

    def _start_download(self) -> None:
        if not self._release or (self._downloader and self._downloader.isRunning()):
            return
        info = self._release
        safe_ver = "".join(c for c in info.version if c.isalnum() or c in "._-") or "new"
        dest = data_dir() / "updates" / f"PandaMacro-{safe_ver}.exe"

        self.btn_check.setEnabled(False)
        self.btn_install.setEnabled(False)
        self.btn_close.setText("Hủy tải")
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.progress_lbl.setText("Đang kết nối để tải bản cập nhật…")
        self.progress_lbl.show()
        self._set_status(f"Đang tải Panda Macro v{info.version}…", "primary")

        dl = UpdateDownloader(info, dest, self)
        dl.progress.connect(self._on_progress)
        dl.finished_download.connect(self._on_downloaded)
        dl.failed.connect(self._on_download_failed)
        self._downloader = dl
        dl.start()

    def _on_progress(self, downloaded: int, total: int) -> None:
        if total > 0:
            pct = min(1.0, downloaded / total)
            self.progress_bar.setRange(0, 1000)
            self.progress_bar.setValue(int(pct * 1000))
            self.progress_lbl.setText(f"Đã tải {_fmt_mb(downloaded)} / {_fmt_mb(total)} ({int(pct * 100)}%)")
        else:
            self.progress_bar.setRange(0, 0)
            self.progress_lbl.setText(f"Đã tải {_fmt_mb(downloaded)}…")

    def _on_downloaded(self, path_str: str) -> None:
        self._downloader = None
        path = Path(path_str)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(1000)
        self.btn_close.setText("Đóng")
        if getattr(sys, "frozen", False):
            try:
                if launch_self_replace(path):
                    self.restart_pending = True
                    self._set_status("Tải xong! Đang khởi động lại để cập nhật phiên bản mới…", "ok")
                    self.accept()
                    return
            except OSError as exc:
                self._set_status(f"Đã tải file tại {path} nhưng không thể tự thay thế: {exc}", "error")
                return
        self._set_status(f"Đã tải xong bản mới tại: {path}", "ok")
        self.progress_lbl.setText("Đang chạy từ mã nguồn Python nên không tự ghi đè. Bạn có thể chạy trực tiếp file EXE vừa tải.")
        self.btn_check.setEnabled(True)
        try:
            os.startfile(str(path.parent))
        except OSError:
            pass

    def _on_download_failed(self, msg: str) -> None:
        self._downloader = None
        self.btn_check.setEnabled(True)
        self.btn_install.setEnabled(bool(self._release))
        self.btn_close.setText("Đóng")
        self.progress_bar.hide()
        self.progress_lbl.hide()
        self._set_status(msg, "error")

    def _on_close(self) -> None:
        if self._downloader and self._downloader.isRunning():
            self._downloader.cancel()
            return
        self.reject()

    def closeEvent(self, e):
        if self._downloader and self._downloader.isRunning():
            self._downloader.cancel()
            self._downloader.wait(1500)
        if self._checker and self._checker.isRunning():
            self._checker.wait(1000)
        super().closeEvent(e)
