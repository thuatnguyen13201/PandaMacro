"""Đường dẫn dữ liệu và tài nguyên của ứng dụng."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "PandaMacro"
APP_DISPLAY_NAME = "Panda Macro"
APP_VERSION = "1.3.3"


def _migrate_legacy_data(new_dir: Path) -> None:
    """Tự động chuyển macro & cài đặt từ thư mục cũ (%APPDATA%\\VietMacro) nếu có."""
    legacy = new_dir.parent / "VietMacro"
    if not legacy.exists() or (new_dir / ".migrated").exists():
        return
    try:
        old_macros = legacy / "macros"
        new_macros = new_dir / "macros"
        if old_macros.exists():
            new_macros.mkdir(parents=True, exist_ok=True)
            for f in old_macros.glob("*.json"):
                dst = new_macros / f.name
                if not dst.exists():
                    shutil.copy2(f, dst)
        old_settings = legacy / "settings.json"
        new_settings = new_dir / "settings.json"
        if old_settings.exists() and not new_settings.exists():
            shutil.copy2(old_settings, new_settings)
        (new_dir / ".migrated").write_text("ok", encoding="utf-8")
    except OSError:
        pass


def data_dir() -> Path:
    """Thư mục dữ liệu riêng: %APPDATA%\\PandaMacro (chỉ lưu cục bộ)."""
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    _migrate_legacy_data(path)
    return path


def macros_dir() -> Path:
    path = data_dir() / "macros"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_path(relative: str) -> Path:
    """Tìm tài nguyên cả khi chạy từ mã nguồn lẫn khi đã đóng gói bằng PyInstaller."""
    base = getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent.parent
    return Path(base) / relative
