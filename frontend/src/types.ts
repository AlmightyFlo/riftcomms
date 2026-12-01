export type CalloutPriority = "urgent" | "macro" | "tempo" | "qa";
export type DataSourceMode = "live" | "simulator";
export type PlayerStyle = "aggressive" | "balanced" | "scaling";

export interface PlayerSnapshot {
  riot_id: string;
  champion: string;
  team: "ORDER" | "CHAOS";
  position: string;
  level: number;
  kills: number;
  deaths: number;
  assists: number;
  cs: number;
  ward_score: number;
  is_dead: boolean;
  respawn_timer: number;
  items: string[];
  completed_items: string[];
  item_gold_value: number;
  summoner_spells: string[];
}

export interface LaneMatchup {
  position: string;
  ally_champion: string;
  enemy_champion: string;
  ally_gold_value: number;
  enemy_gold_value: number;
  gold_diff: number;
  level_diff: number;
  cs_diff: number;
  advantage: "ally" | "even" | "enemy";
}

export interface LaneStructureState {
  ally_outer_alive: boolean;
  ally_inner_alive: boolean;
  ally_inhib_turret_alive: boolean;
  enemy_outer_alive: boolean;
  enemy_inner_alive: boolean;
  enemy_inhib_turret_alive: boolean;
}

export interface WaveClockState {
  next_wave_in_sec: number;
  is_next_wave_cannon: boolean;
  wave_number: number;
  phase: "early_laning" | "mid_game" | "late_game";
}

export interface ObjectiveTimer {
  key: string;
  name: string;
  status: "up" | "spawning_soon" | "countdown" | "expired";
  seconds_remaining: number | null;
  next_spawn_time: number | null;
  ally_count: number;
  enemy_count: number;
  detail: string;
}

export interface GameStateSnapshot {
  connected: boolean;
  source: DataSourceMode;
  game_mode: string;
  game_time: number;
  active_player_name: string;
  active_champion: string;
  active_team: "ORDER" | "CHAOS";
  active_position: string;
  active_archetype: string;
  active_level: number;
  active_is_dead: boolean;
  active_respawn_timer: number;
  active_has_tp: boolean;
  current_gold: number;
  current_hp_pct: number;
  current_resource_pct: number;
  ally_kills: number;
  enemy_kills: number;
  ally_team_item_gold: number;
  enemy_team_item_gold: number;
  ally_towers_taken: number;
  enemy_towers_taken: number;
  ally_dragons: number;
  enemy_dragons: number;
  ally_grubs: number;
  enemy_grubs: number;
  strong_side: string;
  weak_side: string;
  lanes: Record<string, LaneStructureState>;
  matchups: LaneMatchup[];
  wave_clock: WaveClockState;
  recent_events: string[];
  players: PlayerSnapshot[];
  objectives: ObjectiveTimer[];
  minimap_preview_b64: string | null;
  minimap_status: string;
  ai_status: "live_ai" | "offline_no_key" | "api_error";
  last_ai_error: string | null;
}

export interface CalloutMessage {
  id: string;
  timestamp: number;
  game_time: number;
  priority: CalloutPriority;
  category_label: string;
  text: string;
  reason: string;
  trigger_summary: string;
  provider: string;
  latency_ms: number;
  used_minimap: boolean;
  audio_b64: string | null;
  audio_mime: string | null;
}

export interface PublicConfig {
  has_gemini_key: boolean;
  gemini_model: string;
  data_source: DataSourceMode;
  callout_cooldown_seconds: number;
  voice_enabled: boolean;
  tts_voice: string;
  player_style: PlayerStyle;
  minimap_capture_enabled: boolean;
  minimap_capture_mode: "auto_league" | "monitor";
  minimap_monitor_index: number;
  minimap_region_left: number;
  minimap_region_top: number;
  minimap_region_right: number;
  minimap_region_bottom: number;
  simulator_speed: number;
}

export interface RuntimeConfigPatch {
  gemini_api_key?: string;
  gemini_model?: string;
  data_source?: DataSourceMode;
  callout_cooldown_seconds?: number;
  voice_enabled?: boolean;
  tts_voice?: string;
  player_style?: PlayerStyle;
  minimap_capture_enabled?: boolean;
  minimap_capture_mode?: "auto_league" | "monitor";
  minimap_monitor_index?: number;
  minimap_region_left?: number;
  minimap_region_top?: number;
  minimap_region_right?: number;
  minimap_region_bottom?: number;
  simulator_speed?: number;
}

export function formatClock(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "--:--";
  const s = Math.max(0, Math.floor(seconds));
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}
