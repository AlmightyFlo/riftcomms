from __future__ import annotations

import base64
import ctypes
import io
import json
import logging
from pathlib import Path
import sys
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

# Enable Per-Monitor V2 DPI awareness on Windows so 125%/150%/200% scaling on 4K/1440p
# displays never shifts window/minimap coordinates.
if sys.platform == "win32":
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


@dataclass
class CaptureResult:
    jpeg_bytes: bytes | None
    status: str
    is_valid_game_frame: bool
    window_found: bool = False


def list_monitors() -> list[dict[str, Any]]:
    """Lists available physical monitors with resolution and primary flag."""
    try:
        import mss

        with mss.MSS() as sct:
            result: list[dict[str, Any]] = []
            for idx, mon in enumerate(sct.monitors):
                if idx == 0:
                    continue  # Skip virtual combined bounding monitor
                w = int(mon.get("width", 0))
                h = int(mon.get("height", 0))
                primary = bool(mon.get("is_primary", idx == 1))
                label = f"Monitor {idx} ({w}×{h}{' Primary' if primary else ''})"
                result.append(
                    {
                        "index": idx,
                        "width": w,
                        "height": h,
                        "left": int(mon.get("left", 0)),
                        "top": int(mon.get("top", 0)),
                        "is_primary": primary,
                        "label": label,
                    }
                )
            return result
    except Exception as exc:
        logger.debug("list_monitors failed: %s", exc)
        return []


def _find_league_window() -> tuple[int, tuple[int, int, int, int], bool, bool]:
    """Finds the active League of Legends match window on Windows.

    Returns `(hwnd, (left, top, right, bottom), is_minimized, is_foreground)`.
    """
    if sys.platform != "win32":
        return 0, (0, 0, 0, 0), False, False

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.FindWindowW(None, "League of Legends (TM) Client")
    if not hwnd:
        return 0, (0, 0, 0, 0), False, False

    if not user32.IsWindowVisible(hwnd):
        return 0, (0, 0, 0, 0), False, False

    is_minimized = bool(user32.IsIconic(hwnd))
    is_foreground = int(user32.GetForegroundWindow()) == int(hwnd)

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return int(hwnd), (rect.left, rect.top, rect.right, rect.bottom), is_minimized, is_foreground


def _capture_window_printwindow(hwnd: int, width: int, height: int) -> Image.Image | None:
    """Captures a Windows HWND directly via Win32 PrintWindow (PW_RENDERFULLCONTENT).

    Works on Borderless League windows even when another window (like RiftComms
    in a browser on the same monitor) is sitting on top of League.
    """
    if sys.platform != "win32" or width <= 0 or height <= 0:
        return None

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    PW_RENDERFULLCONTENT = 0x00000002
    DIB_RGB_COLORS = 0
    BI_RGB = 0

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    hwnd_dc = user32.GetWindowDC(hwnd)
    if not hwnd_dc:
        return None

    mfc_dc = gdi32.CreateCompatibleDC(hwnd_dc)
    bitmap = gdi32.CreateCompatibleBitmap(hwnd_dc, width, height)
    old_obj = gdi32.SelectObject(mfc_dc, bitmap)

    try:
        ok = user32.PrintWindow(hwnd, mfc_dc, PW_RENDERFULLCONTENT)
        if not ok:
            return None

        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = width
        bmi.bmiHeader.biHeight = -height  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB

        buf_size = width * height * 4
        buf = ctypes.create_string_buffer(buf_size)
        lines = gdi32.GetDIBits(mfc_dc, bitmap, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
        if lines == 0:
            return None

        return Image.frombuffer("RGB", (width, height), buf.raw, "raw", "BGRX", 0, 1).copy()
    except Exception as exc:
        logger.debug("PrintWindow capture error: %s", exc)
        return None
    finally:
        gdi32.SelectObject(mfc_dc, old_obj)
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(mfc_dc)
        user32.ReleaseDC(hwnd, hwnd_dc)


def _is_mostly_black(img: Image.Image) -> bool:
    """Detects blank/black frames caused by Exclusive Fullscreen blocking DWM capture."""
    small = img.resize((32, 32)).convert("L")
    pixels = list(small.getdata())
    avg = sum(pixels) / max(1, len(pixels))
    return avg < 4.0


def read_league_minimap_settings(league_install_path: str) -> tuple[float, bool, bool]:
    """Reads MinimapScale (0.0..3.0) and FlipMiniMap from League's PersistedSettings.json.

    Returns `(scale, flipped_left, found_file)`.
    """
    candidates = [
        Path(league_install_path) / "Config" / "PersistedSettings.json",
        Path(r"C:\Riot Games\League of Legends\Config\PersistedSettings.json"),
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
            scale = 1.0
            flipped = False
            for f in data.get("files") or []:
                for sec in f.get("sections") or []:
                    if sec.get("name") == "HUD":
                        for setting in sec.get("settings") or []:
                            name = setting.get("name")
                            val = setting.get("value")
                            if name == "MinimapScale" and val is not None:
                                scale = float(val)
                            elif name == "FlipMiniMap" and val is not None:
                                flipped = str(val).strip().lower() in ("1", "true")
            return max(0.0, min(3.0, scale)), flipped, True
        except Exception as exc:
            logger.debug("Could not parse PersistedSettings.json (%s): %s", path, exc)
    return 1.0, False, False


def compute_square_minimap_region(
    scale: float = 1.0,
    flipped_left: bool = False,
    aspect_w_over_h: float = 16.0 / 9.0,
) -> dict[str, float]:
    """Computes a true 1:1 square normalized bounding box for League's HUD minimap.

    In League of Legends, the minimap is a pixel square pinned to the bottom-right
    (or bottom-left if flipped). At scale 0.0 it is ~18.5% of screen height; at
    scale 1.0 (100%) ~29.5%; at scale 2.0 (200%) ~40.5%.
    """
    h_frac = max(0.16, min(0.48, 0.185 + 0.110 * max(0.0, min(2.6, scale))))
    w_frac = h_frac / max(1.0, aspect_w_over_h)
    margin_y = 0.006
    margin_x = 0.004

    bottom = round(1.0 - margin_y, 4)
    top = round(max(0.0, bottom - h_frac), 4)
    if flipped_left:
        left = round(margin_x, 4)
        right = round(min(1.0, left + w_frac), 4)
    else:
        right = round(1.0 - margin_x, 4)
        left = round(max(0.0, right - w_frac), 4)

    return {
        "minimap_region_left": left,
        "minimap_region_top": top,
        "minimap_region_right": right,
        "minimap_region_bottom": bottom,
    }


def auto_fit_minimap_region(league_install_path: str, monitor_index: int = 1) -> dict[str, Any]:
    """Auto-calculates the exact minimap box from League's config + live window/monitor aspect ratio."""
    scale, flipped, found = read_league_minimap_settings(league_install_path)

    aspect = 16.0 / 9.0
    hwnd, rect, is_min, _ = _find_league_window()
    if hwnd and not is_min:
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        if w >= 640 and h >= 360:
            aspect = w / h
    else:
        mons = list_monitors()
        mon = next((m for m in mons if m["index"] == monitor_index), mons[0] if mons else None)
        if mon and mon["height"] > 0:
            aspect = mon["width"] / mon["height"]

    region = compute_square_minimap_region(scale=scale, flipped_left=flipped, aspect_w_over_h=aspect)
    return {
        "found_config": found,
        "minimap_scale": scale,
        "flipped_left": flipped,
        "aspect": round(aspect, 3),
        **region,
    }


class MinimapCapturer:
    """Captures the League minimap safely via Win32 window capture or OS display capture (`mss`)
    and builds dual-frame annotated motion composites (`T-6s` vs `NOW`) for Gemini Vision.

    Never touches game memory, processes, or DirectX hooks.
    """

    def __init__(self) -> None:
        self._history: deque[tuple[float, Image.Image]] = deque(maxlen=12)

    def capture_frame(
        self,
        capture_mode: str = "auto_league",
        monitor_index: int = 1,
        left_norm: float = 0.845,
        top_norm: float = 0.735,
        right_norm: float = 0.995,
        bottom_norm: float = 0.995,
        preview_size: int = 320,
        quality: int = 78,
    ) -> CaptureResult:
        left_n = max(0.0, min(0.95, left_norm))
        top_n = max(0.0, min(0.95, top_norm))
        right_n = max(0.05, min(1.0, right_norm))
        bottom_n = max(0.05, min(1.0, bottom_norm))

        # Mode 1: Auto-target the League of Legends match window directly
        if capture_mode == "auto_league":
            hwnd, rect, is_min, is_fg = _find_league_window()
            if not hwnd:
                return CaptureResult(
                    jpeg_bytes=None,
                    status="Waiting for League match window (not capturing desktop).",
                    is_valid_game_frame=False,
                    window_found=False,
                )

            if is_min:
                return CaptureResult(
                    jpeg_bytes=None,
                    status="League window is minimized — switch League Video Mode to Borderless so capture stays live.",
                    is_valid_game_frame=False,
                    window_found=True,
                )

            w_left, w_top, w_right, w_bottom = rect
            win_w = w_right - w_left
            win_h = w_bottom - w_top
            if win_w < 300 or win_h < 200:
                return CaptureResult(
                    jpeg_bytes=None,
                    status="League window too small or minimized.",
                    is_valid_game_frame=False,
                    window_found=True,
                )

            cropped: Image.Image | None = None
            method = ""

            # If League is in foreground, mss directly on the exact League window rect is fastest
            if is_fg:
                cropped = self._grab_mss_region(
                    w_left + int(win_w * left_n),
                    w_top + int(win_h * top_n),
                    max(32, int(win_w * (right_n - left_n))),
                    max(32, int(win_h * (bottom_n - top_n))),
                )
                method = "Direct Screen"

            # If League is behind another window (e.g., single monitor Alt-Tab) or foreground grab was black,
            # use PrintWindow(PW_RENDERFULLCONTENT) to capture the League window itself instead of desktop!
            if cropped is None or _is_mostly_black(cropped):
                full_win = _capture_window_printwindow(hwnd, win_w, win_h)
                if full_win is not None:
                    box = (
                        int(win_w * left_n),
                        int(win_h * top_n),
                        max(int(win_w * left_n) + 32, int(win_w * right_n)),
                        max(int(win_h * top_n) + 32, int(win_h * bottom_n)),
                    )
                    cropped = full_win.crop(box)
                    method = "Window Capture"

            if cropped is None or _is_mostly_black(cropped):
                return CaptureResult(
                    jpeg_bytes=None,
                    status="Black frame detected — set League Video → Window Mode to Borderless (Exclusive Fullscreen blocks OS capture).",
                    is_valid_game_frame=False,
                    window_found=True,
                )

            cropped.thumbnail((preview_size, preview_size), Image.Resampling.LANCZOS)
            self._history.append((time.monotonic(), cropped.copy()))
            jpeg = self._encode_jpeg(cropped, quality)
            return CaptureResult(
                jpeg_bytes=jpeg,
                status=f"Locked to League Window ({win_w}×{win_h} • {method})",
                is_valid_game_frame=True,
                window_found=True,
            )

        # Mode 2: Explicit Monitor crop
        monitors = list_monitors()
        if not monitors:
            return CaptureResult(
                jpeg_bytes=None,
                status="No display monitors available for capture.",
                is_valid_game_frame=False,
            )

        target = next((m for m in monitors if m["index"] == monitor_index), monitors[0])
        m_left = target["left"] + int(target["width"] * left_n)
        m_top = target["top"] + int(target["height"] * top_n)
        m_w = max(32, int(target["width"] * (right_n - left_n)))
        m_h = max(32, int(target["height"] * (bottom_n - top_n)))

        cropped = self._grab_mss_region(m_left, m_top, m_w, m_h)
        if cropped is None:
            return CaptureResult(
                jpeg_bytes=None,
                status="Monitor capture failed.",
                is_valid_game_frame=False,
            )

        cropped.thumbnail((preview_size, preview_size), Image.Resampling.LANCZOS)
        self._history.append((time.monotonic(), cropped.copy()))
        return CaptureResult(
            jpeg_bytes=self._encode_jpeg(cropped, quality),
            status=f"Capturing {target['label']}",
            is_valid_game_frame=True,
            window_found=True,
        )

    def _grab_mss_region(self, left: int, top: int, width: int, height: int) -> Image.Image | None:
        try:
            import mss

            with mss.MSS() as sct:
                raw = sct.grab({"left": left, "top": top, "width": width, "height": height})
                return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        except Exception as exc:
            logger.debug("mss grab failed: %s", exc)
            return None

    @staticmethod
    def _encode_jpeg(img: Image.Image, quality: int = 78) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()

    def build_vision_composite(self, active_team: str = "ORDER", quality: int = 82) -> bytes | None:
        """Builds an annotated side-by-side (`T-Ns` vs `NOW`) minimap composite so
        Gemini can read movement vectors, roams, collapses, and pushing waves.
        """
        if not self._history:
            return None

        now_ts, now_img = self._history[-1]
        # Ignore stale frames older than 12s (e.g., if user minimized League)
        if (time.monotonic() - now_ts) > 12.0:
            return None

        prev_img: Image.Image | None = None
        prev_age = 0
        for ts, img in self._history:
            age = now_ts - ts
            if 4.0 <= age <= 12.0:
                prev_img = img
                prev_age = int(round(age))
                break

        team_banner = (
            "YOU=BLUE TEAM (BASE BOTTOM-LEFT) | ENEMY=RED (TOP-RIGHT)"
            if active_team == "ORDER"
            else "YOU=RED TEAM (BASE TOP-RIGHT) | ENEMY=BLUE (BOTTOM-LEFT)"
        )

        header_h = 26
        w, h = now_img.size

        if prev_img is not None:
            gap = 6
            canvas = Image.new("RGB", (w * 2 + gap, h + header_h), (12, 16, 23))
            draw = ImageDraw.Draw(canvas)
            draw.text((8, 6), f"T-{prev_age}s   |   {team_banner}", fill=(200, 230, 240))
            draw.text((w + gap + 8, 6), "NOW (COMPARE MOVEMENT / WAVES)", fill=(56, 220, 245))
            canvas.paste(prev_img, (0, header_h))
            canvas.paste(now_img, (w + gap, header_h))
        else:
            canvas = Image.new("RGB", (w, h + header_h), (12, 16, 23))
            draw = ImageDraw.Draw(canvas)
            draw.text((6, 6), team_banner[:44], fill=(56, 220, 245))
            canvas.paste(now_img, (0, header_h))

        return self._encode_jpeg(canvas, quality)

    def latest_frame(self, max_age: float = 4.0) -> Image.Image | None:
        """Most recent captured minimap frame, or None if stale."""
        if not self._history:
            return None
        ts, img = self._history[-1]
        if (time.monotonic() - ts) > max_age:
            return None
        return img

    def clear_history(self) -> None:
        self._history.clear()

    @staticmethod
    def to_data_uri_b64(jpeg_bytes: bytes | None) -> str | None:
        if not jpeg_bytes:
            return None
        return base64.b64encode(jpeg_bytes).decode("ascii")
