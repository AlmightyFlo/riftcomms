from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from typing import Any

from fastapi import WebSocket

from backend.ai_shotcaller import GeminiShotcaller
from backend.config import Settings
from backend.live_client import LiveClientPoller
from backend.champion_icons import ChampionIconCache, champion_key
from backend.ddragon import ddragon
from backend.lcu_client import ChampSelectInfo, LcuClient
from backend.matchup_prep import offline_prep, prep_from_snapshot
from backend.macro_engine import MacroEngine
from backend.minimap_capture import MinimapCapturer
from backend.minimap_tracker import MinimapTracker
from backend.models import (
    CalloutMessage,
    CalloutPriority,
    CoachState,
    GamePlan,
    MatchupPrep,
    GameStateSnapshot,
    PublicConfig,
    RuntimeConfigPatch,
    TriggerEvent,
)
from backend.proactive import ProactiveCoach
from backend.simulator import MatchSimulator
from backend.tts_engine import TTSEngine

logger = logging.getLogger(__name__)


CATEGORY_LABELS: dict[CalloutPriority, str] = {
    "urgent": "URGENT CALL",
    "macro": "MACRO ROTATION",
    "tempo": "TEMPO / RESET",
    "qa": "COACH Q&A",
}


class CoachService:
    """Central orchestrator connecting data ingestion, macro triggers, Gemini AI, TTS, and WebSockets."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.poller = LiveClientPoller()
        self.simulator = MatchSimulator(speed=settings.simulator_speed)
        self.macro = MacroEngine()
        self.capturer = MinimapCapturer()
        self.proactive = ProactiveCoach(dd=ddragon)
        self.lcu = LcuClient(settings.league_install_path)
        self.prep = MatchupPrep()
        self._prep_key: tuple = ()
        self._prep_task: asyncio.Task[None] | None = None
        self._last_lcu_poll = 0.0
        self.game_plan: GamePlan | None = None
        self._plan_task: asyncio.Task[None] | None = None
        self._last_plan_time = -999.0
        self._plan_event_ids: set[int] = set()
        self._dd_task: asyncio.Task[bool] | None = None
        self.minimap_tracker = MinimapTracker()
        self.icon_cache = ChampionIconCache()
        self._icon_task: asyncio.Task[None] | None = None
        self._icon_roster: tuple[str, ...] = ()
        self.shotcaller = GeminiShotcaller(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
        )
        self.tts = TTSEngine()

        self.latest_snapshot = GameStateSnapshot(
            connected=False,
            source=settings.data_source,
            ai_status="live_ai" if self.shotcaller.is_live_ai_enabled else "offline_no_key",
        )
        self.latest_raw: dict[str, Any] | None = None
        self.callouts: deque[CalloutMessage] = deque(maxlen=50)

        self._sockets: set[WebSocket] = set()
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._last_game_time = -1.0

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._dd_task = asyncio.create_task(ddragon.ensure_loaded())
        self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self.poller.close()

    def get_public_config(self) -> PublicConfig:
        s = self.settings
        return PublicConfig(
            has_gemini_key=bool(s.gemini_api_key.strip()),
            gemini_model=s.gemini_model,
            data_source=s.data_source,
            callout_cooldown_seconds=s.callout_cooldown_seconds,
            voice_enabled=s.voice_enabled,
            tts_voice=s.tts_voice,
            player_style=s.player_style,
            minimap_capture_enabled=s.minimap_capture_enabled,
            minimap_capture_mode=s.minimap_capture_mode,
            minimap_monitor_index=s.minimap_monitor_index,
            minimap_region_left=s.minimap_region_left,
            minimap_region_top=s.minimap_region_top,
            minimap_region_right=s.minimap_region_right,
            minimap_region_bottom=s.minimap_region_bottom,
            simulator_speed=s.simulator_speed,
            league_install_path=s.league_install_path,
            ai_game_plan_enabled=s.ai_game_plan_enabled,
            proactive_enabled=s.proactive_enabled,
            ranked_safe_mode=s.ranked_safe_mode,
            role_override=s.role_override,
        )

    async def update_config(self, patch: RuntimeConfigPatch) -> PublicConfig:
        data = patch.model_dump(exclude_none=True)
        source_changed = "data_source" in data and data["data_source"] != self.settings.data_source

        for field, value in data.items():
            setattr(self.settings, field, value)

        if "gemini_api_key" in data or "gemini_model" in data:
            self.shotcaller.configure(
                api_key=self.settings.gemini_api_key,
                model=self.settings.gemini_model,
            )

        if "league_install_path" in data:
            self.lcu.install_path = self.settings.league_install_path

        if "simulator_speed" in data:
            self.simulator.set_speed(self.settings.simulator_speed)

        if "minimap_capture_enabled" in data and not self.settings.minimap_capture_enabled:
            self.capturer.clear_history()
            self.minimap_tracker.reset()

        if source_changed:
            self._reset_match_state()
            self._last_game_time = -1.0
            if self.settings.data_source == "simulator":
                self.simulator.reset()

        cfg = self.get_public_config()
        await self.broadcast({"type": "config", "payload": cfg.model_dump()})
        return cfg

    def _reset_match_state(self) -> None:
        self.macro.reset()
        self.proactive.reset()
        self.minimap_tracker.reset()
        self._icon_roster = ()
        self.game_plan = None
        self._last_plan_time = -999.0
        self._plan_event_ids = set()

    async def reset_simulator(self, start_time: float = 245.0) -> None:
        self._reset_match_state()
        self.callouts.clear()
        self._last_game_time = -1.0
        self.simulator.reset(start_game_time=start_time)
        await self.broadcast({"type": "callouts_cleared"})

    async def jump_simulator(self, game_time: float) -> None:
        self.simulator.jump_to(game_time)

    async def register_socket(self, ws: WebSocket) -> None:
        await ws.accept()
        self._sockets.add(ws)
        await ws.send_json(
            {
                "type": "init",
                "payload": {
                    "config": self.get_public_config().model_dump(),
                    "state": self.latest_snapshot.model_dump(),
                    "callouts": [c.model_dump() for c in self.callouts],
                },
            }
        )

    def unregister_socket(self, ws: WebSocket) -> None:
        self._sockets.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if not self._sockets:
            return
        dead: list[WebSocket] = []
        for ws in list(self._sockets):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._sockets.discard(ws)

    async def _poll_loop(self) -> None:
        while self._running:
            try:
                await self._tick()
            except Exception as exc:
                logger.exception("CoachService tick error: %s", exc)
            await asyncio.sleep(self.settings.poll_interval_seconds)

    async def _tick(self) -> None:
        source = self.settings.data_source
        raw = (
            self.simulator.get_payload()
            if source == "simulator"
            else await self.poller.fetch_all_game_data()
        )

        minimap_b64: str | None = None
        minimap_status = "Capture disabled"
        has_valid_minimap = False

        if self.settings.minimap_capture_enabled:
            cap = await asyncio.to_thread(
                self.capturer.capture_frame,
                self.settings.minimap_capture_mode,
                self.settings.minimap_monitor_index,
                self.settings.minimap_region_left,
                self.settings.minimap_region_top,
                self.settings.minimap_region_right,
                self.settings.minimap_region_bottom,
            )
            minimap_b64 = self.capturer.to_data_uri_b64(cap.jpeg_bytes)
            minimap_status = cap.status
            has_valid_minimap = cap.is_valid_game_frame

        if raw is None:
            if source == "live":
                await self._poll_champ_select()
            self.latest_snapshot = GameStateSnapshot(
                connected=False,
                source=source,
                minimap_preview_b64=minimap_b64,
                minimap_status=minimap_status,
                ai_status=self.shotcaller.ai_status,  # type: ignore[arg-type]
                last_ai_error=self.shotcaller.last_error,
                prep=self.prep,
            )
            self.latest_raw = None
            self._reset_match_state()
            self._last_game_time = -1.0
            await self.broadcast({"type": "state", "payload": self.latest_snapshot.model_dump()})
            return

        game_time = float((raw.get("gameData") or {}).get("gameTime") or 0.0)
        if self._last_game_time > 30 and game_time + 10 < self._last_game_time:
            self._reset_match_state()
        self._last_game_time = game_time

        snapshot = self.macro.parse_snapshot(
            raw,
            source=source,
            minimap_b64=minimap_b64,
            minimap_status=minimap_status,
            ai_status=self.shotcaller.ai_status,
            last_ai_error=self.shotcaller.last_error,
        )
        # --- Proactive coaching layer (runs every tick) ---
        extras = None
        if self.settings.proactive_enabled:
            icons = None
            tracking = False
            if self.settings.minimap_capture_enabled and has_valid_minimap:
                self._ensure_icon_templates(snapshot, raw)
                icons = self.minimap_tracker.process(self.capturer.latest_frame(), game_time)
                tracking = True
            sim_sighting = self.simulator.get_jungler_sighting() if source == "simulator" else None
            coach_state, extras = self.proactive.update(
                snapshot,
                raw,
                icons=icons,
                minimap_tracking=tracking or sim_sighting is not None,
                simulated_sighting=sim_sighting,
                role_override=self.settings.role_override,
                ranked_safe=self.settings.ranked_safe_mode,
            )
            snapshot.coach = coach_state
        else:
            snapshot.coach = CoachState(enabled=False)

        # Matchup prep refined with exact in-game positions (once per game)
        self._ensure_ingame_prep(snapshot)
        snapshot.prep = self.prep
        self._maybe_start_game_plan(snapshot, raw)
        snapshot.game_plan = self.game_plan

        self.latest_snapshot = snapshot
        self.latest_raw = raw

        await self.broadcast({"type": "state", "payload": snapshot.model_dump()})

        triggers = self.macro.detect_triggers(
            snapshot,
            raw,
            cooldown_seconds=self.settings.callout_cooldown_seconds,
            extra_candidates=extras,
        )
        if self.settings.ranked_safe_mode:
            triggers = []  # ranked-safe: no unprompted voice calls
        self.proactive.confirm(triggers)
        for trigger in triggers:
            if trigger.skip_ai:
                await self._dispatch_callout(snapshot, trigger=trigger)
                continue
            vision_composite = (
                await asyncio.to_thread(self.capturer.build_vision_composite, snapshot.active_team)
                if (self.settings.minimap_capture_enabled and has_valid_minimap)
                else None
            )
            await self._dispatch_callout(snapshot, trigger=trigger, minimap_jpeg=vision_composite)

    def _ensure_icon_templates(self, snapshot: GameStateSnapshot, raw: dict[str, Any]) -> None:
        """Downloads enemy champion icons (Data Dragon) once per game for minimap identification."""
        enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
        roster = tuple(sorted(p.champion for p in enemies))
        if not roster or roster == self._icon_roster:
            return
        if self._icon_task and not self._icon_task.done():
            return
        self._icon_roster = roster
        champs = {p.champion: champion_key(p.champion, p.champion_key) for p in enemies}

        async def _load() -> None:
            templates = await self.icon_cache.load_templates(champs)
            self.minimap_tracker.set_templates(templates)

        self._icon_task = asyncio.create_task(_load())

    # ------------------------------------------------------------------ prep
    async def _poll_champ_select(self) -> None:
        now = time.monotonic()
        if now - self._last_lcu_poll < 3.0:
            return
        self._last_lcu_poll = now
        phase, info = await self.lcu.poll()
        if phase == "ChampSelect" and info and info.my_champion_id:
            self._start_prep_from_champ_select(info)

    def _start_prep_from_champ_select(self, info: ChampSelectInfo) -> None:
        me = ddragon.champion_name(info.my_champion_id)
        allies = [ddragon.champion_name(c) for c in info.ally_champion_ids]
        enemies = [ddragon.champion_name(c) for c in info.enemy_champion_ids]
        allies = [a for a in allies if a]
        enemies = [e for e in enemies if e]
        key = ("cs", me, info.my_position, tuple(allies), tuple(enemies))
        if not me or key == self._prep_key:
            return
        self._prep_key = key
        base = offline_prep("champ_select", me, info.my_position, allies, enemies)
        self.prep = base
        self._run_prep_ai(base)

    def _ensure_ingame_prep(self, snapshot: GameStateSnapshot) -> None:
        enemies = tuple(sorted(p.champion for p in snapshot.players if p.team != snapshot.active_team))
        key = ("game", snapshot.active_champion, enemies)
        if not snapshot.active_champion or key == self._prep_key:
            return
        self._prep_key = key
        base = prep_from_snapshot(snapshot)
        if self.prep.win_condition and self.prep.my_champion == base.my_champion:
            base.win_condition = self.prep.win_condition
        self.prep = base
        self._run_prep_ai(base)

    def _run_prep_ai(self, base: MatchupPrep) -> None:
        if not self.shotcaller.is_live_ai_enabled:
            return
        if self._prep_task and not self._prep_task.done():
            self._prep_task.cancel()

        async def _go() -> None:
            result = await self.shotcaller.generate_matchup_prep(base)
            if self.prep.my_champion == base.my_champion and self.prep.phase == base.phase:
                self.prep = result

        self._prep_task = asyncio.create_task(_go())

    # ------------------------------------------------------------------ AI game plan
    PLAN_EVENTS = {"TurretKilled", "DragonKill", "BaronKill", "HeraldKill", "InhibKilled", "Ace", "FirstBlood"}

    def _maybe_start_game_plan(self, snapshot: GameStateSnapshot, raw: dict[str, Any]) -> None:
        """Strategic read on big moments + every ~2.5 min. Runs in the background."""
        if not self.settings.ai_game_plan_enabled or snapshot.game_time < 90:
            return
        if self._plan_task and not self._plan_task.done():
            return
        reason = ""
        for ev in (raw.get("events") or {}).get("Events") or []:
            ev_id = int(ev.get("EventID") if ev.get("EventID") is not None else -1)
            if ev_id in self._plan_event_ids:
                continue
            self._plan_event_ids.add(ev_id)
            if ev.get("EventName") in self.PLAN_EVENTS and snapshot.game_time - float(ev.get("EventTime") or 0) < 20:
                reason = f"{ev.get('EventName')} just happened"
        if not reason and snapshot.game_time - self._last_plan_time >= 150:
            reason = "Periodic strategic read"
        if not reason or snapshot.game_time - self._last_plan_time < 25:
            return
        self._last_plan_time = snapshot.game_time
        previous = self.game_plan
        prep = self.prep

        async def _go() -> None:
            plan, speak = await self.shotcaller.generate_game_plan(
                snapshot, self.settings.player_style, reason, previous, prep
            )
            self.game_plan = plan
            self.latest_snapshot.game_plan = plan
            if speak and plan.next_90s and not self.settings.ranked_safe_mode and not self.latest_snapshot.active_is_dead:
                trig = TriggerEvent(
                    event_key=f"game_plan_{int(plan.game_time)}",
                    category="macro",
                    summary=f"AI strategic read: {plan.focus}",
                    game_time=plan.game_time,
                    spoken=plan.next_90s,
                    reason=f"{plan.win_condition} Risk: {plan.risk}",
                    skip_ai=True,
                )
                await self._dispatch_callout(self.latest_snapshot, trigger=trig)

        self._plan_task = asyncio.create_task(_go())

    # ------------------------------------------------------------------ summoner spells
    async def mark_enemy_spell(self, champion: str, spell: str) -> CalloutMessage | None:
        snapshot = self.latest_snapshot
        if not snapshot.connected:
            return None
        st = self.proactive.spells.mark(snapshot, champion, spell)
        if st is None:
            return None
        snapshot.coach.spells = self.proactive.spells.states(snapshot)
        if st.up:
            text = f"{champion} {spell} cleared."
        else:
            back = snapshot.game_time + st.seconds_left
            text = f"{champion} {spell} down. Back at {int(back // 60)}:{int(back % 60):02d}."
            my_pos = snapshot.active_position.upper()
            lane_pos = {"BOTTOM", "UTILITY"} if my_pos in ("BOTTOM", "UTILITY") else {my_pos}
            if spell == "Flash" and st.position.upper() in lane_pos and my_pos != "JUNGLE":
                text += " Look for the all-in."
            elif spell == "Flash" and my_pos == "JUNGLE":
                text += f" Gank {st.position.lower() or 'them'} now."
        trig = TriggerEvent(
            event_key=f"spell_mark_{champion}_{spell}_{int(snapshot.game_time)}",
            category="tempo",
            summary=f"Marked {champion} {spell}",
            game_time=snapshot.game_time,
            spoken=text,
            reason="Your manual mark.",
            skip_ai=True,
        )
        await self.broadcast({"type": "state", "payload": snapshot.model_dump()})
        return await self._dispatch_callout(snapshot, trigger=trig)

    async def ask_coach(self, question: str) -> CalloutMessage:
        snapshot = self.latest_snapshot
        if snapshot.connected:
            parsed = self.proactive.spells.parse_command(question, snapshot)
            if parsed and len(question.split()) <= 5:
                marked = await self.mark_enemy_spell(parsed[0].champion, parsed[1])
                if marked:
                    return marked
        if not snapshot.connected:
            snapshot = GameStateSnapshot(
                connected=False,
                source=self.settings.data_source,
                active_champion="Unknown",
                active_position="ANY",
                ai_status=self.shotcaller.ai_status,  # type: ignore[arg-type]
                last_ai_error=self.shotcaller.last_error,
            )
        vision_composite = (
            await asyncio.to_thread(self.capturer.build_vision_composite, snapshot.active_team)
            if self.settings.minimap_capture_enabled
            else None
        )
        return await self._dispatch_callout(
            snapshot,
            question=question,
            minimap_jpeg=vision_composite,
        )

    async def trigger_manual_check(self) -> CalloutMessage | None:
        if not self.latest_snapshot.connected:
            return None
        trigger = TriggerEvent(
            event_key=f"manual_{int(time.time())}",
            category="macro",
            summary="Player requested an immediate Challenger macro & rotation read based on current map state.",
            game_time=self.latest_snapshot.game_time,
            urgent=False,
        )
        vision_composite = (
            await asyncio.to_thread(self.capturer.build_vision_composite, self.latest_snapshot.active_team)
            if self.settings.minimap_capture_enabled
            else None
        )
        return await self._dispatch_callout(
            self.latest_snapshot,
            trigger=trigger,
            minimap_jpeg=vision_composite,
        )

    async def _dispatch_callout(
        self,
        snapshot: GameStateSnapshot,
        trigger: TriggerEvent | None = None,
        question: str | None = None,
        minimap_jpeg: bytes | None = None,
    ) -> CalloutMessage:
        recent_texts = [f"[{int(c.game_time//60):02d}:{int(c.game_time%60):02d}] {c.text}" for c in list(self.callouts)[:4]]
        if trigger and trigger.skip_ai and trigger.spoken and not question:
            # Time-critical proactive call: speak instantly, no LLM round-trip
            text, reason, prio_str, provider, latency_ms = (
                trigger.spoken,
                trigger.reason,
                trigger.category,
                "proactive-coach",
                0,
            )
        else:
            text, reason, prio_str, provider, latency_ms = await self.shotcaller.generate_callout(
                snapshot=snapshot,
                player_style=self.settings.player_style,
                trigger=trigger,
                question=question,
                minimap_jpeg=minimap_jpeg,
                recent_callouts=recent_texts,
            )

        # Keep UI immediately informed if Gemini hit an API error
        self.latest_snapshot.ai_status = self.shotcaller.ai_status  # type: ignore[assignment]
        self.latest_snapshot.last_ai_error = self.shotcaller.last_error

        if text.strip().upper() == "SILENT" and not question:
            return CalloutMessage(
                id=str(uuid.uuid4()),
                timestamp=time.time(),
                game_time=snapshot.game_time,
                priority="macro",
                category_label="SILENT",
                text="SILENT",
                reason=reason,
                trigger_summary=trigger.summary if trigger else "",
                provider=provider,
                latency_ms=latency_ms,
                used_minimap=bool(minimap_jpeg),
            )

        audio_b64: str | None = None
        audio_mime: str | None = None
        if self.settings.voice_enabled:
            audio_b64, audio_mime = await self.tts.synthesize_b64(
                text=text,
                voice=self.settings.tts_voice,
            )

        priority: CalloutPriority = (
            "qa"
            if question
            else (prio_str if prio_str in ("urgent", "macro", "tempo") else (trigger.category if trigger else "macro"))
        )
        callout = CalloutMessage(
            id=str(uuid.uuid4()),
            timestamp=time.time(),
            game_time=snapshot.game_time,
            priority=priority,
            category_label=CATEGORY_LABELS[priority],
            text=text,
            reason=reason,
            trigger_summary=f"Q: {question}" if question else (trigger.summary if trigger else "Macro update"),
            provider=provider,
            latency_ms=latency_ms,
            used_minimap=bool(minimap_jpeg),
            audio_b64=audio_b64,
            audio_mime=audio_mime,
        )
        self.callouts.appendleft(callout)
        await self.broadcast({"type": "callout", "payload": callout.model_dump()})
        await self.broadcast({"type": "state", "payload": self.latest_snapshot.model_dump()})
        return callout
