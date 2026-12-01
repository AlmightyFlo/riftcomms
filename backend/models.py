from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


CalloutPriority = Literal["urgent", "macro", "tempo", "qa"]
DataSourceMode = Literal["live", "simulator"]
PlayerStyle = Literal["aggressive", "balanced", "scaling"]
LaneName = Literal["TOP", "MID", "BOT"]
RoleOverride = Literal["AUTO", "TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]


class PlayerSnapshot(BaseModel):
    riot_id: str
    champion: str
    champion_key: str = ""
    team: Literal["ORDER", "CHAOS"]
    position: str = ""
    level: int = 1
    kills: int = 0
    deaths: int = 0
    assists: int = 0
    cs: int = 0
    ward_score: float = 0.0
    is_dead: bool = False
    respawn_timer: float = 0.0
    items: list[str] = Field(default_factory=list)
    item_ids: list[int] = Field(default_factory=list)
    completed_items: list[str] = Field(default_factory=list)
    item_gold_value: int = 0
    summoner_spells: list[str] = Field(default_factory=list)


class LaneMatchup(BaseModel):
    position: str
    ally_champion: str = ""
    enemy_champion: str = ""
    ally_gold_value: int = 0
    enemy_gold_value: int = 0
    gold_diff: int = 0
    level_diff: int = 0
    cs_diff: int = 0
    advantage: Literal["ally", "even", "enemy"] = "even"


class LaneStructureState(BaseModel):
    ally_outer_alive: bool = True
    ally_inner_alive: bool = True
    ally_inhib_turret_alive: bool = True
    enemy_outer_alive: bool = True
    enemy_inner_alive: bool = True
    enemy_inhib_turret_alive: bool = True


class WaveClockState(BaseModel):
    next_wave_in_sec: int = 0
    is_next_wave_cannon: bool = False
    wave_number: int = 0
    phase: Literal["early_laning", "mid_game", "late_game"] = "early_laning"


class ObjectiveTimer(BaseModel):
    key: str
    name: str
    status: Literal["up", "spawning_soon", "countdown", "expired"]
    seconds_remaining: int | None = None
    next_spawn_time: int | None = None
    ally_count: int = 0
    enemy_count: int = 0
    detail: str = ""


class MinimapMarker(BaseModel):
    """An enemy champion icon detected on the captured minimap (normalized 0-1 coords)."""

    x: float
    y: float
    radius: float = 0.0
    region: str = ""
    champion: str = ""
    is_jungler: bool = False
    confidence: float = 0.0


class DangerWindow(BaseModel):
    """A time window where a gank is likely (shown on the gank-danger timeline)."""

    start: float
    end: float
    label: str
    lanes: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "medium"


class JunglerIntel(BaseModel):
    champion: str = ""
    status: Literal["unknown", "visible", "farming", "missing", "dead", "in_base"] = "unknown"
    last_seen_region: str = ""
    last_seen_label: str = ""
    last_seen_time: float | None = None
    last_seen_source: str = ""
    predicted_side: Literal["TOP", "BOT", "UNKNOWN"] = "UNKNOWN"
    seconds_since_farm: int | None = None
    respawn_in: int = 0
    level: int = 1
    lane_threat: dict[str, int] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class WaveAdvice(BaseModel):
    action: Literal["PUSH", "SLOW_PUSH", "FREEZE", "CRASH_RECALL", "HOLD", "ROTATE", "PLAY_SAFE", "NONE"] = "NONE"
    headline: str = ""
    reasons: list[str] = Field(default_factory=list)
    lane: str = ""


class EnemySpellState(BaseModel):
    champion: str
    position: str = ""
    spell: str
    ready_at: float | None = None
    seconds_left: int = 0
    up: bool = True


class RecallAdvice(BaseModel):
    verdict: Literal["STAY", "RECALL_AFTER_WAVE", "RECALL_NOW", "OVERSTAYING"] = "STAY"
    headline: str = ""
    reasons: list[str] = Field(default_factory=list)
    gold: int = 0
    target_item: str = ""
    remaining_cost: int = 0
    best_buy: str = ""
    best_buy_cost: int = 0
    value: int = 0
    has_control_ward: bool = False


class VisionTip(BaseModel):
    key: str
    text: str
    priority: Literal["low", "medium", "high"] = "medium"


class GankTarget(BaseModel):
    lane: str
    score: int
    verdict: Literal["GANK", "MAYBE", "AVOID"] = "MAYBE"
    reasons: list[str] = Field(default_factory=list)


class JungleCoach(BaseModel):
    gank_targets: list[GankTarget] = Field(default_factory=list)
    counter_jungle: str = ""
    objective_plan: str = ""
    path_hint: str = ""


class MatchupPrep(BaseModel):
    """Pre-game plan built in champ select (League client) or at game start."""

    phase: Literal["none", "champ_select", "in_game"] = "none"
    my_champion: str = ""
    my_role: str = ""
    allies: list[str] = Field(default_factory=list)
    enemies: list[str] = Field(default_factory=list)
    lane_opponent: str = ""
    enemy_jungler: str = ""
    headline: str = ""
    lane_plan: list[str] = Field(default_factory=list)
    power_spikes: list[str] = Field(default_factory=list)
    jungle_threat: list[str] = Field(default_factory=list)
    win_condition: str = ""
    source: str = "offline"


class GamePlan(BaseModel):
    """Periodic AI strategic read (judgment-heavy work for the LLM)."""

    game_time: float = 0.0
    win_condition: str = ""
    next_90s: str = ""
    focus: str = ""
    risk: str = ""
    source: str = ""
    trigger: str = ""


class CoachState(BaseModel):
    """Proactive coaching layer: always-on decision support computed every tick."""

    enabled: bool = True
    ranked_safe: bool = False
    my_lane: str = ""
    danger_level: Literal["low", "medium", "high"] = "low"
    danger_score: int = 0
    danger_reasons: list[str] = Field(default_factory=list)
    wave: WaveAdvice = Field(default_factory=WaveAdvice)
    jungler: JunglerIntel = Field(default_factory=JunglerIntel)
    danger_windows: list[DangerWindow] = Field(default_factory=list)
    minimap_markers: list[MinimapMarker] = Field(default_factory=list)
    minimap_tracking: bool = False
    recall: RecallAdvice = Field(default_factory=RecallAdvice)
    vision: list[VisionTip] = Field(default_factory=list)
    jungle: JungleCoach | None = None
    spells: list["EnemySpellState"] = Field(default_factory=list)


class GameStateSnapshot(BaseModel):
    connected: bool = False
    source: DataSourceMode = "live"
    game_mode: str = "CLASSIC"
    game_time: float = 0.0
    active_player_name: str = ""
    active_champion: str = ""
    active_team: Literal["ORDER", "CHAOS"] = "ORDER"
    active_position: str = ""
    active_archetype: str = ""
    active_level: int = 1
    active_is_dead: bool = False
    active_respawn_timer: float = 0.0
    active_has_tp: bool = False
    current_gold: int = 0
    current_hp_pct: int = 100
    current_resource_pct: int = 100
    ally_kills: int = 0
    enemy_kills: int = 0
    ally_team_item_gold: int = 0
    enemy_team_item_gold: int = 0
    ally_towers_taken: int = 0
    enemy_towers_taken: int = 0
    ally_dragons: int = 0
    enemy_dragons: int = 0
    ally_grubs: int = 0
    enemy_grubs: int = 0
    strong_side: str = "EVEN"
    weak_side: str = "EVEN"
    lanes: dict[str, LaneStructureState] = Field(default_factory=dict)
    matchups: list[LaneMatchup] = Field(default_factory=list)
    wave_clock: WaveClockState = Field(default_factory=WaveClockState)
    recent_events: list[str] = Field(default_factory=list)
    players: list[PlayerSnapshot] = Field(default_factory=list)
    objectives: list[ObjectiveTimer] = Field(default_factory=list)
    minimap_preview_b64: str | None = None
    minimap_status: str = ""
    ai_status: Literal["live_ai", "offline_no_key", "api_error"] = "offline_no_key"
    last_ai_error: str | None = None
    coach: CoachState = Field(default_factory=CoachState)
    prep: MatchupPrep = Field(default_factory=MatchupPrep)
    game_plan: GamePlan | None = None


class TriggerEvent(BaseModel):
    event_key: str
    category: CalloutPriority
    summary: str
    game_time: float
    urgent: bool = False
    context_notes: list[str] = Field(default_factory=list)
    # Proactive calls carry their own ready-to-speak line and skip the LLM round-trip,
    # so time-critical warnings (gank danger, jungler spotted) are voiced instantly.
    spoken: str | None = None
    reason: str = ""
    skip_ai: bool = False


class CalloutMessage(BaseModel):
    id: str
    timestamp: float
    game_time: float
    priority: CalloutPriority
    category_label: str
    text: str
    reason: str = ""
    trigger_summary: str
    provider: str
    latency_ms: int = 0
    used_minimap: bool = False
    audio_b64: str | None = None
    audio_mime: str | None = None


class RuntimeConfigPatch(BaseModel):
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    data_source: DataSourceMode | None = None
    callout_cooldown_seconds: int | None = Field(default=None, ge=5, le=120)
    voice_enabled: bool | None = None
    tts_voice: str | None = None
    player_style: PlayerStyle | None = None
    minimap_capture_enabled: bool | None = None
    minimap_capture_mode: Literal["auto_league", "monitor"] | None = None
    minimap_monitor_index: int | None = Field(default=None, ge=1)
    minimap_region_left: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_top: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_right: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_bottom: float | None = Field(default=None, ge=0.0, le=1.0)
    simulator_speed: float | None = Field(default=None, ge=1.0, le=30.0)
    proactive_enabled: bool | None = None
    league_install_path: str | None = None
    ai_game_plan_enabled: bool | None = None
    ranked_safe_mode: bool | None = None
    role_override: RoleOverride | None = None


class PublicConfig(BaseModel):
    has_gemini_key: bool
    gemini_model: str
    data_source: DataSourceMode
    callout_cooldown_seconds: int
    voice_enabled: bool
    tts_voice: str
    player_style: PlayerStyle
    minimap_capture_enabled: bool
    minimap_capture_mode: Literal["auto_league", "monitor"]
    minimap_monitor_index: int
    minimap_region_left: float
    minimap_region_top: float
    minimap_region_right: float
    minimap_region_bottom: float
    simulator_speed: float
    proactive_enabled: bool
    league_install_path: str
    ai_game_plan_enabled: bool
    ranked_safe_mode: bool
    role_override: RoleOverride


class AskCoachRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)


class MarkSpellRequest(BaseModel):
    champion: str
    spell: str
