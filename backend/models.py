from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


CalloutPriority = Literal["urgent", "macro", "tempo", "qa"]
DataSourceMode = Literal["live", "simulator"]
PlayerStyle = Literal["aggressive", "balanced", "scaling"]


class PlayerSnapshot(BaseModel):
    riot_id: str
    champion: str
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
    item_gold_value: int = 0
    summoner_spells: list[str] = Field(default_factory=list)


class ObjectiveTimer(BaseModel):
    key: str
    name: str
    status: Literal["up", "spawning_soon", "countdown", "expired"]
    seconds_remaining: int | None = None
    next_spawn_time: int | None = None
    ally_count: int = 0
    enemy_count: int = 0
    detail: str = ""


class GameStateSnapshot(BaseModel):
    connected: bool = False
    source: DataSourceMode = "live"
    game_mode: str = "CLASSIC"
    game_time: float = 0.0
    active_player_name: str = ""
    active_champion: str = ""
    active_team: Literal["ORDER", "CHAOS"] = "ORDER"
    active_position: str = ""
    active_level: int = 1
    current_gold: int = 0
    current_hp_pct: int = 100
    ally_kills: int = 0
    enemy_kills: int = 0
    ally_towers_taken: int = 0
    enemy_towers_taken: int = 0
    ally_dragons: int = 0
    enemy_dragons: int = 0
    ally_grubs: int = 0
    enemy_grubs: int = 0
    players: list[PlayerSnapshot] = Field(default_factory=list)
    objectives: list[ObjectiveTimer] = Field(default_factory=list)
    minimap_preview_b64: str | None = None


class TriggerEvent(BaseModel):
    event_key: str
    category: CalloutPriority
    summary: str
    game_time: float
    urgent: bool = False
    context_notes: list[str] = Field(default_factory=list)


class CalloutMessage(BaseModel):
    id: str
    timestamp: float
    game_time: float
    priority: CalloutPriority
    category_label: str
    text: str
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
    minimap_monitor_index: int | None = Field(default=None, ge=1)
    minimap_region_left: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_top: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_right: float | None = Field(default=None, ge=0.0, le=1.0)
    minimap_region_bottom: float | None = Field(default=None, ge=0.0, le=1.0)
    simulator_speed: float | None = Field(default=None, ge=1.0, le=30.0)


class PublicConfig(BaseModel):
    has_gemini_key: bool
    gemini_model: str
    data_source: DataSourceMode
    callout_cooldown_seconds: int
    voice_enabled: bool
    tts_voice: str
    player_style: PlayerStyle
    minimap_capture_enabled: bool
    minimap_monitor_index: int
    minimap_region_left: float
    minimap_region_top: float
    minimap_region_right: float
    minimap_region_bottom: float
    simulator_speed: float


class AskCoachRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)
