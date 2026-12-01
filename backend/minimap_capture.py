from __future__ import annotations

import base64
import io
import logging

from PIL import Image

logger = logging.getLogger(__name__)


class MinimapCapturer:
    """Captures the bottom-right minimap crop using standard OS screen capture.

    Uses `mss` (standard OS display capture—same class of API as OBS/Discord)
    and never hooks or reads game process memory.
    """

    def capture_jpeg_bytes(
        self,
        monitor_index: int = 1,
        left_norm: float = 0.845,
        top_norm: float = 0.735,
        right_norm: float = 0.995,
        bottom_norm: float = 0.995,
        max_size: int = 384,
        quality: int = 75,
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
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=quality, optimize=True)
                return buf.getvalue()
        except Exception as exc:
            logger.debug("Minimap capture failed: %s", exc)
            return None

    @staticmethod
    def to_data_uri_b64(jpeg_bytes: bytes | None) -> str | None:
        if not jpeg_bytes:
            return None
        return base64.b64encode(jpeg_bytes).decode("ascii")
