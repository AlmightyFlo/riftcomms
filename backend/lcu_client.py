"""Reads champ select from the League Client's local API (LCU).

The LCU API is the client's own localhost REST API (used by tools like Porofessor
or Blitz for champ select). We only read the gameflow phase and the champ select
session: champions, assigned positions and summoner spells. No player names are
read or shown.
"""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

DEFAULT_PATHS = [
    r"C:\Riot Games\League of Legends",
    r"D:\Riot Games\League of Legends",
    r"E:\Riot Games\League of Legends",
    "/Applications/League of Legends.app/Contents/LoL",
]

SUMMONER_SPELLS = {
    1: "Cleanse", 3: "Exhaust", 4: "Flash", 6: "Ghost", 7: "Heal", 11: "Smite",
    12: "Teleport", 13: "Clarity", 14: "Ignite", 21: "Barrier", 32: "Mark",
}


@dataclass
class ChampSelectInfo:
    my_champion_id: int = 0
    my_position: str = ""
    my_spells: list[str] = field(default_factory=list)
    ally_champion_ids: list[int] = field(default_factory=list)
    ally_positions: dict[int, str] = field(default_factory=dict)
    enemy_champion_ids: list[int] = field(default_factory=list)


def _read_lockfile(paths: list[str]) -> tuple[int, str] | None:
    for base in paths:
        if not base:
            continue
        lock = Path(base) / "lockfile"
        try:
            if lock.exists():
                parts = lock.read_text(encoding="utf-8").strip().split(":")
                if len(parts) >= 5:
                    return int(parts[2]), parts[3]
        except Exception:
            continue
    return None


class LcuClient:
    def __init__(self, install_path: str = "") -> None:
        self.install_path = install_path
        self.status = "League client not found"

    def _paths(self) -> list[str]:
        env = os.environ.get("LEAGUE_INSTALL_PATH", "")
        return [p for p in [self.install_path, env, *DEFAULT_PATHS] if p]

    async def poll(self) -> tuple[str, ChampSelectInfo | None]:
        """Returns (gameflow_phase, champ_select_info_or_None)."""
        creds = _read_lockfile(self._paths())
        if not creds:
            self.status = "League client not found (set League install folder in Settings)"
            return "None", None
        port, password = creds
        token = base64.b64encode(f"riot:{password}".encode()).decode()
        headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}
        try:
            # The LCU serves a Riot self-signed certificate on localhost.
            async with httpx.AsyncClient(verify=False, timeout=2.0, headers=headers) as client:
                res = await client.get(f"https://127.0.0.1:{port}/lol-gameflow/v1/gameflow-phase")
                phase = str(res.json()) if res.status_code == 200 else "None"
                self.status = f"League client connected ({phase})"
                if phase != "ChampSelect":
                    return phase, None
                res = await client.get(f"https://127.0.0.1:{port}/lol-champ-select/v1/session")
                if res.status_code != 200:
                    return phase, None
                return phase, parse_session(res.json())
        except Exception as exc:
            logger.debug("LCU poll failed: %s", exc)
            self.status = "League client not reachable"
            return "None", None


def parse_session(session: dict[str, Any]) -> ChampSelectInfo:
    info = ChampSelectInfo()
    local = session.get("localPlayerCellId")
    for m in session.get("myTeam") or []:
        cid = int(m.get("championId") or m.get("championPickIntent") or 0)
        pos = str(m.get("assignedPosition") or "").upper()
        if m.get("cellId") == local:
            info.my_champion_id = cid
            info.my_position = pos
            info.my_spells = [
                SUMMONER_SPELLS.get(int(m.get(k) or 0), "") for k in ("spell1Id", "spell2Id")
            ]
            info.my_spells = [s for s in info.my_spells if s]
        elif cid:
            info.ally_champion_ids.append(cid)
            info.ally_positions[cid] = pos
    for m in session.get("theirTeam") or []:
        cid = int(m.get("championId") or 0)
        if cid:
            info.enemy_champion_ids.append(cid)
    return info
