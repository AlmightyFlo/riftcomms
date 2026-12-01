from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

LIVE_CLIENT_URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"


class LiveClientPoller:
    """Safely polls Riot's official local Live Client Data API.

    Uses only the sanctioned localhost HTTPS endpoint exposed by the League of
    Legends game client during active matches and replays. Never touches game
    memory, processes, or DirectX hooks.
    """

    def __init__(self, timeout: float = 1.2) -> None:
        # Riot serves the local endpoint with a Riot-issued self-signed cert.
        self._client = httpx.AsyncClient(verify=False, timeout=timeout)

    async def fetch_all_game_data(self) -> dict[str, Any] | None:
        try:
            response = await self._client.get(LIVE_CLIENT_URL)
            if response.status_code == 200:
                return response.json()
            return None
        except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout):
            return None
        except Exception as exc:
            logger.debug("Live Client API read error: %s", exc)
            return None

    async def close(self) -> None:
        await self._client.aclose()
