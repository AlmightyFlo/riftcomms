from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from backend.macro_engine import format_clock
from backend.models import GameStateSnapshot, PlayerStyle, TriggerEvent

logger = logging.getLogger(__name__)


SYSTEM_INSTRUCTION = """You are RiftComms, a Challenger League of Legends macro shotcaller talking in real-time voice comms to one player.

Rules:
1. Be ultra-concise:
   - For proactive triggers: MAX 14 words (1-2 punchy sentences).
   - For direct player Q&A: MAX 24 words (clear, decisive call).
2. Always give a concrete macro action (crash wave, reset & spend, rotate mid, swap bot to mid, cross-map Baron, set river vision, hold side).
3. Never explain basic game mechanics, never use markdown, bullets, asterisks, or emojis—your text is spoken aloud immediately.
4. Respect the player's champion, role, unspent gold, objective timers, death timers, and playstyle preference.
5. If a minimap screenshot is attached, read visible lane wave positions and champion clusters to sharpen your rotation call. Never invent unseen fog-of-war info.
6. If the trigger is genuinely not actionable right now, respond with exactly: SILENT
"""


def build_compact_state_dict(snapshot: GameStateSnapshot, player_style: PlayerStyle) -> dict[str, Any]:
    allies = [p for p in snapshot.players if p.team == snapshot.active_team]
    enemies = [p for p in snapshot.players if p.team != snapshot.active_team]

    return {
        "clock": format_clock(snapshot.game_time),
        "you": {
            "champion": snapshot.active_champion,
            "role": snapshot.active_position or "UNKNOWN",
            "level": snapshot.active_level,
            "unspent_gold": snapshot.current_gold,
            "hp_pct": snapshot.current_hp_pct,
            "style": player_style,
        },
        "score": {
            "kills": f"{snapshot.ally_kills}-{snapshot.enemy_kills}",
            "towers": f"{snapshot.ally_towers_taken}-{snapshot.enemy_towers_taken}",
            "dragons": f"{snapshot.ally_dragons}-{snapshot.enemy_dragons}",
            "grubs": f"{snapshot.ally_grubs}-{snapshot.enemy_grubs}",
        },
        "objectives": [
            {
                "name": o.name,
                "status": o.status,
                "in_sec": o.seconds_remaining,
                "detail": o.detail,
            }
            for o in snapshot.objectives
            if o.status != "expired"
        ],
        "dead_allies": [
            {"champ": p.champion, "role": p.position, "respawn_s": int(p.respawn_timer)}
            for p in allies
            if p.is_dead
        ],
        "dead_enemies": [
            {"champ": p.champion, "role": p.position, "respawn_s": int(p.respawn_timer)}
            for p in enemies
            if p.is_dead
        ],
        "allies": [
            f"{p.champion}({p.position[:3]} L{p.level} {p.kills}/{p.deaths}/{p.assists})"
            for p in allies
        ],
        "enemies": [
            f"{p.champion}({p.position[:3]} L{p.level} {p.kills}/{p.deaths}/{p.assists} items:{len(p.items)})"
            for p in enemies
        ],
    }


def deterministic_fallback_callout(
    snapshot: GameStateSnapshot,
    trigger: TriggerEvent | None = None,
    question: str | None = None,
) -> str:
    """Instant zero-dependency macro fallback when no Gemini API key is set."""
    if question:
        q = question.lower()
        drag = next((o for o in snapshot.objectives if o.key == "dragon"), None)
        baron = next((o for o in snapshot.objectives if o.key == "baron"), None)
        if "drag" in q and drag:
            if drag.status == "up":
                return "Dragon is up. Push mid wave first, then move with jungler to control pit."
            return f"Dragon in {drag.seconds_remaining} seconds. Spend your {snapshot.current_gold} gold and ward river early."
        if "baron" in q and baron:
            if baron.status == "up":
                return "Baron is live. Get mid push and sweep top river before starting or baiting."
            return f"Baron spawns in {baron.seconds_remaining} seconds. Catch side waves and hold Teleport."
        if "swap" in q or "mid" in q or "side" in q:
            if snapshot.ally_towers_taken > 0 or snapshot.enemy_towers_taken > 0:
                return "Outer tower is down. Move bot lane mid and catch side waves with Teleport."
            return "Keep lane assignments until first tower falls, then rotate bot mid for tempo."
        if "base" in q or "reset" in q or "recall" in q:
            if snapshot.current_gold >= 1300:
                return f"You have {snapshot.current_gold} gold. Crash this wave and take an immediate reset."
            return "Stay for one more wave unless you are low HP or prepping an objective."
        return (
            f"At {format_clock(snapshot.game_time)} with {snapshot.current_gold} gold: "
            "push mid priority, spend before the next objective, and play around your jungler."
        )

    if not trigger:
        return "SILENT"

    key = trigger.event_key
    if key.startswith("enemy_jg_down"):
        return "Enemy jungler down, no Smite. Push prio and force objective or invade."
    if key.startswith("numbers_adv"):
        return "Numbers advantage. Shove mid and convert immediately into tower or neutral objective."
    if key.startswith("dragon_"):
        if "_28" in key:
            return "Dragon in 30. Push mid wave now and take river control."
        return f"Dragon in 60. Crash wave, reset with {snapshot.current_gold} gold, sweep bot river."
    if key.startswith("baron_"):
        if "_28" in key:
            return "Baron in 30. Hold mid prio, clear pit vision, play for pick."
        return "Baron in 60. Push side waves, base for wards, group top river."
    if key == "grubs_prep_45":
        return "Grubs in 45. Build a crash top or mid to move first."
    if key == "herald_prep_45":
        return "Herald in 45. Get mid push and hover top river with jungler."
    if key == "plates_falling_45":
        return "Plates fall in 45 seconds. Grab one last plate or take a free reset."
    if key == "first_tower_swap":
        return "First tower down. Swap bot to mid and protect side waves."
    if key.startswith("enemy_spike_"):
        return trigger.summary.split(".")[0] + ". Respect the spike until you spend."
    if key.startswith("gold_recall_"):
        return f"Sitting on {snapshot.current_gold} gold. Crash next wave and reset for your spike."

    return trigger.summary


class GeminiShotcaller:
    """Primary AI provider using Google Gemini 3.8 Flash (multimodal + low-latency).

    Why Gemini 3.8 Flash:
    - Native vision + JSON reasoning in one low-latency call (`thinking_level="minimal"`).
    - Sub-cent cost per full 35-minute League match + generous free tier.
    - Runs in the cloud so your local GPU stays 100% dedicated to League FPS.
    """

    DEFAULT_MODELS = [
        {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash (Recommended — fastest frontier multimodal)"},
        {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash-Lite (Ultra-low cost & throughput)"},
        {"id": "gemini-3.6-flash", "label": "Gemini 3.6 Flash (Balanced multimodal)"},
        {"id": "gemini-3.1-pro-preview", "label": "Gemini 3.1 Pro Preview (Deepest macro reasoning)"},
    ]

    def __init__(self, api_key: str = "", model: str = "gemini-3.8-flash") -> None:
        self.api_key = api_key.strip()
        self.model = model
        self._client: Any = None
        self._rebuild_client()

    def configure(self, api_key: str | None = None, model: str | None = None) -> None:
        changed = False
        if api_key is not None and api_key.strip() != self.api_key:
            self.api_key = api_key.strip()
            changed = True
        if model is not None and model.strip() != self.model:
            self.model = model.strip()
            changed = True
        if changed:
            self._rebuild_client()

    def _rebuild_client(self) -> None:
        if not self.api_key:
            self._client = None
            return
        try:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        except Exception as exc:
            logger.warning("Failed to initialize google-genai client: %s", exc)
            self._client = None

    @property
    def is_live_ai_enabled(self) -> bool:
        return self._client is not None

    async def generate_callout(
        self,
        snapshot: GameStateSnapshot,
        player_style: PlayerStyle,
        trigger: TriggerEvent | None = None,
        question: str | None = None,
        minimap_jpeg: bytes | None = None,
    ) -> tuple[str, str, int]:
        """Returns `(callout_text, provider_name, latency_ms)`."""
        t0 = time.perf_counter()

        if not self._client:
            text = deterministic_fallback_callout(snapshot, trigger=trigger, question=question)
            ms = int((time.perf_counter() - t0) * 1000)
            return text, "offline-macro-engine", ms

        state_json = json.dumps(build_compact_state_dict(snapshot, player_style), separators=(",", ":"))
        if question:
            prompt = (
                f"LIVE_STATE={state_json}\n"
                f"PLAYER_QUESTION=\"{question}\"\n"
                "Answer directly as a Challenger shotcaller in <= 24 words."
            )
        else:
            trigger_text = trigger.summary if trigger else "General macro check"
            prompt = (
                f"LIVE_STATE={state_json}\n"
                f"TRIGGER=\"{trigger_text}\"\n"
                "Give one ultra-short live voice callout in <= 14 words (or SILENT)."
            )

        try:
            text = await asyncio.to_thread(self._call_gemini_sync, prompt, minimap_jpeg)
            cleaned = " ".join(text.replace("*", "").replace("#", "").strip().split())
            ms = int((time.perf_counter() - t0) * 1000)
            return cleaned or "SILENT", f"gemini:{self.model}", ms
        except Exception as exc:
            logger.warning("Gemini call failed (%s); falling back to offline macro engine", exc)
            fallback = deterministic_fallback_callout(snapshot, trigger=trigger, question=question)
            ms = int((time.perf_counter() - t0) * 1000)
            return fallback, "offline-fallback", ms

    def _call_gemini_sync(self, prompt: str, minimap_jpeg: bytes | None) -> str:
        from google.genai import types

        contents: list[Any] = [prompt]
        if minimap_jpeg:
            contents.append(types.Part.from_bytes(data=minimap_jpeg, mime_type="image/jpeg"))

        # Gemini 3+ uses thinking_level; older 2.5 models use thinking_budget
        if "2.5" in self.model:
            thinking_cfg = types.ThinkingConfig(thinking_budget=0)
        else:
            thinking_cfg = types.ThinkingConfig(thinking_level="minimal")

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.35,
            max_output_tokens=90,
            thinking_config=thinking_cfg,
        )
        response = self._client.models.generate_content(
            model=self.model,
            contents=contents,
            config=config,
        )
        return str(response.text or "").strip()

    async def list_models(self) -> list[dict[str, str]]:
        """Lists live Gemini text/multimodal models from the user's API key if configured."""
        if not self._client:
            return list(self.DEFAULT_MODELS)
        try:
            return await asyncio.to_thread(self._list_models_sync)
        except Exception as exc:
            logger.debug("Could not list live Gemini models (%s); using curated defaults", exc)
            return list(self.DEFAULT_MODELS)

    def _list_models_sync(self) -> list[dict[str, str]]:
        results: list[dict[str, str]] = []
        seen: set[str] = set()
        for m in self._client.models.list():
            raw_name = str(getattr(m, "name", "") or "")
            model_id = raw_name.removeprefix("models/")
            if not model_id.startswith("gemini-"):
                continue
            if any(skip in model_id for skip in ("embedding", "imagen", "veo", "tts", "live", "aqa")):
                continue
            if model_id in seen:
                continue
            seen.add(model_id)
            display = str(getattr(m, "display_name", "") or model_id)
            results.append({"id": model_id, "label": f"{display} ({model_id})"})
        return results if results else list(self.DEFAULT_MODELS)
