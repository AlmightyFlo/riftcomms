"""Finds enemy champion icons on a captured minimap frame.

Pure image analysis of the minimap pixels the player already sees on screen
(the same pixels OBS or Discord would stream). No game memory, no hooks.

Enemy champion portraits on the League minimap carry a red ring. We find red
ring-shaped blobs of champion-icon size (turrets, minions and wards are much
smaller or solid), then optionally identify which enemy it is by comparing the
portrait inside the ring with Data Dragon champion square icons.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass

import numpy as np
from PIL import Image

from backend.rift_geometry import classify_region

logger = logging.getLogger(__name__)

MIN_ICON_FRAC = 0.045
MAX_ICON_FRAC = 0.16
TEMPLATE_SIZE = 20


@dataclass
class DetectedIcon:
    x: float
    y: float
    radius: float
    region: str
    champion: str = ""
    match_score: float = 0.0


def _red_mask(arr: np.ndarray) -> np.ndarray:
    r = arr[..., 0].astype(np.int16)
    g = arr[..., 1].astype(np.int16)
    b = arr[..., 2].astype(np.int16)
    return (r > 140) & (g < 95) & (b < 95) & ((r - g) > 80) & ((r - b) > 70)


def _dilate(mask: np.ndarray) -> np.ndarray:
    out = mask.copy()
    out[1:, :] |= mask[:-1, :]
    out[:-1, :] |= mask[1:, :]
    out[:, 1:] |= mask[:, :-1]
    out[:, :-1] |= mask[:, 1:]
    return out


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """Connected components (4-neighbour) of a boolean mask. Returns arrays of (row, col)."""
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    comps: list[np.ndarray] = []
    rows, cols = np.nonzero(mask)
    for r0, c0 in zip(rows.tolist(), cols.tolist()):
        if seen[r0, c0]:
            continue
        stack = [(r0, c0)]
        seen[r0, c0] = True
        pts: list[tuple[int, int]] = []
        while stack:
            r, c = stack.pop()
            pts.append((r, c))
            for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= nr < h and 0 <= nc < w and mask[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    stack.append((nr, nc))
        comps.append(np.array(pts))
    return comps


def _circle_mask(size: int, inner_frac: float = 1.0) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size]
    c = (size - 1) / 2.0
    return ((xx - c) ** 2 + (yy - c) ** 2) <= (c * inner_frac) ** 2


def prepare_icon_template(icon: Image.Image) -> np.ndarray:
    """Converts a Data Dragon square icon to a normalized circular template vector."""
    img = icon.convert("RGB").resize((TEMPLATE_SIZE, TEMPLATE_SIZE), Image.Resampling.LANCZOS)
    arr = np.asarray(img, dtype=np.float32)
    return _normalize(arr[_circle_mask(TEMPLATE_SIZE, 0.92)])


def _normalize(vec: np.ndarray) -> np.ndarray:
    v = vec.astype(np.float32).reshape(-1)
    v = v - v.mean()
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-6 else v


def detect_enemy_icons(
    frame: Image.Image,
    templates: dict[str, np.ndarray] | None = None,
) -> list[DetectedIcon]:
    """Detects enemy champion icons. `templates` maps champion name -> prepared template."""
    img = frame.convert("RGB")
    arr = np.asarray(img)
    h, w = arr.shape[:2]
    if h < 40 or w < 40:
        return []

    mask = _dilate(_red_mask(arr))
    icons: list[DetectedIcon] = []
    for comp in _components(mask):
        if len(comp) < 12:
            continue
        r_min, c_min = comp.min(axis=0)
        r_max, c_max = comp.max(axis=0)
        bw = c_max - c_min + 1
        bh = r_max - r_min + 1
        size_frac = max(bw, bh) / float(w)
        if not (MIN_ICON_FRAC <= size_frac <= MAX_ICON_FRAC):
            continue
        aspect = bw / float(bh)
        if not (0.7 <= aspect <= 1.4):
            continue

        cy = (r_min + r_max) / 2.0
        cx = (c_min + c_max) / 2.0
        radius = max(bw, bh) / 2.0

        # Ring check: the portrait centre must NOT be red, and the blob must not be a solid disc.
        fill = len(comp) / float(bw * bh)
        inner_r = max(1, int(radius * 0.45))
        cy_i, cx_i = int(round(cy)), int(round(cx))
        inner = mask[max(0, cy_i - inner_r): cy_i + inner_r + 1, max(0, cx_i - inner_r): cx_i + inner_r + 1]
        inner_red = float(inner.mean()) if inner.size else 1.0
        if inner_red > 0.35 or fill > 0.8:
            continue

        icon = DetectedIcon(
            x=cx / w,
            y=cy / h,
            radius=radius / w,
            region=classify_region(cx / w, cy / h),
        )

        if templates:
            pr = max(2, int(radius * 0.72))
            crop = img.crop((cx_i - pr, cy_i - pr, cx_i + pr, cy_i + pr)).resize(
                (TEMPLATE_SIZE, TEMPLATE_SIZE), Image.Resampling.BILINEAR
            )
            vec = _normalize(np.asarray(crop, dtype=np.float32)[_circle_mask(TEMPLATE_SIZE, 0.92)])
            scores = sorted(
                ((float(np.dot(vec, tpl)), champ) for champ, tpl in templates.items() if tpl.shape == vec.shape),
                reverse=True,
            )
            if scores:
                best, champ = scores[0]
                second = scores[1][0] if len(scores) > 1 else -1.0
                if best >= 0.45 and (best - second) >= 0.06:
                    icon.champion = champ
                    icon.match_score = round(best, 3)
        icons.append(icon)
    return icons


class MinimapTracker:
    """Keeps a short history of minimap detections for the jungler tracker."""

    def __init__(self) -> None:
        self.templates: dict[str, np.ndarray] = {}
        self.last_icons: list[DetectedIcon] = []
        self.history: deque[tuple[float, list[DetectedIcon]]] = deque(maxlen=20)

    def set_templates(self, templates: dict[str, np.ndarray]) -> None:
        self.templates = templates

    def process(self, frame: Image.Image | None, game_time: float) -> list[DetectedIcon]:
        if frame is None:
            self.last_icons = []
            return []
        try:
            icons = detect_enemy_icons(frame, self.templates or None)
        except Exception as exc:  # pragma: no cover - defensive, never break the tick loop
            logger.debug("minimap detection failed: %s", exc)
            icons = []
        self.last_icons = icons
        self.history.append((game_time, icons))
        return icons

    def reset(self) -> None:
        self.last_icons = []
        self.history.clear()
