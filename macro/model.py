"""Mô hình dữ liệu macro, kiểm tra hợp lệ và mô tả thao tác bằng tiếng Việt."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from utils import winapi as w
from utils.keynames import MODIFIER_SHORT, MODIFIER_VKS, vk_name

FORMAT_ID = "pandamacro"
COMPAT_FORMAT_IDS = {"pandamacro", "vietmacro"}
FORMAT_VERSION = 1
EVENT_TYPES = {"move", "md", "mu", "wheel", "kd", "ku", "wait", "img", "app", "text", "goto"}
BUTTON_NAMES = {"left": "trái", "right": "phải", "middle": "giữa", "x1": "phụ 1", "x2": "phụ 2"}
IMAGE_ACTIONS = {
    "click_left": "Nhấp chuột trái",
    "double_click": "Nhấp đúp chuột trái",
    "click_right": "Nhấp chuột phải",
    "move": "Di chuyển chuột tới hình",
    "wait_only": "Chỉ kiểm tra / chờ (không bấm chuột)",
}
IMAGE_FOUND_MODES = {
    "next": "Chạy bước tiếp theo",
    "jump": "Nhảy tới bước số…",
    "run_macro": "Chạy macro khác…",
    "end_loop": "Kết thúc vòng lặp hiện tại",
    "stop": "Dừng phát macro",
}
IMAGE_FAIL_MODES = {
    "stop": "Dừng phát",
    "skip": "Bỏ qua",
    "jump": "Nhảy tới bước số…",
    "run_macro": "Chạy macro khác…",
    "end_loop": "Kết thúc vòng lặp hiện tại",
}
GOTO_MODES = {
    "jump": "Nhảy tới bước số…",
    "run_macro": "Chạy macro khác…",
    "end_loop": "Kết thúc vòng lặp hiện tại",
    "stop": "Dừng phát macro",
}


class MacroFormatError(ValueError):
    """File macro hỏng hoặc không đúng định dạng."""


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Macro:
    name: str
    events: list[dict] = field(default_factory=list)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    created: str = field(default_factory=_now_iso)
    modified: str = field(default_factory=_now_iso)
    screen: list[int] = field(default_factory=lambda: list(w.virtual_screen()))
    hotkey: list[int] = field(default_factory=lambda: [0, 0])  # [mods, vk] phím tắt riêng

    @property
    def duration_ms(self) -> float:
        return sum(float(e.get("d", 0.0)) for e in self.events)

    @property
    def count(self) -> int:
        return len(self.events)

    @property
    def apps(self) -> list[str]:
        """Danh sách tên ứng dụng (.exe) duy nhất được ghi trong macro, theo thứ tự."""
        seen: list[str] = []
        low: set[str] = set()
        for e in self.events:
            if e.get("t") == "app":
                exe = str(e.get("exe") or "").strip()
                if exe and exe.lower() not in low:
                    low.add(exe.lower())
                    seen.append(exe)
        return seen

    def touch(self) -> None:
        self.modified = _now_iso()

    def copy(self, name: str) -> "Macro":
        return Macro(name=name, events=[dict(e) for e in self.events], screen=list(self.screen))

    def to_dict(self) -> dict:
        out = {
            "format": FORMAT_ID,
            "version": FORMAT_VERSION,
            "id": self.id,
            "name": self.name,
            "created": self.created,
            "modified": self.modified,
            "screen": self.screen,
            "events": self.events,
        }
        if isinstance(self.hotkey, list) and len(self.hotkey) == 2 and int(self.hotkey[1]):
            out["hotkey"] = [int(self.hotkey[0]), int(self.hotkey[1])]
        return out

    @classmethod
    def from_dict(cls, data: dict) -> "Macro":
        if not isinstance(data, dict) or data.get("format") not in COMPAT_FORMAT_IDS:
            raise MacroFormatError("Đây không phải file macro của Panda Macro.")
        if int(data.get("version", 0)) > FORMAT_VERSION:
            raise MacroFormatError("File macro được tạo bởi phiên bản Panda Macro mới hơn. Hãy cập nhật ứng dụng.")
        events = data.get("events")
        if not isinstance(events, list):
            raise MacroFormatError("File macro thiếu danh sách thao tác.")
        clean = [validate_event(e, i) for i, e in enumerate(events)]
        screen = data.get("screen")
        if not (isinstance(screen, list) and len(screen) == 4 and all(isinstance(v, int) for v in screen)):
            screen = list(w.virtual_screen())
        hk = data.get("hotkey")
        if isinstance(hk, list) and len(hk) == 2:
            hotkey = [int(hk[0]), int(hk[1])]
        else:
            hotkey = [0, 0]
        return cls(
            name=str(data.get("name") or "Macro không tên")[:120],
            events=clean,
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            created=str(data.get("created") or _now_iso()),
            modified=str(data.get("modified") or _now_iso()),
            screen=screen,
            hotkey=hotkey,
        )


def validate_event(ev, index: int) -> dict:
    """Kiểm tra và chuẩn hóa một thao tác; ném MacroFormatError nếu sai."""
    where = f"Thao tác số {index + 1}"
    if not isinstance(ev, dict) or ev.get("t") not in EVENT_TYPES:
        raise MacroFormatError(f"{where} có loại không hợp lệ.")
    try:
        out = {"t": ev["t"], "d": round(max(0.0, float(ev.get("d", 0.0))), 1)}
        t = ev["t"]
        if t in ("move", "md", "mu", "wheel"):
            out["x"] = int(ev["x"])
            out["y"] = int(ev["y"])
            if "rx" in ev and "ry" in ev:
                out["rx"] = int(ev["rx"])
                out["ry"] = int(ev["ry"])
        if t in ("md", "mu"):
            b = ev.get("b", "left")
            if b not in BUTTON_NAMES:
                raise MacroFormatError(f"{where} có nút chuột không hợp lệ.")
            out["b"] = b
        if t == "wheel":
            out["delta"] = int(ev.get("delta", 120))
            if ev.get("h"):
                out["h"] = 1
        if t in ("kd", "ku"):
            vk = int(ev["vk"])
            if not 0 < vk < 256:
                raise MacroFormatError(f"{where} có mã phím không hợp lệ.")
            out["vk"] = vk
            out["sc"] = int(ev.get("sc", 0)) & 0xFFFF
            out["ext"] = 1 if ev.get("ext") else 0
        if t == "img":
            img_b64 = ev.get("img")
            if not isinstance(img_b64, str) or len(img_b64) < 16:
                raise MacroFormatError(f"{where} thiếu dữ liệu hình ảnh mẫu.")
            action = ev.get("action", "click_left")
            if action not in IMAGE_ACTIONS:
                raise MacroFormatError(f"{where} có hành động hình ảnh không hợp lệ.")
            on_fail = ev.get("on_fail", "stop")
            if on_fail not in IMAGE_FAIL_MODES:
                raise MacroFormatError(f"{where} có chế độ xử lý khi không thấy hình không hợp lệ.")
            on_found = ev.get("on_found", "next")
            if on_found not in IMAGE_FOUND_MODES:
                raise MacroFormatError(f"{where} có nhánh xử lý khi tìm thấy hình không hợp lệ.")
            out["img"] = img_b64
            out["label"] = str(ev.get("label") or "")[:80]
            out["w"] = max(1, int(ev.get("w", 1)))
            out["h"] = max(1, int(ev.get("h", 1)))
            out["action"] = action
            out["conf"] = round(min(max(float(ev.get("conf", 0.85)), 0.5), 1.0), 2)
            out["timeout"] = round(min(max(float(ev.get("timeout", 10.0)), 0.0), 300.0), 1)
            found_delay = round(min(max(float(ev.get("found_delay", 0.0)), 0.0), 300.0), 2)
            if found_delay > 0:
                out["found_delay"] = found_delay
            out["on_fail"] = on_fail
            if on_found != "next":
                out["on_found"] = on_found
            if on_found == "jump":
                out["found_step"] = max(1, int(ev.get("found_step", 1)))
            elif on_found == "run_macro":
                fm = str(ev.get("found_macro") or "").strip()
                if not fm:
                    raise MacroFormatError(f"{where} thiếu macro đích khi tìm thấy hình.")
                out["found_macro"] = fm[:64]
                if ev.get("found_macro_name"):
                    out["found_macro_name"] = str(ev["found_macro_name"])[:120]
            if on_fail == "jump":
                out["fail_step"] = max(1, int(ev.get("fail_step", 1)))
            elif on_fail == "run_macro":
                xm = str(ev.get("fail_macro") or "").strip()
                if not xm:
                    raise MacroFormatError(f"{where} thiếu macro đích khi không thấy hình.")
                out["fail_macro"] = xm[:64]
                if ev.get("fail_macro_name"):
                    out["fail_macro_name"] = str(ev["fail_macro_name"])[:120]
            if ev.get("wait_forever"):
                out["wait_forever"] = True
            reg = ev.get("region")
            if isinstance(reg, list) and len(reg) == 4:
                rw, rh = int(reg[2]), int(reg[3])
                if rw > 0 and rh > 0:
                    out["region"] = [int(reg[0]), int(reg[1]), rw, rh]
        if t == "goto":
            mode = ev.get("mode", "jump")
            if mode not in GOTO_MODES:
                raise MacroFormatError(f"{where} có chế độ chuyển bước không hợp lệ.")
            out["mode"] = mode
            if mode == "jump":
                out["step"] = max(1, int(ev.get("step", 1)))
            elif mode == "run_macro":
                mid = str(ev.get("macro") or "").strip()
                if not mid:
                    raise MacroFormatError(f"{where} thiếu macro đích cần chạy.")
                out["macro"] = mid[:64]
                if ev.get("macro_name"):
                    out["macro_name"] = str(ev["macro_name"])[:120]
        if t == "app":
            exe = str(ev.get("exe") or "").strip()
            if not exe:
                raise MacroFormatError(f"{where} thiếu tên ứng dụng.")
            out["exe"] = exe[:120]
            out["title"] = str(ev.get("title") or "")[:120]
            out["cls"] = str(ev.get("cls") or "")[:80]
        if t == "text":
            txt = str(ev.get("text") or "")
            if not txt:
                raise MacroFormatError(f"{where} thiếu nội dung văn bản cần gõ.")
            out["text"] = txt[:4000]
            if ev.get("enter"):
                out["enter"] = True
    except (KeyError, TypeError, ValueError) as exc:
        if isinstance(exc, MacroFormatError):
            raise
        raise MacroFormatError(f"{where} thiếu hoặc sai dữ liệu.") from exc
    return out


def format_duration(ms: float) -> str:
    """12345 ms -> '00:12.3' ; trên một giờ -> '1:02:03'."""
    total = max(0.0, ms) / 1000.0
    hours, rem = divmod(int(total), 3600)
    minutes, seconds = divmod(rem, 60)
    tenths = int((total - int(total)) * 10)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}.{tenths}"


def format_seconds_vi(ms: float) -> str:
    s = ms / 1000.0
    text = f"{s:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") + " giây"


class Annotator:
    """Sinh nhãn hiển thị cho từng thao tác (tính tăng dần, O(1) mỗi thao tác).

    Ghép tổ hợp phím (Ctrl + C), nhận biết nhấp đúp và thời gian giữ chuột.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.elapsed = 0.0
        self._mods: dict[int, str] = {}
        self._down_at: dict[str, float] = {}
        self._last_click: tuple[float, int, int] | None = None
        self._dbl_ms = float(w.user32.GetDoubleClickTime() or 500)

    def annotate(self, ev: dict) -> tuple[float, str, str]:
        self.elapsed += float(ev.get("d", 0.0))
        t = ev["t"]
        now = self.elapsed
        if t == "move":
            return now, "Di chuyển chuột", f"Đưa chuột tới ({ev['x']}, {ev['y']})"
        if t == "md":
            b = ev.get("b", "left")
            self._down_at[b] = now
            detail = "Nhấn giữ nút"
            if b == "left":
                last = self._last_click
                if last and now - last[0] <= self._dbl_ms and abs(ev["x"] - last[1]) <= 4 and abs(ev["y"] - last[2]) <= 4:
                    detail = "Nhấp đúp (lần nhấn thứ hai)"
                    self._last_click = None
                else:
                    self._last_click = (now, ev["x"], ev["y"])
            return now, f"Nhấn chuột {BUTTON_NAMES.get(b, b)}", detail
        if t == "mu":
            b = ev.get("b", "left")
            held = now - self._down_at.pop(b, now)
            detail = "Thả nút" if held < 300 else f"Thả nút sau khi giữ {format_seconds_vi(held)}"
            return now, f"Thả chuột {BUTTON_NAMES.get(b, b)}", detail
        if t == "wheel":
            delta = int(ev.get("delta", 0))
            steps = abs(delta) / 120
            amount = f"{steps:g}".replace(".", ",")
            if ev.get("h"):
                direction = "sang phải" if delta > 0 else "sang trái"
            else:
                direction = "lên" if delta > 0 else "xuống"
            return now, "Cuộn chuột", f"Cuộn {direction} {amount} nấc"
        if t == "kd":
            vk = ev["vk"]
            name = vk_name(vk)
            if vk in MODIFIER_VKS:
                self._mods[vk] = MODIFIER_SHORT.get(vk, name)
                return now, "Nhấn phím", name
            combo = []
            for label in self._mods.values():
                if label not in combo:
                    combo.append(label)
            text = " + ".join(combo + [name]) if combo else name
            return now, "Nhấn phím", text
        if t == "ku":
            self._mods.pop(ev["vk"], None)
            return now, "Thả phím", vk_name(ev["vk"])
        if t == "wait":
            return now, "Thời gian chờ", f"Chờ {format_seconds_vi(float(ev.get('d', 0)))}"
        if t == "img":
            label = ev.get("label") or f"Ảnh {ev.get('w', '?')}×{ev.get('h', '?')}"
            act_key = ev.get("action", "click_left")
            act = IMAGE_ACTIONS.get(act_key, "Nhấp chuột trái")
            conf = int(round(float(ev.get("conf", 0.85)) * 100))
            reg_txt = ", trong vùng" if ev.get("region") else ""

            branches: list[str] = []
            on_found = ev.get("on_found", "next")
            if on_found == "jump":
                branches.append(f"Thấy → bước {ev.get('found_step', 1)}")
            elif on_found == "run_macro":
                branches.append(f"Thấy → chạy “{ev.get('found_macro_name') or ev.get('found_macro', '')}”")
            elif on_found == "end_loop":
                branches.append("Thấy → hết vòng")
            elif on_found == "stop":
                branches.append("Thấy → dừng phát")

            on_fail = ev.get("on_fail", "stop")
            if not ev.get("wait_forever"):
                if on_fail == "jump":
                    branches.append(f"Không thấy → bước {ev.get('fail_step', 1)}")
                elif on_fail == "run_macro":
                    branches.append(f"Không thấy → chạy “{ev.get('fail_macro_name') or ev.get('fail_macro', '')}”")
                elif on_fail == "end_loop":
                    branches.append("Không thấy → hết vòng")

            branch_txt = f"  |  {' ; '.join(branches)}" if branches else ""
            fdelay = float(ev.get("found_delay", 0.0))
            fd_txt = f"đợi {format_seconds_vi(fdelay * 1000)} rồi " if fdelay > 0 else ""
            if ev.get("wait_forever"):
                if act_key == "wait_only":
                    extra = f", đợi {format_seconds_vi(fdelay * 1000)}" if fdelay > 0 else ""
                    return now, "Chờ hình ảnh", f"{label} → Chờ tới khi xuất hiện{extra} (≥{conf}%{reg_txt}){branch_txt}"
                return now, "Chờ hình ảnh", f"{label} → Chờ xuất hiện, {fd_txt}{act.lower()} (≥{conf}%{reg_txt}){branch_txt}"
            timeout = float(ev.get("timeout", 10.0))
            t_txt = "quét 1 lần" if timeout <= 0 else f"chờ {timeout:g}s"
            kind = "Rẽ nhánh ảnh" if branches else ("Chờ hình ảnh" if act_key == "wait_only" else "Tìm hình ảnh")
            act_desc = f"Đợi {format_seconds_vi(fdelay * 1000)} rồi {act.lower()}" if fdelay > 0 else act
            return now, kind, f"{label} → {act_desc} (≥{conf}%, {t_txt}{reg_txt}){branch_txt}"
        if t == "goto":
            mode = ev.get("mode", "jump")
            if mode == "jump":
                return now, "Chuyển bước", f"Nhảy tới bước số {ev.get('step', 1)}"
            if mode == "run_macro":
                return now, "Chạy macro con", f"Chạy macro “{ev.get('macro_name') or ev.get('macro', '')}”"
            if mode == "end_loop":
                return now, "End (Hết vòng)", "Kết thúc vòng lặp hiện tại (bỏ qua các bước phía dưới)"
            return now, "Dừng phát", "Dừng phát macro ngay tại đây"
        if t == "app":
            exe = ev.get("exe", "")
            title = ev.get("title", "")
            return now, "Ứng dụng", f"{exe} — {title}" if title else exe
        if t == "text":
            txt = str(ev.get("text", "")).replace("\n", " ↵ ")
            preview = txt if len(txt) <= 60 else txt[:57] + "…"
            suffix = " + Enter" if ev.get("enter") else ""
            return now, "Gõ văn bản", f"“{preview}”{suffix}"
        return now, t, ""


def default_macro_name() -> str:
    return "Macro " + time.strftime("%d/%m %H:%M:%S")
