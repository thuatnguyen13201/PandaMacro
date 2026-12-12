"""Kiểm tra và tự động cập nhật Panda Macro qua GitHub Releases hoặc URL JSON.

Sử dụng WinINet có sẵn của Windows (wininet.dll) nên hỗ trợ HTTPS TLS 1.2/1.3,
proxy hệ thống và redirect mà KHÔNG kéo thêm thư viện SSL (~7 MB) vào file EXE.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QThread, Signal

from utils.paths import APP_DISPLAY_NAME, APP_VERSION

DEFAULT_UPDATE_REPO = "thuatnguyen13201/PandaMacro"

wininet = ctypes.WinDLL("wininet", use_last_error=True)

HINTERNET = wintypes.HANDLE
DWORD_PTR = ctypes.c_size_t

INTERNET_OPEN_TYPE_PRECONFIG = 0
INTERNET_FLAG_RELOAD = 0x80000000
INTERNET_FLAG_NO_CACHE_WRITE = 0x04000000
INTERNET_FLAG_PRAGMA_NOCACHE = 0x00000100
INTERNET_OPTION_CONNECT_TIMEOUT = 2
INTERNET_OPTION_RECEIVE_TIMEOUT = 6
HTTP_QUERY_CONTENT_LENGTH = 5
HTTP_QUERY_STATUS_CODE = 19
HTTP_QUERY_FLAG_NUMBER = 0x20000000

wininet.InternetOpenW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
wininet.InternetOpenW.restype = HINTERNET
wininet.InternetSetOptionW.argtypes = [HINTERNET, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
wininet.InternetSetOptionW.restype = wintypes.BOOL
wininet.InternetOpenUrlW.argtypes = [HINTERNET, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, DWORD_PTR]
wininet.InternetOpenUrlW.restype = HINTERNET
wininet.HttpQueryInfoW.argtypes = [HINTERNET, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)]
wininet.HttpQueryInfoW.restype = wintypes.BOOL
wininet.InternetReadFile.argtypes = [HINTERNET, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
wininet.InternetReadFile.restype = wintypes.BOOL
wininet.InternetCloseHandle.argtypes = [HINTERNET]
wininet.InternetCloseHandle.restype = wintypes.BOOL


class UpdateError(RuntimeError):
    """Lỗi khi kiểm tra hoặc tải bản cập nhật."""


@dataclass
class ReleaseInfo:
    version: str
    download_url: str
    notes: str = ""
    size: int = 0
    sha256: str = ""
    page_url: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    """Chuyển 'v1.2.10' hoặc '1.2' thành (1, 2, 10) để so sánh chính xác."""
    clean = (text or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", clean)[:4]]
    return tuple(nums) if nums else (0,)


def is_newer(remote_version: str, current_version: str = APP_VERSION) -> bool:
    r = list(parse_version(remote_version))
    c = list(parse_version(current_version))
    n = max(len(r), len(c))
    r += [0] * (n - len(r))
    c += [0] * (n - len(c))
    return tuple(r) > tuple(c)


def normalize_source_url(source: str) -> tuple[str, bool]:
    """Chuẩn hóa nguồn cập nhật -> (api_url, is_github_api).

    Hỗ trợ:
      - 'owner/repo' -> https://api.github.com/repos/owner/repo/releases/latest
      - 'https://github.com/owner/repo' (hoặc kèm /releases) -> API releases/latest
      - 'https://api.github.com/repos/owner/repo/releases/latest'
      - Bất kỳ URL JSON manifest nào (http:// hoặc https://)
    """
    src = (source or "").strip()
    if not src:
        raise UpdateError("Chưa cấu hình nguồn cập nhật. Hãy nhập 'ten-tai-khoan/ten-repo' GitHub hoặc URL file JSON.")
    # Dạng ngắn owner/repo
    m_short = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", src)
    if m_short:
        owner, repo = m_short.group(1), m_short.group(2).removesuffix(".git")
        return f"https://api.github.com/repos/{owner}/{repo}/releases/latest", True
    # Dạng URL github.com/owner/repo...
    m_gh = re.match(r"^https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:/.*)?$", src, re.IGNORECASE)
    if m_gh:
        owner, repo = m_gh.group(1), m_gh.group(2).removesuffix(".git")
        return f"https://api.github.com/repos/{owner}/{repo}/releases/latest", True
    if not re.match(r"^https?://", src, re.IGNORECASE):
        raise UpdateError("Nguồn cập nhật không hợp lệ. Hãy nhập dạng 'owner/repo' (GitHub) hoặc địa chỉ bắt đầu bằng https://")
    is_gh_api = "api.github.com/repos/" in src.lower()
    return src, is_gh_api


def parse_release_payload(data: dict, is_github_api: bool) -> ReleaseInfo:
    """Phân tích JSON từ GitHub Releases API hoặc manifest tùy chỉnh."""
    if not isinstance(data, dict):
        raise UpdateError("Dữ liệu phản hồi cập nhật không hợp lệ.")
    if is_github_api or ("tag_name" in data and "assets" in data):
        version = str(data.get("tag_name") or data.get("name") or "").strip().lstrip("vV")
        if not version:
            raise UpdateError("Bản phát hành trên GitHub không có mã phiên bản (tag_name).")
        assets = data.get("assets") or []
        chosen = None
        for a in assets:
            name = str(a.get("name") or "").lower()
            if name.endswith(".exe") and "panda" in name:
                chosen = a
                break
        if chosen is None:
            for a in assets:
                if str(a.get("name") or "").lower().endswith(".exe"):
                    chosen = a
                    break
        if chosen is None:
            raise UpdateError("Bản phát hành trên GitHub chưa đính kèm file cài đặt .exe.")
        digest = str(chosen.get("digest") or "").strip()
        sha = digest.split(":", 1)[1].strip() if digest.lower().startswith("sha256:") else ""
        return ReleaseInfo(
            version=version,
            download_url=str(chosen.get("browser_download_url") or ""),
            notes=str(data.get("body") or "").strip(),
            size=int(chosen.get("size") or 0),
            sha256=sha,
            page_url=str(data.get("html_url") or ""),
        )

    # Định dạng JSON manifest tùy chỉnh: {"version": "1.2.0", "url": "https://.../PandaMacro.exe", ...}
    version = str(data.get("version") or "").strip().lstrip("vV")
    url = str(data.get("url") or data.get("download_url") or "").strip()
    if not version or not url:
        raise UpdateError("File JSON cập nhật thiếu trường 'version' hoặc 'url'.")
    return ReleaseInfo(
        version=version,
        download_url=url,
        notes=str(data.get("notes") or data.get("changelog") or "").strip(),
        size=int(data.get("size") or 0),
        sha256=str(data.get("sha256") or "").strip().lower(),
        page_url=str(data.get("page_url") or ""),
    )


def _open_url(url: str, headers: str = "", timeout_ms: int = 15000):
    agent = f"PandaMacro/{APP_VERSION}"
    h_net = wininet.InternetOpenW(agent, INTERNET_OPEN_TYPE_PRECONFIG, None, None, 0)
    if not h_net:
        raise UpdateError(f"Không khởi tạo được kết nối mạng Windows (mã {ctypes.get_last_error()}).")
    try:
        t_val = wintypes.DWORD(timeout_ms)
        wininet.InternetSetOptionW(h_net, INTERNET_OPTION_CONNECT_TIMEOUT, ctypes.byref(t_val), ctypes.sizeof(t_val))
        wininet.InternetSetOptionW(h_net, INTERNET_OPTION_RECEIVE_TIMEOUT, ctypes.byref(t_val), ctypes.sizeof(t_val))
        flags = INTERNET_FLAG_RELOAD | INTERNET_FLAG_NO_CACHE_WRITE | INTERNET_FLAG_PRAGMA_NOCACHE
        h_url = wininet.InternetOpenUrlW(h_net, url, headers or None, len(headers) if headers else 0, flags, 0)
        if not h_url:
            err = ctypes.get_last_error()
            raise UpdateError(f"Không kết nối được tới máy chủ cập nhật (mã lỗi {err}). Hãy kiểm tra kết nối Internet và địa chỉ nguồn.")
        status = wintypes.DWORD(0)
        sz = wintypes.DWORD(ctypes.sizeof(status))
        idx = wintypes.DWORD(0)
        code = 200
        if wininet.HttpQueryInfoW(h_url, HTTP_QUERY_STATUS_CODE | HTTP_QUERY_FLAG_NUMBER, ctypes.byref(status), ctypes.byref(sz), ctypes.byref(idx)):
            code = int(status.value)
        clen = wintypes.DWORD(0)
        sz2 = wintypes.DWORD(ctypes.sizeof(clen))
        idx2 = wintypes.DWORD(0)
        total = 0
        if wininet.HttpQueryInfoW(h_url, HTTP_QUERY_CONTENT_LENGTH | HTTP_QUERY_FLAG_NUMBER, ctypes.byref(clen), ctypes.byref(sz2), ctypes.byref(idx2)):
            total = int(clen.value)
        return h_net, h_url, code, total
    except Exception:
        wininet.InternetCloseHandle(h_net)
        raise


def http_get_json(url: str, is_github: bool = False, timeout_ms: int = 15000) -> dict:
    headers = "Accept: application/vnd.github+json\r\n" if is_github else "Accept: application/json\r\n"
    h_net, h_url, code, _ = _open_url(url, headers=headers, timeout_ms=timeout_ms)
    try:
        if code == 404:
            raise UpdateError("Không tìm thấy bản phát hành (lỗi 404). Hãy kiểm tra lại địa chỉ GitHub Releases hoặc URL JSON.")
        if code >= 400:
            raise UpdateError(f"Máy chủ cập nhật trả về lỗi HTTP {code}.")
        chunks: list[bytes] = []
        buf = ctypes.create_string_buffer(16384)
        read_n = wintypes.DWORD(0)
        total = 0
        while True:
            if not wininet.InternetReadFile(h_url, buf, len(buf), ctypes.byref(read_n)):
                raise UpdateError(f"Lỗi đọc dữ liệu mạng (mã {ctypes.get_last_error()}).")
            n = int(read_n.value)
            if n == 0:
                break
            chunks.append(buf.raw[:n])
            total += n
            if total > 2 * 1024 * 1024:
                raise UpdateError("Phản hồi kiểm tra cập nhật quá lớn (không phải JSON hợp lệ).")
        raw = b"".join(chunks).decode("utf-8", errors="replace")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise UpdateError("Nội dung trả về không phải JSON hợp lệ.") from exc
    finally:
        wininet.InternetCloseHandle(h_url)
        wininet.InternetCloseHandle(h_net)


def check_for_update(source: str = DEFAULT_UPDATE_REPO) -> tuple[bool, ReleaseInfo]:
    """Kiểm tra bản mới từ `source`. Trả về (has_update, ReleaseInfo)."""
    api_url, is_gh = normalize_source_url(source or DEFAULT_UPDATE_REPO)
    payload = http_get_json(api_url, is_github=is_gh)
    info = parse_release_payload(payload, is_gh)
    return is_newer(info.version, APP_VERSION), info


def download_release(
    info: ReleaseInfo,
    dest_path: Path,
    on_progress: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    verify_pe: bool = True,
) -> Path:
    """Tải file cập nhật về `dest_path`, kiểm tra định dạng EXE ('MZ') và SHA-256 (nếu có)."""
    if not info.download_url:
        raise UpdateError("Thiếu đường dẫn tải file cập nhật.")
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part = dest_path.with_suffix(dest_path.suffix + ".part")
    h_net, h_url, code, content_len = _open_url(info.download_url, timeout_ms=30000)
    total = content_len or info.size
    downloaded = 0
    hasher = hashlib.sha256()
    first_two = b""
    try:
        if code >= 400:
            raise UpdateError(f"Không tải được file cập nhật (lỗi HTTP {code}).")
        buf = ctypes.create_string_buffer(65536)
        read_n = wintypes.DWORD(0)
        with part.open("wb") as f:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise UpdateError("Đã hủy tải bản cập nhật.")
                if not wininet.InternetReadFile(h_url, buf, len(buf), ctypes.byref(read_n)):
                    raise UpdateError(f"Tải bị gián đoạn (mã lỗi {ctypes.get_last_error()}).")
                n = int(read_n.value)
                if n == 0:
                    break
                chunk = buf.raw[:n]
                if len(first_two) < 2:
                    first_two = (first_two + chunk)[:2]
                f.write(chunk)
                hasher.update(chunk)
                downloaded += n
                if on_progress is not None:
                    on_progress(downloaded, total)
    except Exception:
        part.unlink(missing_ok=True)
        raise
    finally:
        wininet.InternetCloseHandle(h_url)
        wininet.InternetCloseHandle(h_net)

    if verify_pe and first_two != b"MZ":
        part.unlink(missing_ok=True)
        raise UpdateError("File tải về không phải chương trình Windows (.exe) hợp lệ.")
    if info.sha256:
        got = hasher.hexdigest().lower()
        if got != info.sha256.lower():
            part.unlink(missing_ok=True)
            raise UpdateError("Mã kiểm tra SHA-256 không khớp — file tải về có thể bị hỏng.")
    os.replace(part, dest_path)
    return dest_path


def _build_replace_script(current_exe: Path, new_exe: Path, launch_after: bool = True) -> str:
    """Sinh nội dung file .cmd tự thay thế EXE an toàn (CRLF, không dùng tasklist/find)."""
    bak = current_exe.with_suffix(current_exe.suffix + ".bak")
    lines = [
        "@echo off",
        "chcp 65001 >nul",
        "setlocal",
        f'set "CUR={current_exe}"',
        f'set "NEW={new_exe}"',
        f'set "BAK={bak}"',
        'set "_MEIPASS2="',
        'set "_PYI_APPLICATION_HOME_DIR="',
        'set "_PYI_ARCHIVE_FILE="',
        'set "_PYI_PARENT_PROCESS_LEVEL="',
        'set "_PYI_SPLASH_IPC="',
        'set "PYINSTALLER_RESET_ENVIRONMENT=1"',
        "for /L %%I in (1,1,40) do (",
        '  if exist "%BAK%" del /f /q "%BAK%" >nul 2>&1',
        '  move /y "%CUR%" "%BAK%" >nul 2>&1',
        '  if not exist "%CUR%" goto COPY_NEW',
        "  ping -n 2 127.0.0.1 >nul",
        ")",
        "goto CLEANUP",
        ":COPY_NEW",
        'copy /y "%NEW%" "%CUR%" >nul 2>&1',
        "if errorlevel 1 (",
        '  if exist "%BAK%" move /y "%BAK%" "%CUR%" >nul 2>&1',
        "  goto CLEANUP",
        ")",
        'del /f /q "%NEW%" >nul 2>&1',
        'del /f /q "%BAK%" >nul 2>&1',
    ]
    if launch_after:
        lines.append('start "" "%CUR%"')
    lines += [
        ":CLEANUP",
        '(goto) 2>nul & del "%~f0"',
    ]
    return "\r\n".join(lines) + "\r\n"


def _clean_updater_env() -> dict[str, str]:
    """Xóa biến môi trường nội bộ PyInstaller để bản EXE mới giải nén sạch hoàn toàn."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI_", "_MEIPASS"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launch_self_replace(downloaded_exe: Path) -> bool:
    """Khi đang chạy file EXE đóng gói: tạo script thay thế bản cũ và khởi động lại.

    Trả về True nếu đã khởi chạy script thay thế (ứng dụng cần thoát ngay sau đó).
    Trả về False nếu đang chạy từ mã nguồn Python (không ghi đè python.exe).
    """
    if not getattr(sys, "frozen", False):
        return False
    current_exe = Path(sys.executable).resolve()
    new_exe = downloaded_exe.resolve()
    pid = os.getpid()
    script = Path(tempfile.gettempdir()) / f"pandamacro_update_{pid}.cmd"
    script.write_bytes(_build_replace_script(current_exe, new_exe, launch_after=True).encode("utf-8"))
    # Chỉ dùng CREATE_NO_WINDOW (không ghép DETACHED_PROCESS để tránh Windows bật cửa sổ đen cho lệnh con).
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    subprocess.Popen(
        ["cmd.exe", "/c", str(script)],
        creationflags=creationflags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=_clean_updater_env(),
        close_fds=True,
    )
    return True


class UpdateChecker(QThread):
    checked = Signal(bool, object)  # (has_update, ReleaseInfo)
    failed = Signal(str)

    def __init__(self, source: str, parent=None):
        super().__init__(parent)
        self._source = source

    def run(self) -> None:
        try:
            has_update, info = check_for_update(self._source)
            self.checked.emit(has_update, info)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDownloader(QThread):
    progress = Signal(int, int)      # (downloaded, total)
    finished_download = Signal(str)  # đường dẫn file đã tải
    failed = Signal(str)

    def __init__(self, info: ReleaseInfo, dest_path: Path, parent=None):
        super().__init__(parent)
        self._info = info
        self._dest = dest_path
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            path = download_release(
                self._info,
                self._dest,
                on_progress=lambda d, t: self.progress.emit(d, t),
                cancel_event=self._cancel,
            )
            self.finished_download.emit(str(path))
        except Exception as exc:
            self.failed.emit(str(exc))
