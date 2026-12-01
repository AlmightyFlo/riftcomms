"""Downloads and caches champion square icons from Riot's public Data Dragon CDN.

Used only to recognise which enemy a red minimap icon belongs to. Data Dragon is
Riot's official static-asset service for third-party developers.
"""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path

import httpx
import numpy as np
from PIL import Image

from backend.minimap_tracker import prepare_icon_template

logger = logging.getLogger(__name__)

DDRAGON = "https://ddragon.leagueoflegends.com"
CACHE_DIR = Path.home() / ".riftcomms" / "icons"

SPECIAL_KEYS = {
    "Wukong": "MonkeyKing",
    "Nunu & Willump": "Nunu",
    "Renata Glasc": "Renata",
    "LeBlanc": "Leblanc",
    "Kai'Sa": "Kaisa",
    "Kha'Zix": "Khazix",
    "Cho'Gath": "Chogath",
    "Vel'Koz": "Velkoz",
    "Bel'Veth": "Belveth",
    "Fiddlesticks": "Fiddlesticks",
}


def champion_key(display_name: str, raw_name: str = "") -> str:
    """Data Dragon key from Live Client fields (prefers rawChampionName)."""
    if raw_name and raw_name.startswith("game_character_displayname_"):
        return raw_name.removeprefix("game_character_displayname_")
    if display_name in SPECIAL_KEYS:
        return SPECIAL_KEYS[display_name]
    return re.sub(r"[^A-Za-z0-9]", "", display_name.title() if "'" in display_name else display_name)


class ChampionIconCache:
    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self._version: str | None = None
        self._templates: dict[str, np.ndarray] = {}
        self._failed: set[str] = set()

    async def _get_version(self, client: httpx.AsyncClient) -> str | None:
        if self._version:
            return self._version
        try:
            res = await client.get(f"{DDRAGON}/api/versions.json")
            res.raise_for_status()
            self._version = str(res.json()[0])
        except Exception as exc:
            logger.info("Data Dragon version lookup failed (%s); minimap champion ID disabled", exc)
            return None
        return self._version

    async def load_templates(self, champions: dict[str, str]) -> dict[str, np.ndarray]:
        """`champions` maps display name -> Data Dragon key. Returns name -> template."""
        missing = {n: k for n, k in champions.items() if n not in self._templates and k not in self._failed}
        if missing:
            async with httpx.AsyncClient(timeout=6.0) as client:
                version = await self._get_version(client)
                for name, key in missing.items():
                    img = self._read_cached(version, key) if version else None
                    if img is None and version:
                        try:
                            res = await client.get(f"{DDRAGON}/cdn/{version}/img/champion/{key}.png")
                            res.raise_for_status()
                            img = Image.open(io.BytesIO(res.content))
                            img.load()
                            self._write_cache(version, key, res.content)
                        except Exception as exc:
                            logger.info("Icon download failed for %s: %s", key, exc)
                            self._failed.add(key)
                            continue
                    if img is not None:
                        self._templates[name] = prepare_icon_template(img)
        return {n: self._templates[n] for n in champions if n in self._templates}

    def _read_cached(self, version: str, key: str) -> Image.Image | None:
        path = self.cache_dir / version / f"{key}.png"
        if path.exists():
            try:
                img = Image.open(path)
                img.load()
                return img
            except Exception:
                return None
        return None

    def _write_cache(self, version: str, key: str, data: bytes) -> None:
        try:
            path = self.cache_dir / version
            path.mkdir(parents=True, exist_ok=True)
            (path / f"{key}.png").write_bytes(data)
        except Exception:
            pass
