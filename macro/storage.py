"""Lưu trữ macro dạng JSON trong %APPDATA%\\VietMacro\\macros (chỉ cục bộ)."""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from macro.model import Macro, MacroFormatError
from utils.paths import macros_dir


class StorageError(RuntimeError):
    pass


class MacroStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.dir = directory or macros_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.macros: dict[str, Macro] = {}
        self.load_errors: list[str] = []

    def _path(self, macro_id: str) -> Path:
        return self.dir / f"{macro_id}.json"

    # -- đọc ---------------------------------------------------------------------
    def load_all(self) -> list[Macro]:
        self.macros.clear()
        self.load_errors.clear()
        for file in sorted(self.dir.glob("*.json")):
            try:
                macro = self._read(file)
            except MacroFormatError as exc:
                self.load_errors.append(f"{file.name}: {exc}")
                continue
            if macro.id != file.stem:  # đồng bộ id với tên file
                macro.id = file.stem
            self.macros[macro.id] = macro
        return self.sorted()

    def sorted(self) -> list[Macro]:
        return sorted(self.macros.values(), key=lambda m: m.created, reverse=True)

    @staticmethod
    def _read(file: Path) -> Macro:
        try:
            text = file.read_text(encoding="utf-8")
        except OSError as exc:
            raise MacroFormatError(f"Không đọc được file ({exc.strerror}).") from exc
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise MacroFormatError("Nội dung file bị hỏng (không phải JSON hợp lệ).") from exc
        return Macro.from_dict(data)

    # -- ghi ---------------------------------------------------------------------
    def save(self, macro: Macro) -> None:
        """Ghi nguyên tử: ghi ra file tạm rồi thay thế để không làm hỏng file cũ."""
        path = self._path(macro.id)
        tmp = path.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(macro.to_dict(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            raise StorageError(
                f"Không lưu được macro “{macro.name}”: {exc.strerror or exc}. "
                "Hãy kiểm tra ổ đĩa còn trống và quyền ghi thư mục dữ liệu.") from exc
        self.macros[macro.id] = macro

    def delete(self, macro_id: str) -> None:
        try:
            self._path(macro_id).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(f"Không xóa được macro: {exc.strerror or exc}.") from exc
        self.macros.pop(macro_id, None)

    def unique_name(self, base: str) -> str:
        names = {m.name for m in self.macros.values()}
        if base not in names:
            return base
        i = 2
        while f"{base} ({i})" in names:
            i += 1
        return f"{base} ({i})"

    def duplicate(self, macro: Macro) -> Macro:
        clone = macro.copy(self.unique_name(f"{macro.name} - bản sao"))
        self.save(clone)
        return clone

    # -- xuất / nhập -------------------------------------------------------------
    def export(self, macro: Macro, target: str | Path) -> None:
        try:
            Path(target).write_text(json.dumps(macro.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as exc:
            raise StorageError(f"Không xuất được file: {exc.strerror or exc}.") from exc

    def import_file(self, source: str | Path) -> Macro:
        macro = self._read(Path(source))  # có thể ném MacroFormatError
        if macro.id in self.macros or not macro.id.isalnum():
            macro.id = uuid.uuid4().hex[:12]
        macro.name = self.unique_name(macro.name)
        self.save(macro)
        return macro
