from __future__ import annotations

import base64
import io
import logging
import time
from collections import deque

from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)


class MinimapCapturer:
    """Captures the minimap crop via standard OS display capture (`mss`) and builds
    dual-frame annotated motion composites (`T-6s` vs `NOW`) for Gemini Vision.

    Never touches game memory, processes, or DirectX hooks.
    """

    def __init__(self) -> None:
        # Ring buffer of (monotonic_ts, PIL.Image) for movement/roam comparison
        self._history: deque[tuple[float, Image.Image]] = deque(maxlen=12)

    def capture_frame(
        self,
        monitor_index: int = 1,
        left_norm: float = 0.845,
        top_norm: float = 0.735,
        right_norm: float = 0.995,
        bottom_norm: float = 0.995,
        preview_size: int = 320,
        quality: int = 78,
    ) -> bytes | None:
        try:
            import mss
        except ImportError:
            logger.warning("mss is not installed; minimap capture unavailable")
            return None

        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                if monitor_index >= len(monitors):
                    monitor_index = 1 if len(monitors) > 1 else 0
                mon = monitors[monitor_index]

                left = int(mon["left"] + mon["width"] * max(0.0, min(0.95, left_norm)))
                top = int(mon["top"] + mon["height"] * max(0.0, min(0.95, top_norm)))
                right = int(mon["left"] + mon["width"] * max(0.05, min(1.0, right_norm)))
                bottom = int(mon["top"] + mon["height"] * max(0.05, min(1.0, bottom_norm)))

                width = max(32, right - left)
                height = max(32, bottom - top)

                raw = sct.grab({"left": left, "top": top, "width": width, "height": height})
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                img.thumbnail((preview_size, preview_size), Image.Resampling.LANCZOS)

                self._history.append((time.monotonic(), img.copy()))

                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=quality, optimize=True)
                return buf.getvalue()
        except Exception as exc:
            logger.debug("Minimap capture failed: %s", exc)
            return None

    def build_vision_composite(self, active_team: str = "ORDER", quality: int = 82) -> bytes | None:
        """Builds an annotated side-by-side (`PREVIOUS` vs `NOW`) minimap composite so
        Gemini can read movement vectors, roams, collapses, and pushing waves.
        """
        if not self._history:
            return None

        now_ts, now_img = self._history[-1]
        prev_img: Image.Image | None = None
        prev_age = 0

        # Pick a frame ~5-10 seconds earlier if available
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

        buf = io.BytesIO()
        canvas.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()

    def clear_history(self) -> None:
        self._history.clear()

    @staticmethod
    def to_data_uri_b64(jpeg_bytes: bytes | None) -> str | None:
        if not jpeg_bytes:
            return None
        return base64.b64encode(jpeg_bytes).decode("ascii")
