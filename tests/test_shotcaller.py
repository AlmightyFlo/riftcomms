from __future__ import annotations

import pytest

from backend.ai_shotcaller import GeminiShotcaller, build_compact_state_dict
from backend.macro_engine import MacroEngine
from backend.models import TriggerEvent
from backend.simulator import MatchSimulator


@pytest.mark.asyncio
async def test_offline_fallback_proactive_callout():
    sim = MatchSimulator(start_game_time=250.0, speed=1.0)
    raw = sim.get_payload()
    snap = MacroEngine().parse_snapshot(raw, source="simulator")

    shotcaller = GeminiShotcaller(api_key="", model="gemini-3.8-flash")
    assert shotcaller.is_live_ai_enabled is False

    trigger = TriggerEvent(
        event_key="dragon_300_60",
        category="macro",
        summary="Dragon spawns in 50s.",
        game_time=snap.game_time,
    )
    text, provider, latency_ms = await shotcaller.generate_callout(
        snapshot=snap,
        player_style="balanced",
        trigger=trigger,
    )
    assert "Dragon" in text
    assert provider == "offline-macro-engine"
    assert latency_ms >= 0


@pytest.mark.asyncio
async def test_offline_fallback_direct_qa():
    sim = MatchSimulator(start_game_time=750.0, speed=1.0)
    raw = sim.get_payload()
    snap = MacroEngine().parse_snapshot(raw, source="simulator")

    shotcaller = GeminiShotcaller(api_key="", model="gemini-3.8-flash")
    text, provider, _ = await shotcaller.generate_callout(
        snapshot=snap,
        player_style="aggressive",
        question="Should we swap bot to mid?",
    )
    assert "mid" in text.lower()
    assert provider == "offline-macro-engine"


def test_compact_state_dict_shape():
    sim = MatchSimulator(start_game_time=400.0, speed=1.0)
    raw = sim.get_payload()
    snap = MacroEngine().parse_snapshot(raw, source="simulator")

    compact = build_compact_state_dict(snap, "scaling")
    assert compact["you"]["champion"] == "Ahri"
    assert compact["you"]["style"] == "scaling"
    assert len(compact["allies"]) == 5
    assert len(compact["enemies"]) == 5
