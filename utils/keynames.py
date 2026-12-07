"""Tên hiển thị tiếng Việt cho mã phím ảo (virtual-key) của Windows."""
from __future__ import annotations

from utils import winapi as w

_NAMES = {
    0x03: "Break", 0x08: "Backspace", 0x09: "Tab", 0x0C: "Clear", 0x0D: "Enter",
    0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x13: "Pause", 0x14: "Caps Lock",
    0x15: "IME Kana", 0x19: "IME Kanji", 0x1B: "Esc", 0x20: "Phím cách",
    0x21: "Page Up", 0x22: "Page Down", 0x23: "End", 0x24: "Home",
    0x25: "Mũi tên trái", 0x26: "Mũi tên lên", 0x27: "Mũi tên phải", 0x28: "Mũi tên xuống",
    0x2C: "Print Screen", 0x2D: "Insert", 0x2E: "Delete",
    0x5B: "Windows", 0x5C: "Windows phải", 0x5D: "Menu",
    0x5F: "Sleep", 0x6A: "Num *", 0x6B: "Num +", 0x6C: "Num Enter", 0x6D: "Num -",
    0x6E: "Num .", 0x6F: "Num /", 0x90: "Num Lock", 0x91: "Scroll Lock",
    0xA0: "Shift trái", 0xA1: "Shift phải", 0xA2: "Ctrl trái", 0xA3: "Ctrl phải",
    0xA4: "Alt trái", 0xA5: "Alt phải",
    0xA6: "Trình duyệt: lùi", 0xA7: "Trình duyệt: tới", 0xAD: "Tắt tiếng",
    0xAE: "Giảm âm lượng", 0xAF: "Tăng âm lượng", 0xB0: "Bài tiếp", 0xB1: "Bài trước",
    0xB2: "Dừng phát", 0xB3: "Phát/Tạm dừng",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'", 0xE2: "\\ (phụ)",
}
for _i in range(10):
    _NAMES[0x30 + _i] = str(_i)
    _NAMES[0x60 + _i] = f"Num {_i}"
for _i in range(26):
    _NAMES[0x41 + _i] = chr(0x41 + _i)
for _i in range(24):
    _NAMES[0x70 + _i] = f"F{_i + 1}"

MODIFIER_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}

# vk modifier -> nhãn ngắn dùng khi ghép tổ hợp phím
MODIFIER_SHORT = {
    0x11: "Ctrl", 0xA2: "Ctrl", 0xA3: "Ctrl",
    0x12: "Alt", 0xA4: "Alt", 0xA5: "Alt",
    0x10: "Shift", 0xA0: "Shift", 0xA1: "Shift",
    0x5B: "Win", 0x5C: "Win",
}


def vk_name(vk: int) -> str:
    name = _NAMES.get(vk)
    if name:
        return name
    ch = w.user32.MapVirtualKeyW(vk, 2)  # MAPVK_VK_TO_CHAR
    if ch and 32 < (ch & 0xFFFF) < 0x10000:
        return chr(ch & 0xFFFF).upper()
    return f"Phím {vk:#04x}"


def hotkey_text(mods: int, vk: int) -> str:
    if not vk:
        return "Không dùng"
    parts = []
    if mods & w.MOD_CONTROL:
        parts.append("Ctrl")
    if mods & w.MOD_ALT:
        parts.append("Alt")
    if mods & w.MOD_SHIFT:
        parts.append("Shift")
    if mods & w.MOD_WIN:
        parts.append("Win")
    parts.append(vk_name(vk))
    return " + ".join(parts)
