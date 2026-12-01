"""Riot Data Dragon (public static data) for champions and items, with disk cache.

Everything here is optional: if the CDN can't be reached, callers fall back to
built-in heuristics.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DDRAGON = "https://ddragon.leagueoflegends.com"
CACHE_DIR = Path.home() / ".riftcomms" / "ddragon"


class DataDragon:
    def __init__(self, cache_dir: Path = CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self.version: str | None = None
        self.champions_by_id: dict[int, dict[str, Any]] = {}
        self.items: dict[int, dict[str, Any]] = {}
        self.loaded = False
        self._loading = False

    async def ensure_loaded(self) -> bool:
        if self.loaded or self._loading:
            return self.loaded
        self._loading = True
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                res = await client.get(f"{DDRAGON}/api/versions.json")
                res.raise_for_status()
                self.version = str(res.json()[0])
                champs = await self._get_json(client, f"cdn/{self.version}/data/en_US/champion.json")
                items = await self._get_json(client, f"cdn/{self.version}/data/en_US/item.json")
            self.load_from_json(champs, items)
        except Exception as exc:
            logger.info("Data Dragon unavailable (%s); using built-in heuristics", exc)
            self._load_any_cached()
        finally:
            self._loading = False
        return self.loaded

    def load_from_json(self, champs: dict[str, Any] | None, items: dict[str, Any] | None) -> None:
        if champs:
            self.champions_by_id = {
                int(c["key"]): {"id": c["id"], "name": c["name"], "tags": c.get("tags", [])}
                for c in (champs.get("data") or {}).values()
            }
        if items:
            parsed: dict[int, dict[str, Any]] = {}
            for iid, it in (items.get("data") or {}).items():
                maps = it.get("maps") or {}
                if maps and not maps.get("11", False):
                    continue
                gold = it.get("gold") or {}
                parsed[int(iid)] = {
                    "name": it.get("name", ""),
                    "total": int(gold.get("total") or 0),
                    "purchasable": bool(gold.get("purchasable", True)),
                    "from": [int(x) for x in it.get("from", [])],
                    "into": [int(x) for x in it.get("into", [])],
                    "depth": int(it.get("depth") or 1),
                    "tags": it.get("tags", []),
                }
            self.items = parsed
        self.loaded = bool(self.champions_by_id or self.items)

    async def _get_json(self, client: httpx.AsyncClient, path: str) -> dict[str, Any]:
        cache = self.cache_dir / path
        if cache.exists():
            try:
                return json.loads(cache.read_text(encoding="utf-8"))
            except Exception:
                pass
        res = await client.get(f"{DDRAGON}/{path}")
        res.raise_for_status()
        data = res.json()
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass
        return data

    def _load_any_cached(self) -> None:
        try:
            versions = sorted((self.cache_dir / "cdn").iterdir(), reverse=True)
        except Exception:
            return
        for vdir in versions:
            base = vdir / "data" / "en_US"
            try:
                champs = json.loads((base / "champion.json").read_text(encoding="utf-8"))
                items = json.loads((base / "item.json").read_text(encoding="utf-8"))
            except Exception:
                continue
            self.version = vdir.name
            self.load_from_json(champs, items)
            return

    def champion_name(self, champion_id: int) -> str:
        c = self.champions_by_id.get(int(champion_id))
        return c["name"] if c else ""

    def champion_tags(self, name: str) -> list[str]:
        for c in self.champions_by_id.values():
            if c["name"] == name:
                return list(c["tags"])
        return []


ddragon = DataDragon()
