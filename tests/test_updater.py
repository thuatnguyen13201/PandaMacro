"""Kiểm thử chức năng Cập nhật phần mềm (WinINet thật qua HTTP cục bộ, phân tích GitHub/JSON,
kiểm tra chữ ký EXE 'MZ' & SHA-256, và giao diện UpdateDialog).

Chạy: python -X utf8 -W error::RuntimeWarning tests/test_updater.py
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtWidgets import QApplication

from settings.settings import Settings
from ui.update_dialog import UpdateDialog
from utils.updater import (ReleaseInfo, UpdateError, _build_replace_script, _clean_updater_env, check_for_update,
                           download_release, is_newer, normalize_source_url, parse_release_payload, parse_version)

RESULTS: list[tuple[str, bool]] = []


def check(name: str, ok: bool, info: str = "") -> None:
    RESULTS.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)


def test_version_and_parsing():
    check("Phiên bản: so sánh 1.10.0 > 1.2.0 và bỏ chữ v",
          is_newer("v1.10.0", "1.2.0") and not is_newer("1.1.0", "1.1.0") and not is_newer("1.0.9", "1.1.0"))
    url1, gh1 = normalize_source_url("myuser/PandaMacro")
    url2, gh2 = normalize_source_url("https://github.com/myuser/PandaMacro/releases")
    url3, gh3 = normalize_source_url("https://myhost.vn/version.json")
    check("Nguồn cập nhật: chuẩn hóa GitHub ngắn, GitHub URL và JSON URL",
          gh1 and url1.endswith("/myuser/PandaMacro/releases/latest")
          and gh2 and url2 == url1
          and (not gh3) and url3 == "https://myhost.vn/version.json")

    gh_payload = {
        "tag_name": "v2.0.1",
        "body": "- Sửa lỗi\n- Tối ưu",
        "html_url": "https://github.com/myuser/PandaMacro/releases/tag/v2.0.1",
        "assets": [
            {"name": "source.zip", "browser_download_url": "https://x/source.zip", "size": 100},
            {"name": "PandaMacro.exe", "browser_download_url": "https://x/PandaMacro.exe", "size": 34000000,
             "digest": "sha256:abcdef0123456789"},
        ],
    }
    info = parse_release_payload(gh_payload, True)
    check("GitHub Releases: tự chọn đúng asset PandaMacro.exe + SHA-256",
          info.version == "2.0.1" and info.download_url.endswith("PandaMacro.exe") and info.sha256 == "abcdef0123456789",
          str(info))


def test_wininet_local_server():
    fake_exe = b"MZ" + b"\x90" * 131072
    fake_sha = hashlib.sha256(fake_exe).hexdigest()
    bad_html = b"<html>404 Not Found</html>"
    manifest_holder = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path == "/version.json":
                body = json.dumps(manifest_holder["data"]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/PandaMacro.exe":
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(fake_exe)))
                self.end_headers()
                self.wfile.write(fake_exe)
            elif self.path == "/bad.exe":
                self.send_response(200)
                self.send_header("Content-Length", str(len(bad_html)))
                self.end_headers()
                self.wfile.write(bad_html)
            else:
                self.send_response(404)
                self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    manifest_holder["data"] = {
        "version": "9.9.9",
        "url": f"http://127.0.0.1:{port}/PandaMacro.exe",
        "notes": "Bản thử nghiệm cập nhật",
        "size": len(fake_exe),
        "sha256": fake_sha,
    }
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        has_upd, info = check_for_update(f"http://127.0.0.1:{port}/version.json")
        check("WinINet thật: kiểm tra cập nhật từ JSON server",
              has_upd and info.version == "9.9.9" and info.sha256 == fake_sha, str(info))

        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "PandaMacro-9.9.9.exe"
            ticks = []
            download_release(info, dst, on_progress=lambda d, tot: ticks.append((d, tot)))
            check("WinINet thật: tải EXE + kiểm tra 'MZ' & SHA-256 + tiến độ",
                  dst.exists() and dst.read_bytes() == fake_exe and ticks and ticks[-1][0] == len(fake_exe),
                  f"chunks={len(ticks)}, bytes={dst.stat().st_size}")

            # Từ chối sai SHA-256
            bad_sha_info = ReleaseInfo(version="9.9.9", download_url=info.download_url, sha256="0" * 64)
            try:
                download_release(bad_sha_info, Path(tmp) / "bad_sha.exe")
                check("Bảo mật cập nhật: từ chối khi sai SHA-256", False)
            except UpdateError as exc:
                check("Bảo mật cập nhật: từ chối khi sai SHA-256", "SHA-256" in str(exc), str(exc))

            # Từ chối file không phải EXE ('MZ')
            bad_pe_info = ReleaseInfo(version="9.9.9", download_url=f"http://127.0.0.1:{port}/bad.exe")
            try:
                download_release(bad_pe_info, Path(tmp) / "not_exe.exe")
                check("Bảo mật cập nhật: từ chối file không phải EXE", False)
            except UpdateError as exc:
                check("Bảo mật cập nhật: từ chối file không phải EXE", ".exe" in str(exc), str(exc))

        # Hộp thoại UpdateDialog hiển thị đúng bản cập nhật có sẵn
        s = Settings()
        dlg = UpdateDialog(s, cached_release=info)
        check("Giao diện UpdateDialog: hiện bản mới v9.9.9 và bật nút tải",
              dlg.btn_install.isEnabled() and "9.9.9" in dlg.status_lbl.text() and "Bản thử nghiệm" in dlg.notes_edit.toPlainText())
        dlg.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_self_replace_script():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cur = root / "old_dir" / "PandaMacro.exe"
        new = root / "new_dir" / "PandaMacro-9.9.9.exe"
        cur.parent.mkdir(parents=True, exist_ok=True)
        new.parent.mkdir(parents=True, exist_ok=True)
        cur.write_bytes(b"MZ_OLD_VERSION")
        new.write_bytes(b"MZ_NEW_VERSION_134")

        content = _build_replace_script(cur, new, launch_after=False)
        check("Script cập nhật: không còn dùng tasklist/find và xóa biến _PYI_",
              "tasklist" not in content and "find " not in content
              and "PYINSTALLER_RESET_ENVIRONMENT=1" in content
              and "\r\n" in content)

        script = root / "run_replace.cmd"
        script.write_bytes(content.encode("utf-8"))
        # Giả lập giữ khóa file trong 0.5 giây rồi mới nhả (như tiến trình cũ đang thoát)
        f_lock = cur.open("rb")
        try:
            proc = subprocess.Popen(
                ["cmd.exe", "/c", str(script)],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=_clean_updater_env(),
                close_fds=True,
            )
            time.sleep(0.5)
        finally:
            f_lock.close()

        deadline = time.perf_counter() + 8.0
        while time.perf_counter() < deadline:
            if cur.exists() and cur.read_bytes() == b"MZ_NEW_VERSION_134" and not new.exists():
                break
            time.sleep(0.1)
        proc.wait(timeout=5)
        bak = cur.with_suffix(".exe.bak")
        check("Thay file thực tế bằng .cmd ẩn: đợi nhả khóa, thay đúng bản mới & dọn sạch file tạm",
              cur.exists() and cur.read_bytes() == b"MZ_NEW_VERSION_134"
              and not new.exists() and not bak.exists() and not script.exists(),
              f"cur={cur.read_bytes() if cur.exists() else None}, new={new.exists()}, bak={bak.exists()}")


def main():
    app = QApplication(sys.argv)
    test_version_and_parsing()
    test_wininet_local_server()
    test_self_replace_script()
    failed = [r for r in RESULTS if not r[1]]
    print(f"\nKết quả: {len(RESULTS) - len(failed)}/{len(RESULTS)} đạt")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
