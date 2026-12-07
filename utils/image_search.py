"""Chụp màn hình đa màn hình bằng Windows GDI và tìm kiếm hình ảnh tốc độ cao.

Kỹ thuật tối ưu độ chính xác & tốc độ:
1. ScreenGrabber tái sử dụng bộ đệm GDI (DC/Bitmap/NumPy) -> gần như 0 cấp phát RAM khi quét liên tục.
2. Image Pyramid (Coarse-to-Fine 2 tầng):
   - Tầng thô (thu nhỏ 2×): tính tương quan 3 kênh màu RGB bằng FFT + bảng tổng tiền tố,
     chọn top ứng viên phân tách (NMS) nên không bỏ sót nút khác màu giữa nhiều nút giống hình dạng.
   - Tầng tinh (100% nguyên gốc): kiểm định cục bộ ±2 px bằng RGB ZNCC (3 kênh) + RGB RMS +
     giới hạn sai lệch từng kênh màu -> vừa nhanh (~50–100 ms ở 1080p) vừa cực kỳ chính xác.
"""
from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
from typing import Optional

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QImage

from utils import winapi as w

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.wintypes.DWORD),
        ("biWidth", ctypes.wintypes.LONG),
        ("biHeight", ctypes.wintypes.LONG),
        ("biPlanes", ctypes.wintypes.WORD),
        ("biBitCount", ctypes.wintypes.WORD),
        ("biCompression", ctypes.wintypes.DWORD),
        ("biSizeImage", ctypes.wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.wintypes.LONG),
        ("biYPelsPerMeter", ctypes.wintypes.LONG),
        ("biClrUsed", ctypes.wintypes.DWORD),
        ("biClrImportant", ctypes.wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.wintypes.DWORD * 3)]


w.user32.GetDC.argtypes = [ctypes.wintypes.HWND]
w.user32.GetDC.restype = ctypes.wintypes.HDC
w.user32.ReleaseDC.argtypes = [ctypes.wintypes.HWND, ctypes.wintypes.HDC]
w.user32.ReleaseDC.restype = ctypes.c_int
gdi32.CreateCompatibleDC.argtypes = [ctypes.wintypes.HDC]
gdi32.CreateCompatibleDC.restype = ctypes.wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = ctypes.wintypes.HBITMAP
gdi32.SelectObject.argtypes = [ctypes.wintypes.HDC, ctypes.wintypes.HGDIOBJ]
gdi32.SelectObject.restype = ctypes.wintypes.HGDIOBJ
gdi32.BitBlt.argtypes = [ctypes.wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.wintypes.DWORD]
gdi32.BitBlt.restype = ctypes.wintypes.BOOL
gdi32.GetDIBits.argtypes = [ctypes.wintypes.HDC, ctypes.wintypes.HBITMAP, ctypes.wintypes.UINT,
                            ctypes.wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), ctypes.wintypes.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [ctypes.wintypes.HGDIOBJ]
gdi32.DeleteObject.restype = ctypes.wintypes.BOOL
gdi32.DeleteDC.argtypes = [ctypes.wintypes.HDC]
gdi32.DeleteDC.restype = ctypes.wintypes.BOOL


class ScreenCaptureError(RuntimeError):
    """Không chụp được màn hình Windows."""


@dataclass
class MatchResult:
    x: int
    y: int
    width: int
    height: int
    score: float

    @property
    def center_x(self) -> int:
        return self.x + self.width // 2

    @property
    def center_y(self) -> int:
        return self.y + self.height // 2


class ScreenGrabber:
    """Bộ chụp màn hình tái sử dụng tài nguyên GDI để giảm tải CPU/RAM khi quét lặp."""

    def __init__(self) -> None:
        self._hdc_mem = None
        self._hbmp = None
        self._old = None
        self._size = (0, 0)
        self._buf: Optional[np.ndarray] = None
        self._bmi = BITMAPINFO()
        self._bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self._bmi.bmiHeader.biPlanes = 1
        self._bmi.bmiHeader.biBitCount = 32
        self._bmi.bmiHeader.biCompression = BI_RGB

    def _ensure_buffer(self, hdc_screen, vw: int, vh: int) -> None:
        if self._size == (vw, vh) and self._hdc_mem and self._hbmp and self._buf is not None:
            return
        self.close()
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, vw, vh)
        if not hdc_mem or not hbmp:
            if hbmp:
                gdi32.DeleteObject(hbmp)
            if hdc_mem:
                gdi32.DeleteDC(hdc_mem)
            raise ScreenCaptureError("Không tạo được bộ đệm chụp màn hình.")
        self._hdc_mem = hdc_mem
        self._hbmp = hbmp
        self._old = gdi32.SelectObject(hdc_mem, hbmp)
        self._size = (vw, vh)
        self._buf = np.empty((vh, vw, 4), dtype=np.uint8)
        self._bmi.bmiHeader.biWidth = vw
        self._bmi.bmiHeader.biHeight = -vh  # top-down

    def capture(self, region: Optional[tuple[int, int, int, int]] = None) -> tuple[np.ndarray, tuple[int, int, int, int]]:
        """Chụp toàn màn hình ảo hoặc chỉ đúng vùng `region=(x, y, w, h)` để siêu nhanh."""
        vx, vy, vw, vh = w.virtual_screen()
        if region is not None:
            rx, ry, rw, rh = region
            x1 = max(vx, min(vx + vw - 1, int(rx)))
            y1 = max(vy, min(vy + vh - 1, int(ry)))
            x2 = max(x1 + 1, min(vx + vw, int(rx + rw)))
            y2 = max(y1 + 1, min(vy + vh, int(ry + rh)))
            vx, vy, vw, vh = x1, y1, x2 - x1, y2 - y1

        hdc_screen = w.user32.GetDC(None)
        if not hdc_screen:
            raise ScreenCaptureError("Không lấy được ngữ cảnh màn hình Windows.")
        try:
            self._ensure_buffer(hdc_screen, vw, vh)
            ok = gdi32.BitBlt(self._hdc_mem, 0, 0, vw, vh, hdc_screen, vx, vy, SRCCOPY | CAPTUREBLT)
            if not ok:
                raise ScreenCaptureError("Windows không cho phép chụp màn hình lúc này (màn hình đang khóa hoặc UAC).")
            lines = gdi32.GetDIBits(
                self._hdc_mem, self._hbmp, 0, vh, self._buf.ctypes.data, ctypes.byref(self._bmi), DIB_RGB_COLORS,
            )
            if lines == 0:
                raise ScreenCaptureError("Không đọc được dữ liệu ảnh màn hình.")
            # BGRA -> RGB (bản sao liên tục an toàn cho xử lý song song)
            rgb = np.ascontiguousarray(self._buf[:, :, 2::-1])
            return rgb, (vx, vy, vw, vh)
        finally:
            w.user32.ReleaseDC(None, hdc_screen)

    def close(self) -> None:
        if self._old and self._hdc_mem:
            gdi32.SelectObject(self._hdc_mem, self._old)
        if self._hbmp:
            gdi32.DeleteObject(self._hbmp)
        if self._hdc_mem:
            gdi32.DeleteDC(self._hdc_mem)
        self._hdc_mem = None
        self._hbmp = None
        self._old = None
        self._size = (0, 0)
        self._buf = None

    def __enter__(self) -> "ScreenGrabber":
        return self

    def __exit__(self, *_):
        self.close()


def capture_virtual_screen() -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Chụp toàn bộ màn hình ảo (mọi màn hình) -> (mảng RGB uint8 [H,W,3], (vx, vy, vw, vh))."""
    with ScreenGrabber() as grabber:
        return grabber.capture()


# --- Toán học so khớp hình ảnh 3 kênh + Image Pyramid -------------------------
def _window_sums(arr: np.ndarray, th: int, tw: int) -> np.ndarray:
    """Tổng các cửa sổ trượt (th, tw) bằng bảng tổng tiền tố O(HW)."""
    cs = np.pad(arr, ((1, 0), (1, 0)), mode="constant").cumsum(axis=0).cumsum(axis=1)
    return cs[th:, tw:] - cs[:-th, tw:] - cs[th:, :-tw] + cs[:-th, :-tw]


def _next_fast_len(n: int) -> int:
    """Số nhỏ nhất >= n có dạng 2^a * 3^b * 5^c để FFT chạy nhanh."""
    if n <= 1:
        return 1
    best = 1 << (n - 1).bit_length()
    p5 = 1
    while p5 < best:
        p35 = p5
        while p35 < best:
            v = p35
            while v < n:
                v <<= 1
            if v < best:
                best = v
            p35 *= 3
        p5 *= 5
    return best


def _downsample2(rgb: np.ndarray) -> np.ndarray:
    """Thu nhỏ 2× siêu nhanh bằng trung bình 2 điểm chéo trong khối 2×2 (giữ đủ màu & chống răng cưa)."""
    h = (rgb.shape[0] // 2) * 2
    w_px = (rgb.shape[1] // 2) * 2
    a = rgb[0:h:2, 0:w_px:2].astype(np.float32)
    a += rgb[1:h:2, 1:w_px:2]
    a *= 0.5
    return a


def _rgb_ncc_map(screen_f: np.ndarray, tpl_f: np.ndarray) -> np.ndarray:
    """Tính bản đồ ZNCC 3 kênh RGB bằng FFT + bảng tổng tiền tố.

    So khớp đồng thời cả cấu trúc lẫn sắc độ của cả 3 kênh R, G, B -> không bị
    đánh lừa khi hai nút khác màu có độ sáng xám giống nhau.
    """
    sh, sw, _ = screen_f.shape
    th, tw, _ = tpl_f.shape
    n_pix = float(th * tw)
    fh = _next_fast_len(sh)
    fw = _next_fast_len(sw)

    # Zero-mean trên từng kênh của ảnh mẫu
    t_mean = tpl_f.mean(axis=(0, 1), keepdims=True)
    t_zero = tpl_f - t_mean
    t_norm2 = float(np.sum(t_zero * t_zero))
    if t_norm2 < 1e-3:
        diff = np.abs(screen_f - t_mean).mean(axis=2)
        mae = _window_sums(diff.astype(np.float64), th, tw) / n_pix
        return np.clip(1.0 - mae / 255.0, 0.0, 1.0)

    # Tương quan 3 kênh cộng gộp trong miền tần số (1 lần irfft2) + 1 lần _window_sums cho tổng bình phương 3 kênh
    f_s = np.fft.rfft2(screen_f, s=(fh, fw), axes=(0, 1))
    f_t = np.fft.rfft2(t_zero[::-1, ::-1, :], s=(fh, fw), axes=(0, 1))
    corr = np.fft.irfft2((f_s * f_t).sum(axis=2), s=(fh, fw))[th - 1:sh, tw - 1:sw]

    s_sq = np.einsum("ijk,ijk->ij", screen_f, screen_f, dtype=np.float64)
    var_total = _window_sums(s_sq, th, tw)
    for c in range(3):
        s1 = _window_sums(screen_f[:, :, c].astype(np.float64), th, tw)
        var_total -= (s1 * s1) / n_pix
    np.maximum(var_total, 0.0, out=var_total)

    denom = np.sqrt(var_total * t_norm2)
    with np.errstate(divide="ignore", invalid="ignore"):
        ncc = np.where(denom > 1e-3, corr / denom, 0.0)
    return ncc


def _exact_patch_score(patch_f: np.ndarray, tpl_f: np.ndarray, t_zero: np.ndarray,
                       t_norm: float, t_mean_rgb: np.ndarray) -> float:
    """Chấm điểm chính xác 3 kênh RGB tại một vị trí cụ thể ở độ phân giải gốc.

    Kết hợp:
      - ZNCC 3 kênh (độ giống cấu trúc & sắc độ)
      - RGB RMS similarity (độ gần màu từng pixel, chặt hơn MAE)
      - Kiểm tra sai lệch trung bình từng kênh màu (chặn tuyệt đối nhầm màu nút)
    """
    diff = patch_f - tpl_f
    rms_sim = 1.0 - float(np.sqrt(np.mean(diff * diff))) / 255.0
    # Sai lệch màu trung bình lớn nhất giữa 3 kênh R, G, B
    p_mean_rgb = patch_f.mean(axis=(0, 1))
    chan_sim = 1.0 - float(np.max(np.abs(p_mean_rgb - t_mean_rgb))) / 255.0

    if t_norm < 1e-3:
        return min(1.0, max(0.0, min(rms_sim, chan_sim)))

    p_zero = patch_f - p_mean_rgb
    p_norm = float(np.sqrt(np.sum(p_zero * p_zero)))
    if p_norm < 1e-3:
        return 0.0
    zncc = float(np.sum(p_zero * t_zero)) / (p_norm * t_norm)
    return min(1.0, max(0.0, min(zncc, rms_sim, chan_sim)))


def _pick_nms_peaks(score_map: np.ndarray, k: int, radius_y: int, radius_x: int, min_val: float) -> list[tuple[int, int, float]]:
    """Chọn tối đa k đỉnh cục bộ tách biệt nhau (Non-Maximum Suppression) để không dồn vào 1 vùng."""
    h, w_px = score_map.shape
    flat = score_map.ravel()
    pool = min(flat.size, max(k * 16, 128))
    if pool < flat.size:
        cand_idx = np.argpartition(flat, -pool)[-pool:]
        cand_idx = cand_idx[np.argsort(flat[cand_idx])[::-1]]
    else:
        cand_idx = np.argsort(flat)[::-1]

    peaks: list[tuple[int, int, float]] = []
    for idx in cand_idx:
        val = float(flat[idx])
        if val < min_val:
            break
        ry, rx = divmod(int(idx), w_px)
        too_close = False
        for py, px, _ in peaks:
            if abs(ry - py) <= radius_y and abs(rx - px) <= radius_x:
                too_close = True
                break
        if not too_close:
            peaks.append((ry, rx, val))
            if len(peaks) >= k:
                break
    return peaks


def find_template(
    screen_rgb: np.ndarray,
    template_rgb: np.ndarray,
    confidence: float = 0.85,
    screen_origin: tuple[int, int] = (0, 0),
    region: Optional[tuple[int, int, int, int]] = None,
) -> Optional[MatchResult]:
    """Tìm ảnh mẫu trong ảnh màn hình (hoặc trong vùng region=(x, y, w, h)).

    Dùng Image Pyramid 2 tầng cho ảnh lớn và kiểm định tinh 3 kênh RGB ở độ phân giải gốc.
    Trả về MatchResult có tọa độ màn hình thật nếu đạt ngưỡng confidence, ngược lại None.
    """
    sh, sw = screen_rgb.shape[:2]
    ox, oy = screen_origin
    if region is not None:
        rx, ry, rw, rh = region
        x1 = max(0, min(sw, int(rx) - ox))
        y1 = max(0, min(sh, int(ry) - oy))
        x2 = max(x1, min(sw, int(rx + rw) - ox))
        y2 = max(y1, min(sh, int(ry + rh) - oy))
        screen_rgb = screen_rgb[y1:y2, x1:x2]
        ox += x1
        oy += y1
        sh, sw = screen_rgb.shape[:2]

    th, tw = template_rgb.shape[:2]
    if th == 0 or tw == 0 or th > sh or tw > sw:
        return None

    confidence = min(max(float(confidence), 0.1), 1.0)
    t_f = template_rgb.astype(np.float32)
    t_mean_rgb = t_f.mean(axis=(0, 1))
    t_zero = t_f - t_mean_rgb
    t_norm = float(np.sqrt(np.sum(t_zero * t_zero)))

    # Xác định dùng 2-tầng pyramid (nhanh gấp 4–6× trên 1080p) hay quét trực tiếp (ảnh nhỏ/vùng nhỏ).
    use_pyramid = (sh >= 360 and sw >= 360 and th >= 16 and tw >= 16 and t_norm >= 1e-3)

    best: Optional[MatchResult] = None
    best_score = -1.0

    if use_pyramid:
        s_half = _downsample2(screen_rgb)
        t_half = _downsample2(template_rgb)
        coarse_map = _rgb_ncc_map(s_half, t_half)
        # Ngưỡng nới ở tầng thô để không bỏ sót ảnh có nhiễu hoặc chi tiết mảnh
        coarse_min = max(0.35, confidence - 0.25)
        rad_y = max(2, t_half.shape[0] // 3)
        rad_x = max(2, t_half.shape[1] // 3)
        peaks = _pick_nms_peaks(coarse_map, k=20, radius_y=rad_y, radius_x=rad_x, min_val=coarse_min)

        max_y = sh - th
        max_x = sw - tw
        checked: set[tuple[int, int]] = set()
        for py, px, _ in peaks:
            cy, cx = py * 2, px * 2
            y0, y1 = max(0, cy - 2), min(max_y, cy + 2)
            x0, x1 = max(0, cx - 2), min(max_x, cx + 2)
            for ry in range(y0, y1 + 1):
                for rx in range(x0, x1 + 1):
                    if (ry, rx) in checked:
                        continue
                    checked.add((ry, rx))
                    patch = screen_rgb[ry:ry + th, rx:rx + tw].astype(np.float32)
                    sc = _exact_patch_score(patch, t_f, t_zero, t_norm, t_mean_rgb)
                    if sc > best_score:
                        best_score = sc
                        best = MatchResult(ox + rx, oy + ry, tw, th, sc)
                        if best_score >= 0.998:
                            return best
        if best and best.score >= confidence:
            return best
        # Nếu tầng thô không đủ ngưỡng trên vùng vừa, không chạy lại toàn màn hình (đã quét đủ 20 đỉnh RGB).
        return None

    # Quét trực tiếp ở độ phân giải gốc (ảnh nhỏ, vùng tìm kiếm nhỏ, hoặc ảnh đơn sắc).
    s_f = screen_rgb.astype(np.float32)
    full_map = _rgb_ncc_map(s_f, t_f)
    peaks = _pick_nms_peaks(full_map, k=12, radius_y=max(1, th // 4), radius_x=max(1, tw // 4),
                            min_val=max(0.3, confidence - 0.15))
    for ry, rx, _ in peaks:
        patch = s_f[ry:ry + th, rx:rx + tw]
        sc = _exact_patch_score(patch, t_f, t_zero, t_norm, t_mean_rgb)
        if sc > best_score:
            best_score = sc
            best = MatchResult(ox + rx, oy + ry, tw, th, sc)
    if best and best.score >= confidence:
        return best
    return None


def find_on_screen(
    template_rgb: np.ndarray,
    confidence: float = 0.85,
    region: Optional[tuple[int, int, int, int]] = None,
    grabber: Optional[ScreenGrabber] = None,
) -> Optional[MatchResult]:
    """Chụp màn hình hiện tại (hoặc chỉ chụp đúng `region`) và tìm ảnh mẫu."""
    if grabber is not None:
        screen_rgb, (vx, vy, _, _) = grabber.capture(region=region)
        # Đã cắt đúng region lúc BitBlt nên không cần cắt lại trong find_template.
        return find_template(screen_rgb, template_rgb, confidence=confidence, screen_origin=(vx, vy), region=None)
    with ScreenGrabber() as g:
        screen_rgb, (vx, vy, _, _) = g.capture(region=region)
        return find_template(screen_rgb, template_rgb, confidence=confidence, screen_origin=(vx, vy), region=None)


# --- Chuyển đổi ảnh <-> base64 PNG (dùng QImage có sẵn, không cần Pillow) -----
def _qimage_to_rgb(qimg: QImage) -> np.ndarray:
    if qimg.isNull():
        raise ValueError("Dữ liệu hình ảnh không hợp lệ.")
    img = qimg.convertToFormat(QImage.Format_RGB888)
    w_px, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    raw = np.frombuffer(img.constBits(), dtype=np.uint8).reshape((h, bpl))
    # Bắt buộc copy sang bộ nhớ riêng của NumPy trước khi đối tượng QImage cục bộ bị hủy.
    return np.array(raw[:, :w_px * 3].reshape((h, w_px, 3)), dtype=np.uint8, copy=True)


def png_bytes_to_base64(png_bytes: bytes) -> str:
    return base64.b64encode(png_bytes).decode("ascii")


def array_to_base64(rgb: np.ndarray) -> tuple[str, int, int]:
    rgb_c = np.ascontiguousarray(rgb, dtype=np.uint8)
    h, w_px, _ = rgb_c.shape
    raw_bytes = rgb_c.tobytes()
    qimg = QImage(raw_bytes, w_px, h, w_px * 3, QImage.Format_RGB888).copy()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    qimg.save(buf, "PNG")
    return png_bytes_to_base64(bytes(buf.data())), w_px, h


def file_to_base64(path: str) -> tuple[str, int, int]:
    qimg = QImage(path)
    rgb = _qimage_to_rgb(qimg)
    return array_to_base64(rgb)


def base64_to_array(b64: str) -> np.ndarray:
    raw = base64.b64decode(b64)
    qimg = QImage.fromData(QByteArray(raw))
    return _qimage_to_rgb(qimg)
