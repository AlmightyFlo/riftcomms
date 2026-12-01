from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.macro_engine import format_clock
from backend.map_state import get_role_macro_rules
from backend.models import GamePlan, GameStateSnapshot, MatchupPrep, PlayerStyle, TriggerEvent

logger = logging.getLogger(__name__)


class StructuredCalloutResult(BaseModel):
    speak: bool = Field(description="False if nothing genuinely actionable or non-redundant should be called.")
    priority: Literal["urgent", "macro", "tempo"] = Field(default="macro")
    callout: str = Field(description="Punchy spoken voice command (<=15 words for proactive, <=26 words for Q&A). Plain spoken English, no markdown.")
    reason: str = Field(description="One crisp tactical sentence explaining WHY based on exact towers, gold/item leads, timers, or deaths.")


SYSTEM_INSTRUCTION = """You are RiftComms, a Challenger-tier League of Legends macro coach and live voice shotcaller.

You receive COMPLETE live telemetry: exact standing/broken towers per lane, lane-by-lane gold & level diffs, Strong Side vs Weak Side, completed items, summoner spells (including Teleport), HP/mana/gold, wave & cannon clock, recent 90s events, your last 4 callouts, and optionally a side-by-side T-6s vs NOW minimap image.

STRICT COACHING RULES (NEVER VIOLATE):
1. NEVER give generic textbook slop ("ward river and play around jungler"). Every call MUST cite the concrete game state (e.g. "Bot T1 down -> swap Mid", "Enemy Jg dead 28s -> force Baron", "2 allies dead -> give Drag, take Top T2", "Hold 1,450g -> crash cannon wave & base").
2. RESPECT RECALL MATH: Recall (8s) + walk to river (~26s) = ~34s.
   - NEVER tell someone with < 900g and > 60% HP to base.
   - NEVER tell someone to recall when an objective spawns in < 38s (they will miss it).
3. RESPECT NUMBERS & STRONG SIDE:
   - If 2+ allies are dead and enemies are alive, NEVER call to contest an objective 3v5. Call a specific cross-map trade (open T2 tower, opposite camps, or safe wave clear).
   - Play around your STRONG SIDE and respect enemy completed item spikes.
4. RESPECT ROLE & TELEPORT:
   - TOP/MID with Teleport: play opposite side of the next major objective mid/late game to threaten T2 and draw pressure.
   - ADC: once either Bot T1 falls, immediately swap Mid; never facecheck fog.
   - SUPPORT: recall at T-65s before objectives to refill wards, move with jungler at T-45s.
   - JUNGLE: track Smite advantage and cross-map trades.
5. NEVER REPEAT YOURSELF: Check `recent_callouts`. If you already made this exact call in the last 45s and nothing changed, set `speak: false`.
6. MINIMAP VISION (when attached): Compare the left frame (T-Ns) and right frame (NOW) to spot roams, collapses, and side-lane wave pushes. Never invent fog-of-war locations.
7. PROACTIVE COACH DATA: `coach` holds the deterministic wave call (PUSH / SLOW_PUSH / FREEZE / CRASH_RECALL / ROTATE / PLAY_SAFE), gank danger for the player's lane, and enemy jungler intel (last seen region and age, farming vs missing, predicted side, threat % per lane). Use it: never tell the player to push when danger is high and they are not ahead, and cite where the enemy jungler was last seen.
8. SPOKEN STYLE: `callout` is spoken directly into the player's headset. Keep it ultra-crisp, decisive, plain spoken English (no markdown, no symbols, no fluff). Put the detailed tactical justification in `reason`.
"""


def _tower_summary(snapshot: GameStateSnapshot) -> dict[str, str]:
    summary: dict[str, str] = {}
    for lane, st in snapshot.lanes.items():
        ally_broken = []
        if not st.ally_outer_alive:
            ally_broken.append("T1")
        if not st.ally_inner_alive:
            ally_broken.append("T2")
        if not st.ally_inhib_turret_alive:
            ally_broken.append("T3")

        enemy_broken = []
        if not st.enemy_outer_alive:
            enemy_broken.append("T1")
        if not st.enemy_inner_alive:
            enemy_broken.append("T2")
        if not st.enemy_inhib_turret_alive:
            enemy_broken.append("T3")

        summary[lane] = (
            f"ally_lost=[{','.join(ally_broken) or 'none'}] "
            f"enemy_lost=[{','.join(enemy_broken) or 'none'}]"
        )
    return summary


def build_compact_state_dict(
    snapshot: GameStateSnapshot,
    player_style: PlayerStyle,
    recent_callouts: list[str] | None = None,
) -> dict[str, Any]:
    allies = [p for p in snapshot.players if p.team == snapshot.active_team]
    enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
    me = next(
        (p for p in allies if p.champion == snapshot.active_champion),
        None,
    )

    return {
        "clock": format_clock(snapshot.game_time),
        "phase": snapshot.wave_clock.phase,
        "wave_clock": {
            "next_wave_in_s": snapshot.wave_clock.next_wave_in_sec,
            "next_is_cannon": snapshot.wave_clock.is_next_wave_cannon,
        },
        "you": {
            "champion": snapshot.active_champion,
            "role": snapshot.active_position or "UNKNOWN",
            "archetype": snapshot.active_archetype,
            "team": "BLUE" if snapshot.active_team == "ORDER" else "RED",
            "level": snapshot.active_level,
            "is_dead": snapshot.active_is_dead,
            "respawn_s": int(snapshot.active_respawn_timer),
            "has_teleport": snapshot.active_has_tp,
            "spells": me.summoner_spells if me else [],
            "unspent_gold": snapshot.current_gold,
            "hp_pct": snapshot.current_hp_pct,
            "mana_pct": snapshot.current_resource_pct,
            "completed_items": me.completed_items if me else [],
            "style": player_style,
        },
        "role_rule": get_role_macro_rules(
            snapshot.active_position,
            snapshot.active_archetype,
            snapshot.active_has_tp,
        ),
        "map_control": {
            "kills": f"{snapshot.ally_kills}-{snapshot.enemy_kills}",
            "team_item_gold_diff": snapshot.ally_team_item_gold - snapshot.enemy_team_item_gold,
            "strong_side": snapshot.strong_side,
            "weak_side": snapshot.weak_side,
            "dragons": f"{snapshot.ally_dragons}-{snapshot.enemy_dragons}",
            "grubs": f"{snapshot.ally_grubs}-{snapshot.enemy_grubs}",
            "turrets": _tower_summary(snapshot),
        },
        "lane_matchups": [
            f"{m.position}: {m.ally_champion} vs {m.enemy_champion} (gold_diff={m.gold_diff:+d}, lvl={m.level_diff:+d}, cs={m.cs_diff:+d}, adv={m.advantage})"
            for m in snapshot.matchups
        ],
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
        "enemy_spikes": [
            f"{p.champion}({p.position[:3]} {p.kills}/{p.deaths}/{p.assists}): {', '.join(p.completed_items)}"
            for p in enemies
            if p.completed_items
        ],
        "ally_spikes": [
            f"{p.champion}({p.position[:3]} {p.kills}/{p.deaths}/{p.assists}): {', '.join(p.completed_items)}"
            for p in allies
            if p.completed_items
        ],
        "coach": _coach_summary(snapshot),
        "recent_events_90s": snapshot.recent_events,
        "recent_callouts": (recent_callouts or [])[:4],
    }


def _coach_summary(snapshot: GameStateSnapshot) -> dict[str, Any]:
    c = snapshot.coach
    if not c.enabled:
        return {}
    jg = c.jungler
    age = int(snapshot.game_time - jg.last_seen_time) if jg.last_seen_time is not None else None
    return {
        "my_lane": c.my_lane,
        "wave_call": c.wave.action,
        "wave_headline": c.wave.headline,
        "gank_danger": f"{c.danger_level} ({c.danger_score}%)",
        "enemy_jungler": {
            "champ": jg.champion,
            "status": jg.status,
            "last_seen": f"{jg.last_seen_label} {age}s ago" if age is not None else "never",
            "predicted_side": jg.predicted_side,
            "no_farm_for_s": jg.seconds_since_farm,
            "lane_threat_pct": jg.lane_threat,
        },
        "next_danger_windows": [
            f"{format_clock(w.start)}-{format_clock(w.end)} {w.label}" for w in c.danger_windows[:3]
        ],
        "recall": f"{c.recall.verdict}: {c.recall.headline}",
        "enemy_spells_down": [f"{sp.champion} {sp.spell} ({sp.seconds_left}s)" for sp in c.spells if not sp.up],
        "jungle_gank_targets": [f"{g.lane} {g.score} {g.verdict}: {'; '.join(g.reasons)}" for g in (c.jungle.gank_targets if c.jungle else [])],
    }


def _find_open_enemy_tower(snapshot: GameStateSnapshot, prefer_opposite_of: str | None = None) -> str:
    order = ["TOP", "MID", "BOT"]
    if prefer_opposite_of == "BOT":
        order = ["TOP", "MID", "BOT"]
    elif prefer_opposite_of == "TOP":
        order = ["BOT", "MID", "TOP"]

    for lane in order:
        st = snapshot.lanes.get(lane)
        if not st:
            continue
        if st.enemy_outer_alive:
            return f"Enemy {lane} Tier 1"
        if st.enemy_inner_alive:
            return f"Enemy {lane} Tier 2 (700g)"
    return "Mid wave pressure"


def deterministic_fallback_callout(
    snapshot: GameStateSnapshot,
    trigger: TriggerEvent | None = None,
    question: str | None = None,
) -> tuple[str, str]:
    """Context-aware offline macro fallback returning `(callout, reason)`."""
    role = snapshot.active_position.upper()
    has_tp = snapshot.active_has_tp
    dead_allies = [p for p in snapshot.players if p.team == snapshot.active_team and p.is_dead and p.respawn_timer >= 10]
    dead_enemies = [p for p in snapshot.players if p.team != snapshot.active_team and p.is_dead and p.respawn_timer >= 10]
    bot_lane = snapshot.lanes.get("BOT")
    bot_t1_fallen = bool(bot_lane and (not bot_lane.ally_outer_alive or not bot_lane.enemy_outer_alive))

    if question:
        q = question.lower()
        coach = snapshot.coach
        jgi = coach.jungler
        if any(k in q for k in ("jungle", "jgl", "jg", "gank")) and jgi.champion:
            if jgi.status == "dead":
                return (
                    f"{jgi.champion} is dead for {jgi.respawn_in} seconds. Play forward now.",
                    "Enemy jungler respawn timer from the scoreboard.",
                )
            if jgi.last_seen_time is not None:
                age = int(snapshot.game_time - jgi.last_seen_time)
                lane_threat = jgi.lane_threat.get(coach.my_lane, 0)
                return (
                    f"{jgi.champion} was last seen {jgi.last_seen_label} {age} seconds ago. Gank danger on you is {coach.danger_level}.",
                    f"Threat {lane_threat}% for {coach.my_lane}; predicted side {jgi.predicted_side}; status {jgi.status}.",
                )
            return (
                f"No info on {jgi.champion} yet. Treat your lane as gankable and keep the wave on your side.",
                "No sighting from events or minimap.",
            )
        if any(k in q for k in ("wave", "push", "freeze", "slow")) and coach.wave.headline:
            return (f"{coach.wave.headline}.", " ".join(coach.wave.reasons[:2]))

        drag = next((o for o in snapshot.objectives if o.key == "dragon"), None)
        baron = next((o for o in snapshot.objectives if o.key == "baron"), None)

        if len(dead_allies) >= 2 and ("drag" in q or "baron" in q or "fight" in q or "force" in q):
            trade = _find_open_enemy_tower(snapshot, prefer_opposite_of="BOT" if "drag" in q else "TOP")
            return (
                f"Do not contest down {len(dead_allies)} players. Trade for {trade} instead.",
                f"{len(dead_allies)} allies dead; contesting 3v5 throws tempo, cross-map structure is guaranteed gold.",
            )

        if "reset" in q or "base" in q or "recall" in q:
            if snapshot.current_gold >= 1300 or snapshot.current_hp_pct < 45:
                wave_tip = "after this cannon wave" if snapshot.wave_clock.is_next_wave_cannon else "after crashing this wave"
                return (
                    f"Yes, recall {wave_tip} to spend {snapshot.current_gold} gold.",
                    f"Holding {snapshot.current_gold}g at {snapshot.current_hp_pct}% HP; spending now beats walking late to the next fight.",
                )
            return (
                f"Stay on map. Only {snapshot.current_gold} gold and {snapshot.current_hp_pct}% HP—hold tempo.",
                "Recalling below an item spike gives away lane priority and river control for free.",
            )

        if "swap" in q or "mid" in q or "side" in q:
            if bot_t1_fallen:
                if role == "BOTTOM":
                    return (
                        "Bot tower is down—rotate Mid now so you farm safely and control both rivers.",
                        "ADC belongs Mid post-T1 to prevent side-lane picks and reach Dragon/Herald first.",
                    )
                if role == "MIDDLE":
                    return (
                        "Bot tower is down—give Mid to your ADC and catch Bot side wave.",
                        f"As {snapshot.active_champion} ({'TP up' if has_tp else 'roam tempo'}), clearing side lets your ADC farm safely Mid.",
                    )
                return (
                    "Bot tower fell—play opposite the next objective while ADC holds Mid.",
                    f"Strong side is {snapshot.strong_side}; keep Mid pushed for river control.",
                )
            return (
                "Keep standard lanes until an outer tower falls, then rotate Bot to Mid.",
                "Bot outer towers are still standing; swapping early drops wave XP and plates.",
            )

        if "drag" in q and drag:
            if role == "TOP" and has_tp:
                return (
                    f"Push Top wave opposite Dragon and threaten {_find_open_enemy_tower(snapshot, 'BOT')}; hold Teleport.",
                    "Top with TP creates cross-map numbers pressure instead of wasting 40s walking early.",
                )
            if drag.status == "up":
                return (
                    "Shove Mid priority first, then move with your jungler to control Dragon pit.",
                    f"Dragon is live ({drag.detail}); Mid priority prevents getting collapsed on in river.",
                )
            if (drag.seconds_remaining or 999) >= 45 and snapshot.current_gold >= 1050:
                return (
                    f"Dragon in {drag.seconds_remaining}s. Crash wave and recall now to spend {snapshot.current_gold} gold.",
                    "Recall + walk takes ~34s, so basing now gets your item spike back to river on spawn.",
                )
            return (
                f"Dragon in {drag.seconds_remaining}s. Push Mid and secure bot river vision before spawn.",
                f"Strong side is {snapshot.strong_side}; early river vision wins the setup.",
            )

        if "baron" in q and baron:
            if len(dead_enemies) >= 2:
                return (
                    "Two enemies dead—shove Mid and force Baron or bait their approach.",
                    f"Numbers advantage ({len(dead_enemies)} dead); enemy cannot contest pit cleanly.",
                )
            return (
                f"Push Top and Mid waves first; sweep Baron pit before starting.",
                f"Baron status: {baron.detail}. Never coinflip Baron with enemy jungler alive and no vision.",
            )

        target = _find_open_enemy_tower(snapshot)
        return (
            f"Play toward {snapshot.strong_side if snapshot.strong_side != 'EVEN' else 'Mid priority'}; look to pressure {target}.",
            f"At {format_clock(snapshot.game_time)} with {snapshot.current_gold}g, convert your strongest lane into tower/river control.",
        )

    if not trigger:
        return "SILENT", ""

    key = trigger.event_key
    if key.startswith("respawn_plan"):
        if bot_t1_fallen and role == "BOTTOM":
            return (
                "Respawning—path straight to Mid wave and stay with Support.",
                "Bot T1 is already gone; Mid gives safest farm and access to both rivers.",
            )
        return (
            f"Respawning—path to {snapshot.active_position or 'Mid'} wave, then sync with {snapshot.strong_side}.",
            f"Clean tempo out of base at {format_clock(snapshot.game_time)} prevents losing wave XP.",
        )

    if key.startswith("give_and_trade"):
        trade = _find_open_enemy_tower(snapshot, prefer_opposite_of="BOT")
        return (
            f"Give objective, {len(dead_allies)} allies dead. Trade cross-map for {trade}.",
            "Contesting outnumbered feeds kills on top of the objective; take guaranteed structure gold.",
        )

    if key.startswith("enemy_jg_down"):
        return (
            "Enemy jungler dead, no enemy Smite. Push nearest wave and force objective or invade.",
            trigger.summary,
        )

    if key.startswith("numbers_adv"):
        target = _find_open_enemy_tower(snapshot)
        return (
            f"Numbers advantage—shove immediately and take {target} or neutral objective.",
            trigger.summary,
        )

    if key.startswith("dragon_"):
        if role == "TOP" and has_tp:
            return (
                "Dragon soon—push Top wave to draw pressure and hold Teleport for the fight.",
                "Splitting Top with TP forces a 2v1 response or hands you free Top tower gold.",
            )
        if "_28" in key:
            return (
                "Dragon in 30. Too late to base—push Mid now and take river space.",
                "Recall + walk takes ~34s; moving now beats arriving late with zero vision.",
            )
        if snapshot.current_gold >= 1050 or snapshot.current_hp_pct < 55:
            return (
                f"Dragon in 60. Crash wave and recall right now for your {snapshot.current_gold} gold spike.",
                f"Basing at T-60s gets you back to bot river with fresh items and {snapshot.current_hp_pct}%->100% HP.",
            )
        return (
            "Dragon in 60. Stay on map, shove Mid priority, and light up bot river.",
            f"Healthy at {snapshot.current_hp_pct}% HP with {snapshot.current_gold}g; tempo beats a weak recall.",
        )

    if key.startswith("baron_"):
        if "_28" in key:
            return (
                "Baron in 30. Lock Mid priority, clear pit vision, play for pick.",
                "Too late to recall; river choke control decides Baron fights.",
            )
        return (
            "Baron in 60. Push side waves, base for Control Wards, group top river.",
            "Setting up vision 45s early forces the enemy to facecheck into your team.",
        )

    if key == "first_tower_swap":
        if role == "BOTTOM":
            return (
                "Outer tower fell—swap Mid now and let your solo laner catch side wave.",
                "Standard Challenger mid-game macro: ADC Mid maximizes safety and objective access.",
            )
        if role == "MIDDLE":
            return (
                "Outer tower fell—rotate to side lane so ADC takes Mid safely.",
                f"With {snapshot.active_champion}, side-lane waves preserve solo XP while opening map picks.",
            )
        return (
            "Outer tower down—play around Mid priority and pressure open Tier 2 side towers.",
            "Map just opened up; sync lane swaps before the next neutral objective.",
        )

    if key == "plates_falling_45":
        return (
            "Plates fall in 45 seconds—cash one last plate if safe, otherwise take a clean recall.",
            f"Holding {snapshot.current_gold}g at {snapshot.current_hp_pct}% HP right before mid-game transition.",
        )

    if key.startswith("gold_recall_"):
        wave_hint = "Crash this cannon wave" if snapshot.wave_clock.is_next_wave_cannon else "Crash the next wave"
        return (
            f"Sitting on {snapshot.current_gold} gold. {wave_hint} and reset before fighting.",
            "Unspent gold gives zero combat power; spend before the next skirmish.",
        )

    if key.startswith("enemy_spike_"):
        return (
            trigger.summary.split(".")[0] + ". Respect their item spike until you spend.",
            f"You still hold {snapshot.current_gold}g unspent; avoid equal fights down a completed item.",
        )

    return trigger.summary, "Live macro trigger."


class AIMatchupPrep(BaseModel):
    headline: str = Field(description="One line: the matchup and the single most important thing to respect.")
    lane_plan: list[str] = Field(description="3 concrete laning instructions for THIS matchup (levels, trading windows, wave states). Max 18 words each.")
    power_spikes: list[str] = Field(description="2-3 power spikes for you and the opponent with what to do at each. Max 18 words each.")
    jungle_threat: list[str] = Field(description="2-3 lines on the enemy jungler: likely start/first gank timing and how to play around it. Max 18 words each.")
    win_condition: str = Field(description="One sentence: how this team comp wins the game.")


class AIGamePlan(BaseModel):
    win_condition: str = Field(description="How we win from THIS state (one sentence, concrete).")
    next_90s: str = Field(description="Spoken plan for the next 90 seconds, <=16 words, plain English.")
    focus: str = Field(description="Which lane/side/objective to play around and why, one sentence.")
    risk: str = Field(description="The single biggest thing that could lose us the game right now, one sentence.")
    speak: bool = Field(description="True only if the next_90s plan is a genuinely new, important call worth interrupting the player.")


PREP_SYSTEM = """You are a Challenger League of Legends coach preparing a player in champ select / loading screen.
Be specific to the exact champions given: real trading patterns, level 2/3/6 spikes, item spikes, the enemy jungler's typical first clear and gank timing.
No generic advice. If unsure about a champion, say what to watch instead of inventing mechanics."""

PLAN_SYSTEM = """You are a Challenger League of Legends shotcaller doing a strategic read of the whole game.
You get full live telemetry plus deterministic coach data (wave call, jungler intel, recall advice, gank targets).
Your job is judgment the rules engine cannot do: weigh team comps, item spikes, map state and timers into a win condition and the next 90 seconds.
Never contradict hard facts (dead players, timers). Never repeat generic advice. Set speak=false if your plan is the same as before or obvious."""


def offline_game_plan(snapshot: GameStateSnapshot, trigger: str) -> GamePlan:
    c = snapshot.coach
    gold_diff = snapshot.ally_team_item_gold - snapshot.enemy_team_item_gold
    upcoming = sorted(
        (o for o in snapshot.objectives if o.status != "expired" and o.seconds_remaining is not None and o.seconds_remaining > 0 and o.key in ("dragon", "baron", "herald", "grubs")),
        key=lambda o: o.seconds_remaining or 0,
    )
    nxt = upcoming[0] if upcoming else None
    if gold_diff >= 2000:
        win = "You're ahead: group, force objectives and siege before their item spikes."
    elif gold_diff <= -2000:
        win = "You're behind: farm safely, defend under towers and wait for picks or their mistakes."
    else:
        win = f"Even game: play around your strong side ({snapshot.strong_side}) and the next objective."
    plan = c.wave.headline or (f"Set up for {nxt.name}" if nxt else "Farm and track their jungler")
    focus = f"{nxt.name} in {format_clock(nxt.seconds_remaining or 0)}" if nxt else "Side lanes and vision"
    risk = f"Weak side {snapshot.weak_side} getting dove" if snapshot.weak_side != "EVEN" else "Getting caught without vision"
    return GamePlan(game_time=snapshot.game_time, win_condition=win, next_90s=plan, focus=focus, risk=risk, source="offline", trigger=trigger)


class GeminiShotcaller:
    """Primary AI provider using Google Gemini 3.8 Flash (structured JSON + dual-frame vision)."""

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
        self.last_error: str | None = None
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
            self.last_error = None
            self._rebuild_client()

    def _rebuild_client(self) -> None:
        if not self.api_key:
            self._client = None
            return
        try:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        except Exception as exc:
            self.last_error = f"Client init failed: {exc}"
            logger.warning("Failed to initialize google-genai client: %s", exc)
            self._client = None

    @property
    def is_live_ai_enabled(self) -> bool:
        return self._client is not None

    @property
    def ai_status(self) -> str:
        if not self._client:
            return "offline_no_key"
        if self.last_error:
            return "api_error"
        return "live_ai"

    async def test_connection(self) -> dict[str, Any]:
        """Verifies the configured Gemini API key & model with a minimal probe."""
        if not self._client:
            return {
                "ok": False,
                "model": self.model,
                "error": "No Gemini API key configured. Paste a key from Google AI Studio first.",
            }
        t0 = time.perf_counter()
        try:
            reply, used_model = await asyncio.to_thread(self._probe_sync)
            ms = int((time.perf_counter() - t0) * 1000)
            self.last_error = None
            return {"ok": True, "model": used_model, "latency_ms": ms, "reply": reply}
        except Exception as exc:
            self.last_error = str(exc)
            return {"ok": False, "model": self.model, "error": str(exc)}

    FAILOVER_MODELS = [
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-2.5-flash",
    ]

    def _thinking_config(self, level: str, model_id: str | None = None) -> Any | None:
        from google.genai import types

        m = (model_id or self.model).lower()
        if "2.5" in m:
            return None if "pro" in m else types.ThinkingConfig(thinking_budget=0)
        if "2.0" in m or "1.5" in m:
            return None
        safe_level = "low" if level == "minimal" else level
        return types.ThinkingConfig(thinking_level=safe_level)

    def _call_one_model(
        self,
        model_id: str,
        contents: Any,
        config_kwargs: dict[str, Any],
        thinking_level: str | None,
    ) -> Any:
        from google.genai import types

        kwargs = dict(config_kwargs)
        if thinking_level is not None:
            tcfg = self._thinking_config(thinking_level, model_id=model_id)
            if tcfg is not None:
                kwargs["thinking_config"] = tcfg
        try:
            return self._client.models.generate_content(
                model=model_id,
                contents=contents,
                config=types.GenerateContentConfig(**kwargs),
            )
        except Exception as exc:
            msg = str(exc).lower()
            if "thinking_config" in kwargs and ("thinking" in msg or "level" in msg or "budget" in msg):
                kwargs.pop("thinking_config", None)
                return self._client.models.generate_content(
                    model=model_id,
                    contents=contents,
                    config=types.GenerateContentConfig(**kwargs),
                )
            raise

    @staticmethod
    def _is_transient_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(
            tok in msg
            for tok in ("503", "unavailable", "high demand", "overloaded", "429", "resource_exhausted", "getaddrinfo", "timed out", "connection")
        )

    def _generate_safe(
        self,
        contents: Any,
        config_kwargs: dict[str, Any],
        thinking_level: str | None = None,
        allow_failover: bool = True,
    ) -> tuple[Any, str]:
        """Calls the configured model with 1 quick retry + automatic failover on 503/429 spikes."""
        try:
            return self._call_one_model(self.model, contents, config_kwargs, thinking_level), self.model
        except Exception as first_exc:
            if not self._is_transient_error(first_exc):
                raise
            # Quick retry once for transient DNS / 503 blips
            time.sleep(0.5)
            try:
                return self._call_one_model(self.model, contents, config_kwargs, thinking_level), self.model
            except Exception as second_exc:
                if not allow_failover or not self._is_transient_error(second_exc):
                    raise
                # Automatic failover to fast secondary Gemini Flash models during high demand
                for fallback_model in self.FAILOVER_MODELS:
                    if fallback_model == self.model:
                        continue
                    try:
                        res = self._call_one_model(fallback_model, contents, config_kwargs, thinking_level)
                        logger.info("Primary model %s overloaded; failed over to %s", self.model, fallback_model)
                        return res, f"{fallback_model} (failover)"
                    except Exception:
                        continue
                raise second_exc

    def _probe_sync(self) -> tuple[str, str]:
        res, used_model = self._generate_safe(
            contents="Reply with OK.",
            config_kwargs={"max_output_tokens": 256},
            thinking_level="low",
            allow_failover=True,
        )
        return str(res.text or "OK").strip(), used_model

    async def generate_callout(
        self,
        snapshot: GameStateSnapshot,
        player_style: PlayerStyle,
        trigger: TriggerEvent | None = None,
        question: str | None = None,
        minimap_jpeg: bytes | None = None,
        recent_callouts: list[str] | None = None,
    ) -> tuple[str, str, str, str, int]:
        """Returns `(callout_text, reason, priority_override, provider_name, latency_ms)`."""
        t0 = time.perf_counter()

        if not self._client:
            text, reason = deterministic_fallback_callout(snapshot, trigger=trigger, question=question)
            ms = int((time.perf_counter() - t0) * 1000)
            prio = "qa" if question else (trigger.category if trigger else "macro")
            return text, reason, prio, "offline-macro-engine", ms

        state_json = json.dumps(
            build_compact_state_dict(snapshot, player_style, recent_callouts=recent_callouts),
            separators=(",", ":"),
        )
        if question:
            prompt = (
                f"LIVE_STATE={state_json}\n"
                f"PLAYER_QUESTION=\"{question}\"\n"
                "Answer directly as a Challenger shotcaller. Set speak=true, callout <= 26 words, and give a crisp tactical reason citing concrete state."
            )
        else:
            trigger_text = trigger.summary if trigger else "Live macro rotation check"
            prompt = (
                f"LIVE_STATE={state_json}\n"
                f"TRIGGER=\"{trigger_text}\"\n"
                "Evaluate if a live voice callout adds genuine macro value right now. "
                "If redundant or unhelpful, set speak=false. Otherwise set speak=true, callout <= 15 words, and concrete reason."
            )

        try:
            decision, used_model = await asyncio.to_thread(self._call_gemini_structured_sync, prompt, minimap_jpeg)
            self.last_error = None
            ms = int((time.perf_counter() - t0) * 1000)
            if not decision.speak and not question:
                return "SILENT", decision.reason, decision.priority, f"gemini:{used_model}", ms
            cleaned = " ".join(decision.callout.replace("*", "").replace("#", "").strip().split())
            reason = " ".join(decision.reason.strip().split())
            return cleaned or "SILENT", reason, ("qa" if question else decision.priority), f"gemini:{used_model}", ms
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Gemini call failed (%s); falling back to offline macro engine", exc)
            text, reason = deterministic_fallback_callout(snapshot, trigger=trigger, question=question)
            ms = int((time.perf_counter() - t0) * 1000)
            prio = "qa" if question else (trigger.category if trigger else "macro")
            return text, f"{reason} (Gemini fallback: {str(exc)[:110]})", prio, "offline-fallback", ms

    def _call_gemini_structured_sync(self, prompt: str, minimap_jpeg: bytes | None) -> tuple[StructuredCalloutResult, str]:
        from google.genai import types

        contents: list[Any] = [prompt]
        if minimap_jpeg:
            contents.append(types.Part.from_bytes(data=minimap_jpeg, mime_type="image/jpeg"))

        response, used_model = self._generate_safe(
            contents=contents,
            config_kwargs={
                "system_instruction": SYSTEM_INSTRUCTION,
                "temperature": 0.25,
                # Gemini 3 counts thinking tokens inside max_output_tokens; give ample headroom so JSON never truncates
                "max_output_tokens": 2048,
                "response_mime_type": "application/json",
                "response_schema": StructuredCalloutResult,
            },
            thinking_level="low",
        )
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, StructuredCalloutResult):
            return parsed, used_model
        raw_text = str(response.text or "").strip()
        return StructuredCalloutResult.model_validate_json(raw_text), used_model

    def _structured_sync(self, system: str, prompt: str, schema: type[BaseModel], max_tokens: int = 4096) -> Any:
        response, _used_model = self._generate_safe(
            contents=[prompt],
            config_kwargs={
                "system_instruction": system,
                "temperature": 0.3,
                "max_output_tokens": max(4096, max_tokens),
                "response_mime_type": "application/json",
                "response_schema": schema,
            },
            thinking_level="low",
        )
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, schema):
            return parsed
        return schema.model_validate_json(str(response.text or "").strip())

    async def generate_matchup_prep(self, base: MatchupPrep) -> MatchupPrep:
        """AI matchup plan; returns `base` (rule-based) if no key or on error."""
        if not self._client:
            return base
        ctx = {
            "phase": base.phase,
            "you": f"{base.my_champion} ({base.my_role})",
            "allies": base.allies,
            "enemies": base.enemies,
            "lane_opponent": base.lane_opponent or "unknown yet",
            "enemy_jungler": base.enemy_jungler or "unknown",
            "rule_based_hints": base.lane_plan + base.power_spikes + base.jungle_threat,
        }
        try:
            res: AIMatchupPrep = await asyncio.to_thread(
                self._structured_sync, PREP_SYSTEM, f"MATCHUP={json.dumps(ctx)}", AIMatchupPrep, 700
            )
            self.last_error = None
            return base.model_copy(
                update={
                    "headline": res.headline,
                    "lane_plan": res.lane_plan[:4],
                    "power_spikes": res.power_spikes[:3],
                    "jungle_threat": res.jungle_threat[:3],
                    "win_condition": res.win_condition,
                    "source": f"gemini:{self.model}",
                }
            )
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Gemini matchup prep failed: %s", exc)
            return base

    async def generate_game_plan(
        self,
        snapshot: GameStateSnapshot,
        player_style: PlayerStyle,
        trigger: str,
        previous: GamePlan | None,
        prep: MatchupPrep | None,
    ) -> tuple[GamePlan, bool]:
        """Returns (plan, should_speak)."""
        if not self._client:
            return offline_game_plan(snapshot, trigger), False
        state = build_compact_state_dict(snapshot, player_style)
        state["team_comps"] = {
            "allies": [p.champion for p in snapshot.players if p.team == snapshot.active_team],
            "enemies": [p.champion for p in snapshot.players if p.team != snapshot.active_team],
        }
        if prep and prep.win_condition:
            state["pregame_win_condition"] = prep.win_condition
        prompt = (
            f"LIVE_STATE={json.dumps(state, separators=(',', ':'))}\n"
            f"WHY_NOW=\"{trigger}\"\n"
            f"PREVIOUS_PLAN={json.dumps(previous.model_dump() if previous else None)}"
        )
        try:
            res: AIGamePlan = await asyncio.to_thread(self._structured_sync, PLAN_SYSTEM, prompt, AIGamePlan, 500)
            self.last_error = None
            plan = GamePlan(
                game_time=snapshot.game_time,
                win_condition=res.win_condition,
                next_90s=" ".join(res.next_90s.replace("*", "").split()),
                focus=res.focus,
                risk=res.risk,
                source=f"gemini:{self.model}",
                trigger=trigger,
            )
            return plan, bool(res.speak)
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("Gemini game plan failed: %s", exc)
            return offline_game_plan(snapshot, trigger), False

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
