"""Sinh file resources/vietmacro.ico đa độ phân giải từ logo vector của ứng dụng."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication

from ui.icons import logo_pixmap


def build_ico(output: Path) -> None:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images: list[tuple[int, bytes]] = []
    for sz in sizes:
        pm = logo_pixmap(sz)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        pm.save(buf, "PNG")
        images.append((sz, bytes(buf.data())))

    # Định dạng ICO với ảnh PNG nhúng (chuẩn Windows Vista/10/11).
    header = struct.pack("<HHH", 0, 1, len(images))
    entries = bytearray()
    payload = bytearray()
    offset = 6 + 16 * len(images)
    for sz, data in images:
        dim = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        payload += data
        offset += len(data)
    output.write_bytes(header + entries + payload)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "pandamacro.ico"
    build_ico(out)
    print(f"Đã tạo {out} ({out.stat().st_size} bytes)")
