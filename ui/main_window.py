"""Cửa sổ chính Panda Macro: dựng giao diện và điều phối ghi / phát / quản lý macro.

Nghiệp vụ nằm ở recorder/, playback/, macro/, shortcuts/, settings/; lớp này chỉ
kết nối các bộ máy với giao diện và quản lý trạng thái.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton,
                               QSpinBox, QSplitter, QSystemTrayIcon, QVBoxLayout, QWidget)

from macro.model import Macro, MacroFormatError, default_macro_name, format_duration
from macro.storage import MacroStore, StorageError
from playback.player import PlaybackOptions, Player
from recorder.hooks import HookError
from recorder.recorder import Recorder
from settings.settings import Settings
from shortcuts.hotkeys import ACTION_LABELS, ACTIONS, HotkeyManager
from ui import theme
from ui.coord_picker import CoordDialog, TextActionDialog
from ui.event_table import EventPanel
from ui.floating_bar import FloatingMiniBar
from ui.icons import logo_icon, make_icon
from ui.image_dialog import GotoActionDialog, ImageActionDialog
from ui.macro_list import MacroListPanel
from ui.record_dialog import RecordTargetDialog
from ui.settings_dialog import SettingsDialog
from ui.titlebar import TitleBar
from ui.update_dialog import UpdateDialog
from ui.widgets import ActionButton, HotkeyEdit, Segmented, StatusDot, Toast, vsep
from utils import winapi as w
from utils.keynames import hotkey_text
from utils.paths import APP_DISPLAY_NAME, APP_VERSION
from utils.updater import DEFAULT_UPDATE_REPO, ReleaseInfo, UpdateChecker, is_newer

RECORDING_STATES = ("recording", "rec_paused")
PLAYING_STATES = ("countdown", "playing", "play_paused")


class _EdgeGrip(QWidget):
    """Vùng mép trong suốt để kéo đổi kích thước cửa sổ không viền."""

    def __init__(self, parent, edges, cursor):
        super().__init__(parent)
        self._edges = edges
        self.setCursor(cursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemResize(self._edges)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings, store: MacroStore):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint)
        self.settings = settings
        self.store = store
        self.recorder = Recorder()
        self.player: Player | None = None
        self.hotkeys = HotkeyManager(self)
        self.state = "idle"
        self.current: Macro | None = None
        self._live_events: list[dict] = []
        self._rec_base_count = 0
        self._rec_target: Macro | None = None
        self._rec_insert_at: int | None = None
        self._rec_new_name: str = ""
        self._quitting = False
        self._minimized_for_action = False
        self._tray_hint_shown = False
        self._last_row_update = 0.0
        self._play_repeat = 1
        self._play_loop = 0
        self._last_loop_summary = ""
        self._update_checker: UpdateChecker | None = None
        self._available_release: ReleaseInfo | None = None

        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setWindowIcon(logo_icon())
        self.setMinimumSize(1060, 660)
        self.resize(1320, 820)

        self._build_ui()
        self._build_tray()
        self._update_hotkey_labels()
        self._apply_state()

        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(200)
        self._rec_timer.timeout.connect(self._poll_recording)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(lambda: self._save_current(silent=True))

        self.hotkeys.triggered.connect(self._on_hotkey)
        self.hotkeys.start()
        self.apply_theme()
        self._restore_geometry()
        self._load_macros(select_id=settings["last_macro"] or None)
        QTimer.singleShot(300, self._startup_checks)
        screen = QGuiApplication.primaryScreen()
        if screen:
            screen.virtualGeometryChanged.connect(self._on_screen_changed)

    # ======================================================================================
    # Dựng giao diện
    # ======================================================================================
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        root.setAttribute(Qt.WA_StyledBackground, True)
        self.root = root
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        self.titlebar = TitleBar(self)
        self.titlebar.update_clicked.connect(self.open_update_dialog)
        self.titlebar.theme_clicked.connect(self.toggle_theme)
        self.titlebar.settings_clicked.connect(self.open_settings)
        v.addWidget(self.titlebar)

        # --- Thanh điều khiển chính ---------------------------------------------------------
        bar = QFrame()
        bar.setObjectName("ControlBar")
        bl = QVBoxLayout(bar)
        bl.setContentsMargins(16, 12, 16, 12)
        bl.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_record = ActionButton("record", "Ghi", "record")
        self.btn_pause = ActionButton("pause", "Tạm dừng")
        self.btn_stop = ActionButton("stop", "Dừng")
        self.btn_play = ActionButton("play", "Phát lại", "primary")
        self.btn_save = ActionButton("save", "Lưu macro")
        self.btn_record.setToolTip("Bắt đầu ghi thao tác chuột và bàn phím")
        self.btn_pause.setToolTip("Tạm dừng hoặc tiếp tục việc ghi / phát lại")
        self.btn_play.setToolTip("Phát lại macro đang chọn")
        self.btn_save.setToolTip("Lưu macro đang chọn (macro cũng được lưu tự động khi có thay đổi)")
        for b in (self.btn_record, self.btn_pause, self.btn_stop):
            row.addWidget(b)
        row.addSpacing(4)
        row.addWidget(vsep())
        row.addSpacing(4)
        row.addWidget(self.btn_play)
        row.addWidget(self.btn_save)
        row.addStretch(1)
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("Faint")
        row.addWidget(self.hint_label)
        bl.addLayout(row)

        opts = QHBoxLayout()
        opts.setSpacing(8)

        def label(text):
            lbl = QLabel(text)
            lbl.setObjectName("OptionLabel")
            return lbl

        self.combo_repeat = QComboBox()
        for text, val in (("Phát một lần", "once"), ("Lặp số lần", "count"), ("Lặp liên tục", "infinite")):
            self.combo_repeat.addItem(text, val)
        self.spin_count = QSpinBox()
        self.spin_count.setRange(1, 99999)
        self.spin_count.setSuffix(" lần")
        self.spin_count.setFixedWidth(92)
        self.seg_speed = Segmented([("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0), ("5x", 5.0)])
        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(0, 600)
        self.spin_delay.setSuffix(" giây")
        self.spin_delay.setFixedWidth(92)
        self.chk_follow_app = QCheckBox("Phát theo ứng dụng đã ghi")
        self.chk_follow_app.setToolTip(
            "Tự động mở lại đúng cửa sổ ứng dụng đã ghi và dịch tọa độ chuột theo vị trí cửa sổ đó."
        )
        opts.addWidget(label("Lặp lại"))
        opts.addWidget(self.combo_repeat)
        opts.addWidget(self.spin_count)
        opts.addSpacing(14)
        opts.addWidget(label("Tốc độ"))
        opts.addWidget(self.seg_speed)
        opts.addSpacing(14)
        opts.addWidget(label("Chờ trước khi phát"))
        opts.addWidget(self.spin_delay)
        opts.addSpacing(14)
        opts.addWidget(self.chk_follow_app)
        opts.addStretch(1)
        bl.addLayout(opts)
        v.addWidget(bar)

        s = self.settings
        idx = max(0, self.combo_repeat.findData(s["repeat_mode"]))
        self.combo_repeat.setCurrentIndex(idx)
        self.spin_count.setValue(int(s["repeat_count"]))
        self.seg_speed.set_value(float(s["play_speed"]))
        self.spin_delay.setValue(int(s["start_delay"]))
        self.chk_follow_app.setChecked(bool(s["follow_target_app"]))
        self.combo_repeat.currentIndexChanged.connect(self._on_options_changed)
        self.spin_count.valueChanged.connect(self._on_options_changed)
        self.seg_speed.changed.connect(self._on_options_changed)
        self.spin_delay.valueChanged.connect(self._on_options_changed)
        self.chk_follow_app.toggled.connect(self._on_options_changed)

        # --- Nội dung: danh sách macro | chi tiết thao tác ---------------------------------------
        content = QWidget()
        cl = QHBoxLayout(content)
        cl.setContentsMargins(14, 14, 14, 14)
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(12)
        split.setChildrenCollapsible(False)
        self.macro_list = MacroListPanel()
        self.macro_list.setMinimumWidth(270)
        self.event_panel = EventPanel()
        split.addWidget(self.macro_list)
        split.addWidget(self.event_panel)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([330, 960])
        cl.addWidget(split)
        v.addWidget(content, 1)

        # --- Thanh trạng thái ---------------------------------------------------------------
        sb = QFrame()
        sb.setObjectName("StatusBar")
        sb.setProperty("state", "idle")
        sb.setFixedHeight(40)
        self.status_bar = sb
        sl = QHBoxLayout(sb)
        sl.setContentsMargins(16, 0, 16, 0)
        sl.setSpacing(10)
        self.status_dot = StatusDot()
        self.status_text = QLabel("Sẵn sàng")
        self.status_text.setObjectName("StatusText")
        sl.addWidget(self.status_dot)
        sl.addWidget(self.status_text)
        sl.addStretch(1)

        def stat(name):
            lbl = QLabel(name)
            lbl.setObjectName("Muted")
            val = QLabel("0")
            val.setObjectName("StatValue")
            sl.addWidget(lbl)
            sl.addWidget(val)
            return val

        self.stat_count = stat("Tổng thao tác")
        sl.addSpacing(14)
        self.stat_duration = stat("Thời lượng")
        sl.addSpacing(14)
        self.stat_loops = stat("Lần lặp")
        sl.addSpacing(14)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(180)
        self.progress_label = QLabel("")
        self.progress_label.setObjectName("StatValue")
        self.progress_label.setMinimumWidth(40)
        self.progress.hide()
        self.progress_label.hide()
        sl.addWidget(self.progress)
        sl.addWidget(self.progress_label)
        self._progress_anim = QPropertyAnimation(self.progress, b"value", self)
        self._progress_anim.setDuration(160)
        self._progress_anim.setEasingCurve(QEasingCurve.OutCubic)
        v.addWidget(sb)

        self.toast = Toast(root)
        self.mini_bar = FloatingMiniBar()
        self.mini_bar.pause_clicked.connect(self.toggle_pause)
        self.mini_bar.stop_clicked.connect(self.stop_any)
        self.mini_bar.open_clicked.connect(self.show_window)

        # Vùng kéo đổi kích thước
        C = Qt.CursorShape
        self._grips = [
            _EdgeGrip(root, Qt.LeftEdge, C.SizeHorCursor), _EdgeGrip(root, Qt.RightEdge, C.SizeHorCursor),
            _EdgeGrip(root, Qt.TopEdge, C.SizeVerCursor), _EdgeGrip(root, Qt.BottomEdge, C.SizeVerCursor),
            _EdgeGrip(root, Qt.TopEdge | Qt.LeftEdge, C.SizeFDiagCursor),
            _EdgeGrip(root, Qt.BottomEdge | Qt.RightEdge, C.SizeFDiagCursor),
            _EdgeGrip(root, Qt.TopEdge | Qt.RightEdge, C.SizeBDiagCursor),
            _EdgeGrip(root, Qt.BottomEdge | Qt.LeftEdge, C.SizeBDiagCursor),
        ]

        # Kết nối
        self.btn_record.clicked.connect(lambda: self.start_recording(True))
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_stop.clicked.connect(self.stop_any)
        self.btn_play.clicked.connect(lambda: self.start_playback(from_hotkey=False))
        self.btn_save.clicked.connect(lambda: self._save_current(silent=False))
        ml = self.macro_list
        ml.selected.connect(self._on_macro_selected)
        ml.new_requested.connect(self.new_macro)
        ml.import_requested.connect(self.import_macros)
        ml.rename_requested.connect(self._focus_rename)
        ml.duplicate_requested.connect(self.duplicate_macro)
        ml.hotkey_requested.connect(self._assign_macro_hotkey)
        ml.export_requested.connect(self.export_macro)
        ml.delete_requested.connect(self.delete_macro)
        ep = self.event_panel
        ep.model.edited.connect(self._on_events_edited)
        ep.name_changed.connect(self._on_name_changed)
        ep.clear_requested.connect(self._clear_events)
        ep.set_delay_requested.connect(self._set_delay_dialog)
        ep.add_image_requested.connect(lambda: self._add_image_action(wait_preset=False))
        ep.wait_image_requested.connect(lambda: self._add_image_action(wait_preset=True))
        ep.edit_image_requested.connect(self._edit_image_action)
        ep.pick_coord_requested.connect(self._pick_coord_action)
        ep.add_text_requested.connect(self._add_text_action)
        ep.edit_text_requested.connect(self._edit_text_action)
        ep.add_goto_requested.connect(self._add_goto_action)
        ep.edit_goto_requested.connect(self._edit_goto_action)
        ep.play_from_requested.connect(lambda row: self.start_playback(from_hotkey=False, start_index=row))
        ep.clean_moves_requested.connect(self._clean_mouse_moves)
        ep.status_hint.connect(lambda msg: self.toast_msg(msg, "info", 2000))
        ep.chk_hide_moves.setChecked(bool(self.settings["hide_mouse_moves"]))
        ep.chk_hide_moves.toggled.connect(lambda v: self.settings.__setitem__("hide_mouse_moves", v))

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(logo_icon(), self)
        self.tray.setToolTip(APP_DISPLAY_NAME)
        menu = QMenu()
        menu.addAction("Mở Panda Macro", self.show_window)
        menu.addSeparator()
        self.tray_record = menu.addAction("Bắt đầu ghi", lambda: self.start_recording(True))
        self.tray_play = menu.addAction("Phát macro", lambda: self.start_playback(from_hotkey=True))
        self.tray_stop = menu.addAction("Dừng", self.stop_any)
        menu.addSeparator()
        menu.addAction("Thoát", self.quit_app)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def showEvent(self, e):
        super().showEvent(e)
        w.set_round_corners(int(self.winId()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        wdt, hgt, m, c = self.root.width(), self.root.height(), 5, 12
        g = self._grips
        g[0].setGeometry(0, c, m, hgt - 2 * c)
        g[1].setGeometry(wdt - m, c, m, hgt - 2 * c)
        g[2].setGeometry(c, 0, wdt - 2 * c - 150, m)  # chừa vùng nút cửa sổ
        g[3].setGeometry(c, hgt - m, wdt - 2 * c, m)
        g[4].setGeometry(0, 0, c, c)
        g[5].setGeometry(wdt - c, hgt - c, c, c)
        g[6].setGeometry(wdt - m, 0, m, m)
        g[7].setGeometry(0, hgt - c, c, c)
        for grip in g:
            grip.raise_()
        self.toast.reposition()

    # ======================================================================================
    # Giao diện: trạng thái, theme, tiện ích
    # ======================================================================================
    def apply_theme(self) -> None:
        theme.set_theme(self.settings["theme"])
        QApplication.instance().setStyleSheet(theme.stylesheet())
        self.titlebar.sync_theme_icon()

    def toggle_theme(self) -> None:
        self.settings["theme"] = "light" if self.settings["theme"] == "dark" else "dark"
        self.settings.save()
        self.apply_theme()

    def _hk(self, action: str) -> str:
        return hotkey_text(*self.settings.hotkey(action))

    def _update_hotkey_labels(self) -> None:
        def chip(action):
            m, v = self.settings.hotkey(action)
            return hotkey_text(m, v) if v else ""
        self.btn_record.set_hotkey(chip("record"))
        self.btn_pause.set_hotkey(chip("pause"))
        self.btn_stop.set_hotkey(chip("stop_record"))
        self.btn_play.set_hotkey(chip("play"))
        self.btn_stop.setToolTip(f"Dừng ghi ({self._hk('stop_record')}) hoặc dừng phát lại ({self._hk('stop_play')})")
        self.event_panel.empty_text.setText(
            f"Nhấn Ghi ({self._hk('record')}) để bắt đầu ghi thao tác chuột và bàn phím.\n"
            f"Nhấn Dừng ({self._hk('stop_record')}) khi xong, các thao tác sẽ hiện ở đây.")
        self.tray_record.setText(f"Bắt đầu ghi ({self._hk('record')})")
        self.tray_play.setText(f"Phát macro ({self._hk('play')})")
        self.tray_stop.setText(f"Dừng ({self._hk('stop_record')} / {self._hk('stop_play')})")
        self.mini_bar.btn_pause.setToolTip(f"Tạm dừng / Tiếp tục ({self._hk('pause')})")
        self.mini_bar.btn_stop.setToolTip(f"Dừng ngay ({self._hk('stop_record')} / {self._hk('stop_play')})")

    def _set_bar_state(self, state: str) -> None:
        self.status_bar.setProperty("state", state)
        for wdg in (self.status_bar, self.status_text):
            wdg.style().unpolish(wdg)
            wdg.style().polish(wdg)
        self.status_dot.set_state(state)

    def _apply_state(self) -> None:
        st = self.state
        idle = st == "idle"
        has_events = bool(self.current and self.current.events)
        recording = st in RECORDING_STATES
        playing = st in PLAYING_STATES
        paused = st in ("rec_paused", "play_paused")

        self.btn_record.setEnabled(idle or st == "rec_paused")
        self.btn_record.set_active(recording)
        self.btn_record.setText("Đang ghi" if st == "recording" else "Ghi")
        self.btn_pause.setEnabled(recording or playing)
        self.btn_pause.setText("Tiếp tục" if paused else "Tạm dừng")
        self.btn_pause.set_icon_name("play" if paused else "pause")
        self.btn_stop.setEnabled(recording or playing)
        self.btn_play.setEnabled((idle and has_events) or st == "play_paused")
        self.btn_save.setEnabled(idle and self.current is not None)
        for wdg in (self.combo_repeat, self.seg_speed, self.spin_delay, self.chk_follow_app):
            wdg.setEnabled(idle)
        self.spin_count.setEnabled(idle and self.combo_repeat.currentData() == "count")
        self.macro_list.set_locked(not idle)
        self.event_panel.set_editing_enabled(idle and self.current is not None)
        self.event_panel.name_edit.setEnabled(self.current is not None or recording)
        self.titlebar.btn_settings.setEnabled(idle)
        self.titlebar.btn_update.setEnabled(idle)
        self.tray_record.setEnabled(idle)
        self.tray_play.setEnabled(idle and has_events)
        self.tray_stop.setEnabled(not idle)

        if st == "recording":
            self._set_bar_state("recording")
            self.status_text.setText("Đang ghi thao tác…")
            self.hint_label.setText(f"{self._hk('pause')} tạm dừng   {self._hk('stop_record')} dừng ghi")
        elif st == "rec_paused":
            self._set_bar_state("paused")
            self.status_text.setText("Đã tạm dừng ghi")
            self.hint_label.setText(f"{self._hk('pause')} để ghi tiếp")
        elif st == "countdown":
            self._set_bar_state("playing")
        elif st == "playing":
            self._set_bar_state("playing")
            self.hint_label.setText(f"{self._hk('stop_play')} hoặc Esc để dừng ngay")
        elif st == "play_paused":
            self._set_bar_state("paused")
            self.status_text.setText("Đã tạm dừng phát lại")
            self.hint_label.setText(f"{self._hk('pause')} để phát tiếp")
        else:
            self._set_bar_state("idle")
            self.status_text.setText("Sẵn sàng")
            self.hint_label.setText("")
        self.progress.setVisible(playing)
        self.progress_label.setVisible(playing)
        self.tray.setToolTip(f"{APP_DISPLAY_NAME} – {self.status_text.text()}")
        self._sync_mini_bar()
        if idle:
            self._update_stats()

    def _sync_mini_bar(self, text: str | None = None) -> None:
        if self._quitting or self.state == "idle" or not self.settings["floating_bar"]:
            self.mini_bar.hide()
            return
        st = self.state
        dot_state = "recording" if st == "recording" else "paused" if st in ("rec_paused", "play_paused") else "playing"
        paused = st in ("rec_paused", "play_paused")
        self.mini_bar.update_status(dot_state, text or self.status_text.text(), paused=paused)
        self.mini_bar.show_bar()

    def _update_stats(self, count: int | None = None, duration_ms: float | None = None) -> None:
        if count is None:
            events = self.current.events if self.current else []
            count = len(events)
            duration_ms = sum(float(e.get("d", 0)) for e in events)
        self.stat_count.setText(f"{count:,}".replace(",", "."))
        self.stat_duration.setText(format_duration(duration_ms or 0))
        if self.state not in PLAYING_STATES:
            self._update_loop_label()

    def _planned_loop_text(self) -> str:
        mode = self.settings["repeat_mode"]
        if mode == "once":
            return "1 lần"
        if mode == "infinite":
            return "Liên tục"
        return f"{int(self.settings['repeat_count'])} lần"

    def _update_loop_label(self) -> None:
        if self.state in PLAYING_STATES:
            if self._play_loop <= 0:
                self.stat_loops.setText(f"0 / {self._play_repeat}" if self._play_repeat > 0 else "0")
            elif self._play_repeat == 0:
                self.stat_loops.setText(f"Lần {self._play_loop}")
            else:
                self.stat_loops.setText(f"{self._play_loop} / {self._play_repeat}")
        elif self._last_loop_summary:
            self.stat_loops.setText(self._last_loop_summary)
        else:
            self.stat_loops.setText(self._planned_loop_text())

    def toast_msg(self, text: str, kind: str = "info", msec: int = 3800) -> None:
        self.toast.show_message(text, kind, msec)
        if not self.isVisible() or self.isMinimized():
            if kind in ("error", "warning"):
                self.notify("Panda Macro", text, force=True)

    def notify(self, title: str, text: str, force: bool = False) -> None:
        if (force or self.settings["notifications"]) and self.tray.isVisible() and self.tray.supportsMessages():
            self.tray.showMessage(title, text, logo_icon(), 3500)

    def _message(self, icon, title: str, text: str, buttons: list[tuple[str, QMessageBox.ButtonRole]],
                 checkbox: str | None = None):
        box = QMessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setText(text)
        created = [box.addButton(label, role) for label, role in buttons]
        if created:
            box.setDefaultButton(created[0])
        chk = None
        if checkbox:
            chk = QCheckBox(checkbox)
            box.setCheckBox(chk)
        box.exec()
        clicked = box.clickedButton()
        index = created.index(clicked) if clicked in created else -1
        return index, (chk.isChecked() if chk else False)

    def _error_box(self, title: str, text: str) -> None:
        self.show_window()
        self._message(QMessageBox.Critical, title, text, [("Đã hiểu", QMessageBox.AcceptRole)])

    def _confirm(self, title: str, text: str, ok: str, icon=QMessageBox.Warning) -> bool:
        idx, _ = self._message(icon, title, text, [(ok, QMessageBox.AcceptRole), ("Hủy", QMessageBox.RejectRole)])
        return idx == 0

    # ======================================================================================
    # Quản lý macro
    # ======================================================================================
    def _load_macros(self, select_id: str | None = None) -> None:
        macros = self.store.load_all()
        self.macro_list.set_macros(macros, select_id=None)
        target = select_id if select_id in self.store.macros else (macros[0].id if macros else None)
        if target:
            self.macro_list.select(target)
        else:
            self._show_macro(None)

    def _refresh_list(self, select_id: str | None) -> None:
        self.macro_list.set_macros(self.store.sorted(), select_id=None)
        if select_id:
            self.macro_list.select(select_id)
        else:
            self._show_macro(None)

    def _show_macro(self, macro: Macro | None) -> None:
        self.current = macro
        ep = self.event_panel
        if macro is None:
            ep.model.set_events([])
            ep.name_edit.setText("")
            ep.meta.setText("")
            ep.empty_title.setText("Chưa chọn macro")
        else:
            ep.model.set_events(macro.events)
            ep.name_edit.setText(macro.name)
            ep.name_edit.setCursorPosition(0)
            try:
                created = datetime.fromisoformat(macro.created).strftime("%d/%m/%Y %H:%M")
            except ValueError:
                created = macro.created
            apps = macro.apps
            app_info = f"Ứng dụng: {', '.join(apps)}   •   " if apps else ""
            ep.meta.setText(f"{app_info}Tạo lúc {created}")
            ep.empty_title.setText("Chưa có thao tác nào")
            self.settings["last_macro"] = macro.id
        self._apply_state()

    def _on_macro_selected(self, macro_id: str) -> None:
        if self.state != "idle":
            return
        self._flush_save()
        macro = self.store.macros.get(macro_id)
        if macro is not self.current:
            self._show_macro(macro)

    def _flush_save(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_current(silent=True)

    def _save_current(self, silent: bool) -> bool:
        if not self.current:
            return False
        if not silent:
            name = self.event_panel.name_edit.text().strip()
            if name and name != self.current.name:
                self.current.name = name
        try:
            self.store.save(self.current)
        except StorageError as exc:
            self.toast_msg(str(exc), "error", 8000)
            return False
        self.macro_list.update_macro(self.current)
        if not silent:
            self.toast_msg(f"Đã lưu macro “{self.current.name}”. Đổi tên trực tiếp ở ô tiêu đề phía trên bảng.",
                           "success")
        return True

    def _on_events_edited(self) -> None:
        if not self.current or self.state != "idle":
            return
        self.current.touch()
        self.macro_list.update_macro(self.current)
        self._update_stats()
        self._apply_state()
        self._save_timer.start()  # lưu tự động sau 0,6 giây

    def _on_name_changed(self, name: str) -> None:
        if not self.current or self.state != "idle":
            return
        if not name:
            self.event_panel.name_edit.setText(self.current.name)
            self.toast_msg("Tên macro không được để trống.", "warning")
            return
        if name != self.current.name:
            self.current.name = name
            self.current.touch()
            if self._save_current(silent=True):
                self.toast_msg(f"Đã đổi tên thành “{name}”.", "success", 2500)

    def _focus_rename(self, macro_id: str) -> None:
        if self.current and self.current.id == macro_id:
            self.event_panel.name_edit.setFocus()
            self.event_panel.name_edit.selectAll()

    def new_macro(self) -> None:
        if self.state != "idle":
            return
        self._flush_save()
        macro = Macro(name=self.store.unique_name("Macro mới"))
        try:
            self.store.save(macro)
        except StorageError as exc:
            self.toast_msg(str(exc), "error", 8000)
            return
        self._refresh_list(macro.id)
        self._focus_rename(macro.id)
        self.toast_msg(f"Đã tạo macro mới. Đặt tên rồi nhấn Ghi ({self._hk('record')}) để ghi thao tác vào macro này.")

    def duplicate_macro(self, macro_id: str) -> None:
        macro = self.store.macros.get(macro_id)
        if not macro or self.state != "idle":
            return
        self._flush_save()
        try:
            clone = self.store.duplicate(macro)
        except StorageError as exc:
            self.toast_msg(str(exc), "error", 8000)
            return
        self._refresh_list(clone.id)
        self.toast_msg(f"Đã nhân bản thành “{clone.name}”.", "success")

    def delete_macro(self, macro_id: str) -> None:
        macro = self.store.macros.get(macro_id)
        if not macro or self.state != "idle":
            return
        if not self._confirm("Xóa macro", f"Xóa macro “{macro.name}” ({macro.count} thao tác)?\n"
                             "Không thể hoàn tác thao tác này.", "Xóa macro"):
            return
        self._save_timer.stop()
        try:
            self.store.delete(macro_id)
        except StorageError as exc:
            self.toast_msg(str(exc), "error", 8000)
            return
        remaining = self.store.sorted()
        self.current = None
        self._refresh_list(remaining[0].id if remaining else None)
        self._apply_hotkeys_from_settings()
        self.toast_msg(f"Đã xóa macro “{macro.name}”.", "success")

    def export_macro(self, macro_id: str) -> None:
        macro = self.store.macros.get(macro_id)
        if not macro:
            return
        self._flush_save()
        safe = "".join(c for c in macro.name if c not in '\\/:*?"<>|').strip() or "macro"
        path, _ = QFileDialog.getSaveFileName(self, "Xuất macro", str(Path.home() / "Documents" / f"{safe}.json"),
                                              "Macro Panda Macro (*.json)")
        if not path:
            return
        try:
            self.store.export(macro, path)
        except StorageError as exc:
            self.toast_msg(str(exc), "error", 8000)
            return
        self.toast_msg(f"Đã xuất macro ra {path}", "success")

    def import_macros(self) -> None:
        if self.state != "idle":
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Nhập macro", str(Path.home() / "Documents"),
                                                "Macro Panda Macro (*.json);;Tất cả file (*.*)")
        if not paths:
            return
        ok, errors, last = 0, [], None
        for p in paths:
            try:
                last = self.store.import_file(p)
                ok += 1
            except (MacroFormatError, StorageError) as exc:
                errors.append(f"• {Path(p).name}: {exc}")
        if last:
            self._refresh_list(last.id)
            self._apply_hotkeys_from_settings()
        if errors:
            self._message(QMessageBox.Warning, "Nhập macro",
                          f"Đã nhập {ok} macro. Không nhập được {len(errors)} file:\n\n" + "\n".join(errors[:10]) +
                          "\n\nHãy chọn file .json được xuất từ Panda Macro.", [("Đã hiểu", QMessageBox.AcceptRole)])
        elif ok:
            self.toast_msg(f"Đã nhập {ok} macro.", "success")

    def _clear_events(self) -> None:
        if not self.current or not self.current.events:
            return
        if self._confirm("Xóa toàn bộ thao tác",
                         f"Xóa toàn bộ {self.current.count} thao tác của “{self.current.name}”?", "Xóa toàn bộ"):
            self.event_panel.model.clear_all()

    def _set_delay_dialog(self, rows: list[int]) -> None:
        if not rows or not self.current:
            return
        first = float(self.current.events[rows[0]].get("d", 0))
        value, ok = QInputDialog.getDouble(self, "Đổi thời gian chờ",
                                           f"Thời gian chờ trước thao tác (mili giây) cho {len(rows)} dòng đang chọn:",
                                           first, 0, 86_400_000, 0)
        if ok:
            self.event_panel.model.set_delay_rows(rows, value)

    def _step_choices(self) -> list[tuple[int, str]]:
        """Danh sách (số bước 1-based, mô tả ngắn) của macro đang chọn để gợi ý khi nhảy bước."""
        rows = self.event_panel.model._rows
        out: list[tuple[int, str]] = []
        for idx, r in enumerate(rows):
            desc = f"{r[3]} — {r[4]}" if r[4] else r[3]
            if len(desc) > 54:
                desc = desc[:51] + "…"
            out.append((idx + 1, desc))
        return out

    def _macro_choices(self) -> list[tuple[str, str]]:
        """Danh sách macro khác trong thư viện để chạy khi rẽ nhánh."""
        cur_id = self.current.id if self.current else ""
        return [
            (m.id, f"{m.name} ({m.count} bước)")
            for m in self.store.sorted()
            if m.id != cur_id
        ]

    def _add_image_action(self, wait_preset: bool = False) -> None:
        if self.state != "idle" or not self.current:
            return
        dlg = ImageActionDialog(event=None, main_window=self, wait_preset=wait_preset,
                                step_choices=self._step_choices(), macro_choices=self._macro_choices(), parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            ev = dlg.result_event()
            rows = self.event_panel.selected_rows()
            pos = rows[-1] + 1 if rows else len(self.event_panel.model.events)
            row = self.event_panel.model.insert_event(pos, ev)
            self.event_panel.select_source_rows([row])
            msg = "Đã thêm bước chờ hình ảnh xuất hiện." if wait_preset else "Đã thêm thao tác tìm hình ảnh."
            self.toast_msg(msg, "success", 2500)

    def _edit_image_action(self, row: int) -> None:
        if self.state != "idle" or not self.current:
            return
        if not (0 <= row < len(self.current.events)) or self.current.events[row]["t"] != "img":
            return
        dlg = ImageActionDialog(event=self.current.events[row], main_window=self,
                                step_choices=self._step_choices(), macro_choices=self._macro_choices(), parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.event_panel.model.update_event(row, dlg.result_event())
            self.event_panel.select_source_rows([row])
            self.toast_msg("Đã cập nhật thao tác tìm hình ảnh.", "success", 2500)

    def _add_goto_action(self) -> None:
        if self.state != "idle" or not self.current:
            return
        dlg = GotoActionDialog(event=None, step_choices=self._step_choices(),
                               macro_choices=self._macro_choices(), parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            rows = self.event_panel.selected_rows()
            pos = rows[-1] + 1 if rows else len(self.event_panel.model.events)
            row = self.event_panel.model.insert_event(pos, dlg.result_event())
            self.event_panel.select_source_rows([row])
            self.toast_msg("Đã thêm bước chuyển / rẽ nhánh.", "success", 2500)

    def _edit_goto_action(self, row: int) -> None:
        if self.state != "idle" or not self.current:
            return
        if not (0 <= row < len(self.current.events)) or self.current.events[row]["t"] != "goto":
            return
        dlg = GotoActionDialog(event=self.current.events[row], step_choices=self._step_choices(),
                               macro_choices=self._macro_choices(), parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.event_panel.model.update_event(row, dlg.result_event())
            self.event_panel.select_source_rows([row])
            self.toast_msg("Đã cập nhật bước chuyển / rẽ nhánh.", "success", 2500)

    def _pick_coord_action(self, row: int) -> None:
        if self.state != "idle" or not self.current:
            return
        if 0 <= row < len(self.current.events) and "x" in self.current.events[row]:
            ev = self.current.events[row]
            # Kiểm tra dòng kế tiếp có phải là bước Thả chuột ghép cặp không
            pair_row = -1
            if ev["t"] == "md" and row + 1 < len(self.current.events):
                nxt = self.current.events[row + 1]
                if nxt["t"] == "mu" and nxt.get("b") == ev.get("b") and nxt.get("x") == ev.get("x") and nxt.get("y") == ev.get("y"):
                    pair_row = row + 1
            dlg = CoordDialog(ev["x"], ev["y"], edit_mode=True, has_pair=(pair_row >= 0),
                              main_window=self, parent=self)
            if dlg.exec() == dlg.DialogCode.Accepted:
                nx, ny = dlg.coords()
                rows = [row, pair_row] if (pair_row >= 0 and dlg.update_pair()) else [row]
                self.event_panel.model.set_coords(rows, nx, ny)
                self.event_panel.select_source_rows(rows)
                self.toast_msg(f"Đã cập nhật tọa độ thành ({nx}, {ny}).", "success", 2500)
        else:
            cx, cy = w.cursor_pos()
            dlg = CoordDialog(cx, cy, edit_mode=False, main_window=self, parent=self)
            if dlg.exec() == dlg.DialogCode.Accepted:
                new_events = dlg.build_events()
                rows = self.event_panel.selected_rows()
                pos = rows[-1] + 1 if rows else len(self.event_panel.model.events)
                inserted = self.event_panel.model.insert_events(pos, new_events)
                self.event_panel.select_source_rows(inserted)
                self.toast_msg(f"Đã thêm thao tác tại tọa độ ({dlg.coords()[0]}, {dlg.coords()[1]}).", "success", 2500)

    def _add_text_action(self) -> None:
        if self.state != "idle" or not self.current:
            return
        dlg = TextActionDialog(event=None, parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            rows = self.event_panel.selected_rows()
            pos = rows[-1] + 1 if rows else len(self.event_panel.model.events)
            row = self.event_panel.model.insert_event(pos, dlg.result_event())
            self.event_panel.select_source_rows([row])
            self.toast_msg("Đã thêm thao tác gõ văn bản.", "success", 2500)

    def _edit_text_action(self, row: int) -> None:
        if self.state != "idle" or not self.current:
            return
        if not (0 <= row < len(self.current.events)) or self.current.events[row]["t"] != "text":
            return
        dlg = TextActionDialog(event=self.current.events[row], parent=self)
        if dlg.exec() == dlg.DialogCode.Accepted:
            self.event_panel.model.update_event(row, dlg.result_event())
            self.event_panel.select_source_rows([row])
            self.toast_msg("Đã cập nhật nội dung văn bản.", "success", 2500)

    def _clean_mouse_moves(self) -> None:
        if self.state != "idle" or not self.current:
            return
        count = sum(1 for ev in self.current.events if ev.get("t") == "move")
        if count == 0:
            self.toast_msg("Macro này không có thao tác di chuyển chuột thừa.", "info")
            return
        if not self._confirm("Dọn di chuyển chuột thừa",
                             f"Xóa {count:,} bước Di chuyển chuột thừa của “{self.current.name}”?\n"
                             "Thời gian chờ sẽ được cộng dồn để giữ nguyên nhịp thao tác.".replace(",", "."),
                             "Dọn gọn"):
            return
        removed = self.event_panel.model.clean_mouse_moves()
        if removed:
            self.toast_msg(f"Đã dọn gọn {removed:,} bước di chuyển chuột thừa.".replace(",", "."), "success", 3500)

    def _on_options_changed(self, *_):
        s = self.settings
        s["repeat_mode"] = self.combo_repeat.currentData()
        s["repeat_count"] = self.spin_count.value()
        s["play_speed"] = float(self.seg_speed.value() or 1.0)
        s["start_delay"] = self.spin_delay.value()
        s["follow_target_app"] = self.chk_follow_app.isChecked()
        self.spin_count.setEnabled(self.state == "idle" and s["repeat_mode"] == "count")
        self._last_loop_summary = ""
        self._update_loop_label()
        s.save()

    # ======================================================================================
    # Ghi thao tác
    # ======================================================================================
    def start_recording(self, ask_target: bool = True) -> None:
        if self.state == "rec_paused":
            self.toggle_pause()
            return
        if self.state != "idle":
            return
        self._flush_save()

        target_macro: Macro | None = None
        insert_at: int | None = None
        new_name = default_macro_name()
        if ask_target:
            macros = self.store.sorted()
            sel = self.event_panel.selected_rows()
            sel_row = sel[-1] if sel else None
            dlg = RecordTargetDialog(macros, current=self.current, selected_row=sel_row, parent=self)
            if not self.isVisible() or self.isMinimized():
                dlg.setParent(None)
                dlg.setWindowFlag(Qt.WindowStaysOnTopHint, True)
            if dlg.exec() != dlg.DialogCode.Accepted:
                return
            mode, val, insert_at = dlg.selection()
            if mode == "append" and val:
                target_macro = self.store.macros.get(val)
            else:
                new_name = val or new_name
        elif self.current is not None and not self.current.events:
            target_macro = self.current

        self._begin_recording(target_macro=target_macro, insert_at=insert_at, new_name=new_name)

    def _begin_recording(self, target_macro: Macro | None = None, insert_at: int | None = None,
                         new_name: str = "") -> None:
        s = self.settings
        self.recorder.configure(
            record_moves=bool(s["record_mouse_move"]), move_interval_ms=float(s["move_interval_ms"]),
            skip_password_fields=bool(s["skip_password_fields"]), ignore_own_window=bool(s["ignore_own_window"]),
            record_injected=not bool(s["ignore_injected_input"]), hotkeys=self._all_hotkey_combos())
        try:
            self.recorder.start()
        except HookError as exc:
            self._error_box("Không thể ghi thao tác",
                            f"Windows không cho phép Panda Macro theo dõi chuột và bàn phím.\nChi tiết: {exc}\n\n"
                            "Cách khắc phục:\n"
                            "• Tắt tạm phần mềm chặn bàn phím/chuột (một số phần mềm diệt virus, phần mềm thi).\n"
                            "• Đóng rồi mở lại Panda Macro, hoặc chạy bằng 'Run as administrator'.")
            return
        self._rec_target = target_macro
        self._rec_insert_at = insert_at
        self._rec_new_name = new_name or default_macro_name()
        if target_macro is not None:
            self._live_events = [dict(e) for e in target_macro.events]
            self._rec_base_count = len(self._live_events)
            self.event_panel.name_edit.setText(target_macro.name)
            self.event_panel.meta.setText(f"Đang quay tiếp ({self._rec_base_count} thao tác có sẵn)…")
        else:
            self._live_events = []
            self._rec_base_count = 0
            self.event_panel.name_edit.setText(self._rec_new_name)
            self.event_panel.meta.setText("Đang ghi…")
        self.event_panel.model.set_events(self._live_events)
        if self._live_events:
            self.event_panel.table.scrollToBottom()
        self.state = "recording"
        self._apply_state()
        self._update_stats(self._rec_base_count, 0)
        self._rec_timer.start()
        tip = f"Quay tiếp vào “{target_macro.name}”. " if target_macro else ""
        self.notify("Panda Macro đang ghi", f"{tip}Nhấn {self._hk('stop_record')} để dừng, {self._hk('pause')} để tạm dừng.")
        if s["minimize_on_action"]:
            self._minimized_for_action = True
            self.showMinimized()

    def _poll_recording(self) -> None:
        if self.state not in RECORDING_STATES:
            return
        recorded_shown = len(self._live_events) - self._rec_base_count
        new = self.recorder.events_since(recorded_shown)
        if new:
            table = self.event_panel.table
            bar = table.verticalScrollBar()
            at_bottom = bar.value() >= bar.maximum() - 40
            self.event_panel.model.append_live(new)
            if at_bottom:
                table.scrollToBottom()
        total_ev = self._rec_base_count + self.recorder.count()
        self._update_stats(total_ev, self.recorder.elapsed() * 1000)
        if self.state == "recording":
            self._sync_mini_bar(f"Đang ghi • {total_ev:,} bước".replace(",", "."))

    def finish_recording(self, save: bool = True) -> Macro | None:
        if self.state not in RECORDING_STATES:
            return None
        self._rec_timer.stop()
        events = self.recorder.stop()
        suppressed = self.recorder.suppressed_password_keys
        rec_target = self._rec_target
        rec_insert_at = self._rec_insert_at
        rec_new_name = self._rec_new_name
        self._rec_target = None
        self._rec_insert_at = None
        self._rec_base_count = 0
        self.state = "idle"
        self._restore_after_action()
        if not save:
            self._show_macro(self.current)
            return None
        if not events:
            self._show_macro(self.current)
            st = self.recorder.stats
            if st["raw"] == 0:
                msg = ("Không nhận được thao tác chuột/bàn phím nào từ Windows. "
                       "Nếu ứng dụng bạn đang thao tác chạy quyền Quản trị (Administrator), "
                       "hãy đóng rồi mở lại Panda Macro bằng ‘Run as administrator’.")
            elif st["ignored_injected"] > 0:
                msg = ("Các thao tác bị bỏ qua vì có cờ giả lập (AnyDesk/UltraViewer/Remote). "
                       "Hãy tắt mục ‘Bỏ qua thao tác giả lập từ phần mềm khác’ trong Cài đặt › Ghi và phát.")
            elif st["dropped_trailing_moves"] > 0:
                msg = "Chỉ ghi nhận di chuyển chuột, chưa có thao tác nhấp chuột hay nhấn phím nào."
            elif st["ignored_own"] > 0:
                msg = ("Các thao tác vừa rồi đều nằm trên cửa sổ Panda Macro. "
                       "Hãy chuyển sang cửa sổ ứng dụng khác rồi thao tác.")
            else:
                msg = "Chưa ghi được thao tác nào."
            self.toast_msg(msg, "warning", 8000)
            return None

        added_rows: list[int] = []
        if rec_target is not None:
            target = rec_target
            had_existing = bool(target.events)
            pos = len(target.events) if rec_insert_at is None else max(0, min(rec_insert_at, len(target.events)))
            if had_existing and events[0].get("d", 0) == 0:
                events[0]["d"] = 300.0
            target.events[pos:pos] = events
            added_rows = list(range(pos, pos + len(events)))
        else:
            target = Macro(name=self.store.unique_name(rec_new_name or default_macro_name()), events=events)
        target.screen = list(w.virtual_screen())
        target.touch()
        try:
            self.store.save(target)
        except StorageError as exc:
            self.store.macros[target.id] = target  # vẫn giữ trong bộ nhớ để người dùng thử lưu lại
            self.toast_msg(str(exc), "error", 9000)
        self.current = None
        self._refresh_list(target.id)
        if added_rows:
            self.event_panel.select_source_rows(added_rows)
        if rec_target is not None:
            msg = f"Đã quay thêm {len(events):,} thao tác vào “{target.name}” (tổng {target.count:,}).".replace(",", ".")
        else:
            msg = f"Đã ghi {len(events):,} thao tác và lưu thành “{target.name}”.".replace(",", ".")
        if suppressed:
            msg += f" Đã bỏ qua {suppressed} phím gõ trong ô mật khẩu."
        self.toast_msg(msg, "success", 5000)
        return target

    # ======================================================================================
    # Phát lại
    # ======================================================================================
    def start_playback(self, from_hotkey: bool = False, start_index: int = 0) -> None:
        if self.state == "play_paused":
            self.toggle_pause()
            return
        if self.state != "idle":
            return
        m = self.current
        if not m or not any(e["t"] != "wait" for e in m.events):
            self.toast_msg("Macro không có dữ liệu để phát. Hãy chọn một macro ở danh sách bên trái "
                           f"hoặc ghi macro mới bằng nút Ghi ({self._hk('record')}).", "warning", 6000)
            return
        self._flush_save()
        play_events = m.events
        valid_start = start_index if 0 < start_index < len(m.events) else 0
        transform = None
        cur = list(w.virtual_screen())
        if m.screen != cur and m.screen[2] > 0 and m.screen[3] > 0:
            scale = True
            if not from_hotkey:
                idx, _ = self._message(
                    QMessageBox.Warning, "Độ phân giải màn hình đã thay đổi",
                    f"Macro được ghi ở màn hình {m.screen[2]}×{m.screen[3]}, hiện tại là {cur[2]}×{cur[3]}.\n"
                    "Co giãn tọa độ giúp chuột nhấp đúng vị trí tương ứng nếu bố cục cửa sổ giữ nguyên tỉ lệ.",
                    [("Co giãn theo màn hình mới", QMessageBox.AcceptRole),
                     ("Giữ nguyên tọa độ", QMessageBox.AcceptRole), ("Hủy", QMessageBox.RejectRole)])
                if idx in (-1, 2):
                    return
                scale = idx == 0
            else:
                self.toast_msg("Độ phân giải đã thay đổi so với lúc ghi, tọa độ được co giãn tự động.", "warning")
            if scale:
                transform = (cur[2] / m.screen[2], cur[3] / m.screen[3], m.screen[0], m.screen[1], cur[0], cur[1])
        if self.settings["confirm_before_play"] and not from_hotkey:
            idx, dont_ask = self._message(
                QMessageBox.Warning, "Phát lại macro",
                f"Panda Macro sẽ tự điều khiển chuột và bàn phím để phát “{m.name}”.\n\n"
                f"Dừng ngay bằng {self._hk('stop_play')} hoặc phím Esc. Đừng dùng chuột trong lúc phát.",
                [("Phát lại", QMessageBox.AcceptRole), ("Hủy", QMessageBox.RejectRole)],
                checkbox="Không hỏi lại lần sau")
            if idx != 0:
                return
            if dont_ask:
                self.settings["confirm_before_play"] = False
                self.settings.save()
        s = self.settings
        mode = s["repeat_mode"]
        repeat = 1 if mode == "once" else 0 if mode == "infinite" else int(s["repeat_count"])
        delay = int(s["start_delay"])
        opts = PlaybackOptions(speed=float(s["play_speed"]), repeat=repeat, start_delay=delay,
                               esc_emergency=bool(s["esc_emergency"]), transform=transform,
                               follow_app=bool(s["follow_target_app"]), start_index=valid_start)
        self._play_repeat = repeat
        self._play_loop = 0
        self._last_loop_summary = ""
        macros_map = {mid: (mc.name, [dict(e) for e in mc.events]) for mid, mc in self.store.macros.items()}
        player = Player(play_events, opts, self, macros_map=macros_map)
        player.countdown.connect(self._on_countdown)
        player.loop_changed.connect(self._on_loop_changed)
        player.progress.connect(self._on_progress)
        player.paused_changed.connect(self._on_play_paused)
        player.status_message.connect(self._on_play_status)
        player.warning.connect(lambda msg: self.toast_msg(msg, "warning", 7000))
        player.failed.connect(self._on_play_failed)
        player.finished_play.connect(self._on_play_finished)
        self.player = player
        self.state = "countdown" if delay else "playing"
        self.progress.setValue(0)
        self.progress_label.setText("0%")
        self._update_loop_label()
        self._apply_state()
        if delay:
            self.status_text.setText(f"Bắt đầu phát sau {delay} giây…")
        else:
            self.status_text.setText("Đang phát lại")
        self._sync_mini_bar()
        self.event_panel.model.set_playing_row(-1)
        player.start()
        self.notify("Panda Macro bắt đầu phát", f"“{m.name}”. Nhấn {self._hk('stop_play')} hoặc Esc để dừng.")
        if s["minimize_on_action"]:
            self._minimized_for_action = True
            self.showMinimized()

    def _on_countdown(self, sec: int) -> None:
        if sec > 0:
            self.status_text.setText(f"Bắt đầu phát sau {sec} giây… (Esc để hủy)")
            self._sync_mini_bar(f"Phát sau {sec} giây…")
        elif self.state == "countdown":
            self.state = "playing"
            self._apply_state()
            self.status_text.setText("Đang phát lại")
            self._sync_mini_bar()

    def _on_loop_changed(self, loop: int, repeat_total: int) -> None:
        self._play_loop = loop
        self._play_repeat = repeat_total
        self._update_loop_label()
        if self.state == "playing":
            if repeat_total == 1:
                text = "Đang phát lại (lần 1/1)"
            elif repeat_total == 0:
                text = f"Đang phát liên tục – lần {loop}"
            else:
                text = f"Đang phát lại – lần {loop}/{repeat_total}"
            self.status_text.setText(text)
            self.tray.setToolTip(f"{APP_DISPLAY_NAME} – {text}")
            self._sync_mini_bar(text)

    def _on_progress(self, index: int, total: int, loop: int) -> None:
        if self.state not in PLAYING_STATES:
            return
        pct = index / total if total else 1.0
        target_val = int(pct * 1000)
        if abs(target_val - self.progress.value()) >= 8:
            self.progress.setValue(target_val)
        self.progress_label.setText(f"{int(pct * 100)}%")
        if loop != self._play_loop:
            self._on_loop_changed(loop, self._play_repeat)
        # Tô sáng dòng đang phát (giới hạn tần suất để UI mượt 60 FPS kể cả tốc độ 5x)
        if self.isVisible() and not self.isMinimized():
            import time as _time
            now = _time.perf_counter()
            if now - self._last_row_update >= 0.08 or index == total:
                self._last_row_update = now
                ep = self.event_panel
                ep.model.set_playing_row(index - 1)
                idx = ep.proxy.mapFromSource(ep.model.index(index - 1, 0))
                if idx.isValid():
                    ep.table.scrollTo(idx)

    def _on_play_paused(self, paused: bool) -> None:
        if self.state in PLAYING_STATES:
            self.state = "play_paused" if paused else "playing"
            self._apply_state()
            if not paused:
                self._on_loop_changed(self._play_loop or 1, self._play_repeat)

    def _on_play_status(self, text: str) -> None:
        if self.state == "playing":
            if text:
                self.status_text.setText(text)
                self._sync_mini_bar(text)
            else:
                self._on_loop_changed(self._play_loop or 1, self._play_repeat)

    def _on_play_failed(self, msg: str) -> None:
        self.show_window()
        self.toast_msg(msg, "error", 10000)

    def _on_play_finished(self, reason: str) -> None:
        player = self.player
        self.player = None
        completed = 0
        current = self._play_loop
        if player is not None:
            completed = player.completed_loops
            current = player.current_loop
            player.wait(2000)
            player.deleteLater()
        self.state = "idle"
        self.event_panel.model.set_playing_row(-1)
        self._restore_after_action()
        rep = self._play_repeat
        if completed > 0:
            self._last_loop_summary = f"Đã lặp {completed}/{rep}" if rep > 0 else f"Đã lặp {completed} lần"
        elif current > 0:
            self._last_loop_summary = f"Dừng ở lần {current}/{rep}" if rep > 0 else f"Dừng ở lần {current}"
        self._apply_state()
        if reason == "done":
            loop_txt = f" ({completed}/{rep} lần)" if rep > 1 else " (1 lần)"
            self.toast_msg(f"Đã phát xong macro{loop_txt}.", "success", 3500)
        elif reason == "stopped":
            detail = f" — đã lặp xong {completed} lần" if completed > 0 else ""
            self.toast_msg(f"Đã dừng phát lại{detail}.", "info", 3500)
        elif reason == "emergency":
            detail = f" (đã lặp xong {completed} lần)" if completed > 0 else ""
            self.toast_msg(f"Đã dừng khẩn cấp bằng phím Esc{detail}. Mọi phím và nút chuột đã được nhả.", "warning", 4500)

    # ======================================================================================
    # Điều khiển chung & phím tắt
    # ======================================================================================
    def toggle_pause(self) -> None:
        st = self.state
        if st == "recording":
            self.recorder.pause()
            self.state = "rec_paused"
        elif st == "rec_paused":
            self.recorder.resume()
            self.state = "recording"
        elif st in ("playing", "countdown") and self.player:
            self.player.pause()
            return
        elif st == "play_paused" and self.player:
            self.player.resume()
            return
        self._apply_state()

    def stop_any(self) -> None:
        if self.state in RECORDING_STATES:
            self.finish_recording()
        elif self.state in PLAYING_STATES and self.player:
            self.player.stop("stopped")

    def _on_hotkey(self, action: str) -> None:
        modal = QApplication.activeModalWidget() is not None
        if action == "record":
            if not modal:
                self.start_recording()
        elif action == "pause":
            self.toggle_pause()
        elif action == "stop_record":
            self.stop_any()
        elif action == "play":
            if not modal:
                self.start_playback(from_hotkey=True)
        elif action == "stop_play":
            self.stop_any()
        elif action.startswith("macro:"):
            if not modal and self.state == "idle":
                mid = action[6:]
                macro = self.store.macros.get(mid)
                if macro is not None:
                    self.macro_list.select(mid)
                    if self.current is not macro:
                        self._show_macro(macro)
                    self.start_playback(from_hotkey=True)

    def _all_hotkey_mapping(self) -> dict[str, tuple[int, int]]:
        mapping: dict[str, tuple[int, int]] = {a: self.settings.hotkey(a) for a in ACTIONS}
        for m in self.store.macros.values():
            hk = m.hotkey
            if isinstance(hk, list) and len(hk) == 2 and int(hk[1]) != 0:
                mapping[f"macro:{m.id}"] = (int(hk[0]), int(hk[1]))
        return mapping

    def _all_hotkey_combos(self) -> list[tuple[int, int]]:
        return list(self._all_hotkey_mapping().values())

    def _apply_hotkeys_from_settings(self) -> dict:
        return self.hotkeys.apply(self._all_hotkey_mapping())

    def _try_hotkeys(self, mapping: dict) -> dict:
        errors = self.hotkeys.apply(mapping)
        self.hotkeys.apply({})
        return errors

    def _assign_macro_hotkey(self, macro_id: str) -> None:
        macro = self.store.macros.get(macro_id)
        if not macro or self.state != "idle":
            return
        self.hotkeys.apply({})
        dlg = QDialog(self)
        dlg.setWindowTitle("Phím tắt riêng cho macro")
        dlg.setFixedWidth(400)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        lbl = QLabel(f"Gán phím tắt phát nhanh cho macro “{macro.name}”:")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        cur_m = int(macro.hotkey[0]) if len(macro.hotkey) == 2 else 0
        cur_v = int(macro.hotkey[1]) if len(macro.hotkey) == 2 else 0
        ed = HotkeyEdit(cur_m, cur_v, dlg)
        lay.addWidget(ed)
        hint = QLabel("Nhấn tổ hợp phím muốn gán (ví dụ: Ctrl+Alt+1). Nhấn Backspace để xóa phím tắt.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        err_lbl = QLabel("")
        err_lbl.setStyleSheet("color: #f87171; font-weight: 500;")
        err_lbl.setWordWrap(True)
        err_lbl.hide()
        lay.addWidget(err_lbl)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_clear = QPushButton("Xóa phím tắt")
        btn_cancel = QPushButton("Hủy")
        btn_ok = QPushButton("Lưu")
        btn_ok.setProperty("variant", "primary")
        row.addWidget(btn_clear)
        row.addWidget(btn_cancel)
        row.addWidget(btn_ok)
        lay.addLayout(row)

        def on_clear():
            ed.set_hotkey(0, 0)
            err_lbl.hide()

        def on_save():
            mods, vk = ed.mods, ed.vk
            if vk != 0:
                for a in ACTIONS:
                    if self.settings.hotkey(a) == (mods, vk):
                        err_lbl.setText(f"Phím {hotkey_text(mods, vk)} đang dùng cho lệnh “{ACTION_LABELS[a]}”.")
                        err_lbl.show()
                        return
                for other in self.store.macros.values():
                    if other.id != macro.id and tuple(other.hotkey) == (mods, vk):
                        err_lbl.setText(f"Phím {hotkey_text(mods, vk)} đang gán cho macro “{other.name}”.")
                        err_lbl.show()
                        return
                reg_err = self._try_hotkeys({"_check": (mods, vk)})
                if reg_err:
                    err_lbl.setText(f"Windows không đăng ký được phím {hotkey_text(mods, vk)} (đang bị ứng dụng khác dùng).")
                    err_lbl.show()
                    return
            dlg.accept()

        btn_clear.clicked.connect(on_clear)
        btn_cancel.clicked.connect(dlg.reject)
        btn_ok.clicked.connect(on_save)
        accepted = dlg.exec() == QDialog.Accepted
        if accepted:
            macro.hotkey = [ed.mods, ed.vk]
            macro.touch()
            try:
                self.store.save(macro)
            except StorageError as exc:
                self.toast_msg(str(exc), "error", 8000)
            self.macro_list.update_macro(macro)
            if ed.vk:
                self.toast_msg(f"Đã gán phím {hotkey_text(ed.mods, ed.vk)} cho “{macro.name}”.", "success", 3000)
            else:
                self.toast_msg(f"Đã xóa phím tắt riêng của “{macro.name}”.", "info", 2500)
        errors = self._apply_hotkeys_from_settings()
        if errors:
            self._report_hotkey_errors(errors)

    def open_settings(self) -> None:
        if self.state != "idle":
            self.toast_msg("Hãy dừng ghi hoặc phát lại trước khi mở Cài đặt.", "warning")
            return
        self.hotkeys.apply({})  # tạm bỏ phím tắt để có thể gán lại chính các phím này
        dlg = SettingsDialog(self.settings, self._try_hotkeys, self)
        accepted = dlg.exec()
        errors = self._apply_hotkeys_from_settings()
        if accepted:
            self.apply_theme()
            self._update_hotkey_labels()
            self._apply_state()
            self.toast_msg("Đã lưu cài đặt.", "success", 2200)
        if errors:
            self._report_hotkey_errors(errors)

    def _report_hotkey_errors(self, errors: dict) -> None:
        parts = []
        for a in errors:
            if a in ACTION_LABELS:
                parts.append(f"{self._hk(a)} ({ACTION_LABELS[a]})")
            elif a.startswith("macro:"):
                m = self.store.macros.get(a[6:])
                if m:
                    parts.append(f"{hotkey_text(*m.hotkey)} (Macro “{m.name}”)")
        if not parts:
            return
        names = ", ".join(parts)
        self.toast_msg(f"Không đăng ký được phím tắt {names} vì đang bị ứng dụng khác sử dụng. "
                       "Mở Cài đặt › Phím tắt hoặc đổi phím tắt riêng của macro.", "error", 9000)

    def _startup_checks(self) -> None:
        errors = self._apply_hotkeys_from_settings()
        if errors:
            self._report_hotkey_errors(errors)
        if self.store.load_errors:
            n = len(self.store.load_errors)
            self.toast_msg(f"Có {n} file macro bị lỗi nên đã bỏ qua: {self.store.load_errors[0]}"
                           + (" …" if n > 1 else ""), "warning", 8000)
        if self.settings.load_error:
            self.toast_msg(self.settings.load_error, "warning", 6000)
        if self.settings["auto_check_update"]:
            QTimer.singleShot(2500, self._check_update_silent)

    def _check_update_silent(self) -> None:
        src = str(self.settings["update_source"] or "").strip() or DEFAULT_UPDATE_REPO
        if not src or self._quitting:
            return
        checker = UpdateChecker(src, self)
        checker.checked.connect(self._on_silent_update_checked)
        self._update_checker = checker
        checker.start()

    def _on_silent_update_checked(self, has_update: bool, info: ReleaseInfo) -> None:
        if has_update:
            self._available_release = info
            self.titlebar.set_update_available(info.version)
            self.toast_msg(f"Đã có Panda Macro v{info.version}! Bấm nút Cập nhật trên thanh tiêu đề để nâng cấp.",
                           "info", 6500)
        else:
            self._available_release = None
            self.titlebar.set_update_available(None)

    def open_update_dialog(self) -> None:
        if self.state != "idle":
            self.toast_msg("Hãy dừng ghi hoặc phát lại trước khi kiểm tra cập nhật.", "warning")
            return
        dlg = UpdateDialog(self.settings, cached_release=self._available_release, parent=self)
        dlg.exec()
        if getattr(dlg, "restart_pending", False):
            self._restart_for_update()
            return
        if dlg._release is not None and is_newer(dlg._release.version, APP_VERSION):
            self._available_release = dlg._release
            self.titlebar.set_update_available(dlg._release.version)
        elif dlg._release is not None:
            self._available_release = None
            self.titlebar.set_update_available(None)

    def _restart_for_update(self) -> None:
        self.shutdown()
        QApplication.instance().quit()
        # Hẹn giờ thoát dứt khoát nếu còn luồng nền níu tiến trình, để script cập nhật thay thế EXE ngay.
        t = threading.Timer(0.8, lambda: os._exit(0))
        t.daemon = True
        t.start()

    def _on_screen_changed(self, *_):
        if self.state in PLAYING_STATES:
            self.toast_msg("Độ phân giải màn hình vừa thay đổi trong lúc phát. Tọa độ có thể lệch, "
                           f"nhấn {self._hk('stop_play')} để dừng nếu cần.", "warning", 7000)

    # ======================================================================================
    # Cửa sổ, khay hệ thống, thoát
    # ======================================================================================
    def show_window(self) -> None:
        if self.isMinimized() or not self.isVisible():
            self.showNormal() if not self.property("was_maximized") else self.showMaximized()
        self.raise_()
        self.activateWindow()

    def _restore_after_action(self) -> None:
        if self._minimized_for_action:
            self._minimized_for_action = False
            self.show_window()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == e.Type.WindowStateChange:
            maxed = self.isMaximized()
            self.titlebar.sync_max_icon()
            self.root.setProperty("maximized", maxed)
            self.root.style().unpolish(self.root)
            self.root.style().polish(self.root)
            for g in self._grips:
                g.setVisible(not maxed)
            if not self.isMinimized():
                self.setProperty("was_maximized", maxed)
            if self.isMinimized() and self.settings["minimize_to_tray"] and self.tray.isVisible():
                QTimer.singleShot(0, self.hide)
                if not self._tray_hint_shown and self.state == "idle":
                    self._tray_hint_shown = True
                    self.notify("Panda Macro vẫn đang chạy", "Ứng dụng đã thu nhỏ xuống khay hệ thống. "
                                "Phím tắt vẫn hoạt động.", force=True)

    def _restore_geometry(self) -> None:
        geo = self.settings["window"]
        if isinstance(geo, list) and len(geo) == 5:
            rect = QRect(*[int(v) for v in geo[:4]])
            if any(s.availableGeometry().intersects(rect) for s in QGuiApplication.screens()):
                self.setGeometry(rect)
            if geo[4]:
                self.setProperty("was_maximized", True)
                QTimer.singleShot(0, self.showMaximized)

    def _save_geometry(self) -> None:
        g = self.normalGeometry() if self.isMaximized() else self.geometry()
        self.settings["window"] = [g.x(), g.y(), g.width(), g.height(), bool(self.isMaximized())]

    def quit_app(self) -> None:
        self.show_window() if self.state != "idle" else None
        self.close()

    def closeEvent(self, e):
        if self.state in RECORDING_STATES:
            self.show_window()
            idx, _ = self._message(QMessageBox.Warning, "Đang ghi thao tác",
                                   "Panda Macro đang ghi thao tác. Bạn muốn làm gì với bản ghi này?",
                                   [("Dừng, lưu và thoát", QMessageBox.AcceptRole),
                                    ("Thoát không lưu", QMessageBox.DestructiveRole),
                                    ("Tiếp tục ghi", QMessageBox.RejectRole)])
            if idx in (-1, 2):
                e.ignore()
                return
            self.finish_recording(save=(idx == 0))
        elif self.state in PLAYING_STATES:
            if self.player:
                self.player.pause()
            self.show_window()
            if not self._confirm("Đang phát macro", "Macro đang được phát. Dừng phát và thoát Panda Macro?",
                                 "Dừng và thoát"):
                if self.player:
                    self.player.resume()
                e.ignore()
                return
        self.shutdown()
        e.accept()
        QApplication.instance().quit()

    def shutdown(self) -> None:
        """Giải phóng toàn bộ tài nguyên: dừng phát, gỡ hook, nhả phím, lưu dữ liệu."""
        if self._quitting:
            return
        self._quitting = True
        if self.player is not None:
            self.player.stop("stopped")
            self.player.wait(3000)
        if self.recorder.is_recording:
            self.recorder.stop()
        self._rec_timer.stop()
        self._flush_save()
        self.hotkeys.stop()
        self._save_geometry()
        self.settings.save()
        self.mini_bar.hide()
        self.mini_bar.close()
        self.tray.hide()

    def emergency_stop(self) -> None:
        """Gọi khi có lỗi không lường trước: dừng mọi thứ, nhả phím/chuột."""
        try:
            if self.player is not None:
                self.player.stop("error")
            if self.recorder.is_recording:
                self._rec_timer.stop()
                self.recorder.stop()
                self.state = "idle"
                self._show_macro(self.current)
            self.mini_bar.hide()
        except Exception:
            pass
