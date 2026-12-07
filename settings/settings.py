"""Cài đặt ứng dụng, lưu tại %APPDATA%\\VietMacro\\settings.json."""
from __future__ import annotations

import copy
import json
import os

from shortcuts.hotkeys import DEFAULT_HOTKEYS
from utils.paths import data_dir

DEFAULTS: dict = {
    "theme": "light",
    "minimize_to_tray": True,
    "notifications": True,
    "confirm_before_play": True,
    "minimize_on_action": False,
    "record_mouse_move": True,
    "move_interval_ms": 8,
    "skip_password_fields": True,
    "ignore_own_window": True,
    "ignore_injected_input": False,
    "esc_emergency": True,
    "play_speed": 1.0,
    "repeat_mode": "once",   # once | count | infinite
    "repeat_count": 3,
    "start_delay": 3,
    "follow_target_app": True,
    "hide_mouse_moves": False,
    "floating_bar": True,
    "update_source": "thuatnguyen13201/PandaMacro",
    "auto_check_update": True,
    "hotkeys": DEFAULT_HOTKEYS,
    "last_macro": "",
    "window": None,
}


class Settings:
    def __init__(self) -> None:
        self.path = data_dir() / "settings.json"
        self.data = copy.deepcopy(DEFAULTS)
        self.load_error = ""
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(stored, dict):
                raise ValueError
        except (OSError, ValueError):
            self.load_error = "File cài đặt bị hỏng, Panda Macro đã dùng cài đặt mặc định."
            return
        for key, value in stored.items():
            if key in DEFAULTS:
                self.data[key] = value
        hk = copy.deepcopy(DEFAULT_HOTKEYS)
        if isinstance(stored.get("hotkeys"), dict):
            for action, combo in stored["hotkeys"].items():
                if action in hk and isinstance(combo, list) and len(combo) == 2:
                    hk[action] = [int(combo[0]), int(combo[1])]
        self.data["hotkeys"] = hk

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass  # không chặn người dùng vì lỗi lưu cài đặt

    def __getitem__(self, key: str):
        return self.data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key: str, value) -> None:
        self.data[key] = value

    def hotkey(self, action: str) -> tuple[int, int]:
        m, v = self.data["hotkeys"].get(action, (0, 0))
        return int(m), int(v)
