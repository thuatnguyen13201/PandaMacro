"""Lớp bọc ctypes cho các hàm Windows API dùng trong Việt Macro.

Tập trung toàn bộ khai báo cấu trúc, hằng số và chữ ký hàm vào một chỗ để
các module ghi / phát / phím tắt dùng chung, tránh khai báo trùng lặp.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t

# --- Hằng số hook / message ---------------------------------------------------
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0

WM_QUIT = 0x0012
WM_HOTKEY = 0x0312
WM_APP = 0x8000
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MOUSEHWHEEL = 0x020E

LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01

# --- SendInput ---------------------------------------------------------------
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

# Chữ ký gắn vào dwExtraInfo để nhận biết sự kiện do chính Việt Macro tạo ra.
VIETMACRO_SIGNATURE = 0x564D4143  # "VMAC"

# --- Phím tắt ----------------------------------------------------------------
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

GA_ROOT = 2
GWL_STYLE = -16
ES_PASSWORD = 0x0020
ERROR_HOTKEY_ALREADY_REGISTERED = 1409
SW_SHOW = 5
SW_RESTORE = 9
WS_EX_TOOLWINDOW = 0x00000080
GWL_EXSTYLE = -20


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# --- Chữ ký hàm --------------------------------------------------------------
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.SendMessageTimeoutW.argtypes = [
    wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_void_p,
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ULONG_PTR)
]
user32.SendMessageTimeoutW.restype = LRESULT
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetDoubleClickTime.restype = wintypes.UINT
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.OpenProcessToken.restype = wintypes.BOOL
advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
advapi32.GetTokenInformation.restype = wintypes.BOOL
dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

OWN_PID = os.getpid()


# --- Hàm tiện ích ------------------------------------------------------------
def virtual_screen() -> tuple[int, int, int, int]:
    """Trả về (x, y, rộng, cao) của toàn bộ màn hình ảo (mọi màn hình)."""
    return (
        user32.GetSystemMetrics(SM_XVIRTUALSCREEN),
        user32.GetSystemMetrics(SM_YVIRTUALSCREEN),
        max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
        max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
    )


def cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def window_pid(hwnd) -> int:
    if not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_own_window_at(x: int, y: int) -> bool:
    """Điểm (x, y) có đang nằm trên một cửa sổ của chính Việt Macro không."""
    hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not hwnd:
        return False
    root = user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    return window_pid(root) == OWN_PID


def is_own_window_foreground() -> bool:
    return window_pid(user32.GetForegroundWindow()) == OWN_PID


def is_password_field_focused() -> bool:
    """Nhận biết ô mật khẩu kiểu Win32 (Edit + ES_PASSWORD) đang có tiêu điểm.

    Giới hạn: trình duyệt và ứng dụng tự vẽ (Chrome, Electron, UWP…) không dùng
    control Edit chuẩn nên không nhận biết được bằng cách này.
    """
    fg = user32.GetForegroundWindow()
    if not fg:
        return False
    tid = user32.GetWindowThreadProcessId(fg, None)
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if not user32.GetGUIThreadInfo(tid, ctypes.byref(info)) or not info.hwndFocus:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(info.hwndFocus, buf, 64)
    if "edit" not in buf.value.lower():
        return False
    return bool(user32.GetWindowLongW(info.hwndFocus, GWL_STYLE) & ES_PASSWORD)


def key_is_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _process_elevated(handle) -> bool | None:
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(handle, 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        return None
    try:
        elevated = wintypes.DWORD(0)
        size = wintypes.DWORD(0)
        ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(elevated), 4, ctypes.byref(size))  # TokenElevation
        return bool(elevated.value) if ok else None
    finally:
        kernel32.CloseHandle(token)


def is_self_elevated() -> bool:
    return bool(_process_elevated(kernel32.GetCurrentProcess() if hasattr(kernel32, "GetCurrentProcess") else -1))


kernel32.GetCurrentProcess.restype = wintypes.HANDLE


def foreground_needs_admin() -> bool:
    """True nếu cửa sổ đang hoạt động chạy quyền quản trị còn Việt Macro thì không.

    Khi đó Windows (UIPI) sẽ chặn thao tác giả lập gửi tới cửa sổ đó.
    """
    if is_self_elevated():
        return False
    pid = window_pid(user32.GetForegroundWindow())
    if not pid or pid == OWN_PID:
        return False
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        return bool(_process_elevated(handle))
    finally:
        kernel32.CloseHandle(handle)


def set_round_corners(hwnd: int) -> None:
    """Bo góc cửa sổ không viền trên Windows 11 (bỏ qua trên Windows 10)."""
    try:
        pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(pref), ctypes.sizeof(pref))
    except Exception:
        pass


# --- Nhận diện, tìm kiếm và kích hoạt cửa sổ ứng dụng -------------------------
def root_window_at(x: int, y: int) -> int:
    """Trả về HWND cửa sổ gốc tại điểm (x, y), hoặc 0."""
    hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not hwnd:
        return 0
    return int(user32.GetAncestor(hwnd, GA_ROOT) or hwnd)


def foreground_root_window() -> int:
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0
    return int(user32.GetAncestor(hwnd, GA_ROOT) or hwnd)


def process_exe_name(pid: int) -> str:
    """Tên file thực thi của tiến trình (ví dụ 'notepad.exe'), rỗng nếu không đọc được."""
    if not pid:
        return ""
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value)
        return ""
    finally:
        kernel32.CloseHandle(handle)


def window_title(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    res = ULONG_PTR(0)
    # Dùng SendMessageTimeoutW (50ms) để không bao giờ treo nếu cửa sổ đích đang bận.
    ok = user32.SendMessageTimeoutW(
        wintypes.HWND(hwnd), 0x000D, 256, ctypes.addressof(buf), 0x0002, 50, ctypes.byref(res)  # WM_GETTEXT, SMTO_ABORTIFHUNG
    )
    if ok:
        return buf.value.strip()
    return ""


def window_class(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 128)
    return buf.value.strip()


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Trả về (left, top, width, height) của cửa sổ, hoặc None."""
    if not hwnd:
        return None
    rect = wintypes.RECT()
    if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
        return None
    return rect.left, rect.top, max(0, rect.right - rect.left), max(0, rect.bottom - rect.top)


def window_info(hwnd: int) -> dict | None:
    """Trả về thông tin {hwnd, pid, exe, title, cls, rect} của cửa sổ."""
    if not hwnd:
        return None
    pid = window_pid(hwnd)
    if not pid:
        return None
    exe = process_exe_name(pid)
    if not exe:
        return None
    return {
        "hwnd": int(hwnd),
        "pid": pid,
        "exe": exe,
        "title": window_title(hwnd),
        "cls": window_class(hwnd),
        "rect": window_rect(hwnd),
    }


def find_app_window(exe: str, title: str = "", cls: str = "") -> int:
    """Tìm cửa sổ đang mở phù hợp nhất với ứng dụng (exe, title, cls).

    Ưu tiên:
      1. Trùng exe + trùng chính xác tiêu đề (hoặc tiêu đề chứa nhau)
      2. Trùng exe + trùng tên lớp cửa sổ
      3. Trùng exe (cửa sổ chính đang hiển thị)
    Trả về HWND hoặc 0 nếu ứng dụng chưa mở.
    """
    exe_low = (exe or "").strip().lower()
    if not exe_low:
        return 0
    title_low = (title or "").strip().lower()
    cls_low = (cls or "").strip().lower()
    best_hwnd = 0
    best_score = -1

    def _enum(hwnd, _lp):
        nonlocal best_hwnd, best_score
        if not user32.IsWindowVisible(hwnd):
            return True
        pid = window_pid(hwnd)
        if not pid or pid == OWN_PID:
            return True
        w_exe = process_exe_name(pid).lower()
        if w_exe != exe_low:
            return True
        exstyle = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        rect = window_rect(hwnd)
        if not rect or (rect[2] < 20 and rect[3] < 20 and not user32.IsIconic(hwnd)):
            return True
        score = 10
        if not (exstyle & WS_EX_TOOLWINDOW):
            score += 5
        w_title = window_title(hwnd).lower()
        w_cls = window_class(hwnd).lower()
        if title_low and w_title:
            if w_title == title_low:
                score += 50
            elif title_low in w_title or w_title in title_low:
                score += 30
        if cls_low and w_cls == cls_low:
            score += 20
        if w_title:
            score += 2
        if score > best_score:
            best_score = score
            best_hwnd = int(hwnd)
        return True

    cb = WNDENUMPROC(_enum)
    user32.EnumWindows(cb, 0)
    return best_hwnd


def activate_window(hwnd: int) -> bool:
    """Khôi phục (nếu đang thu nhỏ) và đưa cửa sổ lên trên cùng để nhận thao tác."""
    if not hwnd or not user32.IsWindow(wintypes.HWND(hwnd)):
        return False
    h = wintypes.HWND(hwnd)
    if user32.IsIconic(h):
        user32.ShowWindow(h, SW_RESTORE)
    fg = user32.GetForegroundWindow()
    if fg and int(fg) == int(hwnd):
        return True
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    target_tid = user32.GetWindowThreadProcessId(h, None)
    attached_fg = False
    attached_target = False
    try:
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid != cur_tid:
            attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
        user32.BringWindowToTop(h)
        user32.ShowWindow(h, SW_SHOW)
        ok = bool(user32.SetForegroundWindow(h))
        return ok or (int(user32.GetForegroundWindow() or 0) == int(hwnd))
    finally:
        if attached_target:
            user32.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            user32.AttachThreadInput(cur_tid, fg_tid, False)
