from __future__ import annotations

from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")

    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8765)

    data_source: Literal["live", "simulator"] = Field(default="live")
    poll_interval_seconds: float = Field(default=1.5, ge=0.5, le=10.0)

    callout_cooldown_seconds: int = Field(default=18, ge=5, le=120)
    voice_enabled: bool = Field(default=True)
    tts_voice: str = Field(default="en-US-GuyNeural")
    player_style: Literal["aggressive", "balanced", "scaling"] = Field(default="balanced")

    minimap_capture_enabled: bool = Field(default=False)
    minimap_capture_mode: Literal["auto_league", "monitor"] = Field(default="auto_league")
    minimap_monitor_index: int = Field(default=1, ge=1)
    minimap_region_left: float = Field(default=0.845, ge=0.0, le=1.0)
    minimap_region_top: float = Field(default=0.735, ge=0.0, le=1.0)
    minimap_region_right: float = Field(default=0.995, ge=0.0, le=1.0)
    minimap_region_bottom: float = Field(default=0.995, ge=0.0, le=1.0)

    simulator_speed: float = Field(default=6.0, ge=1.0, le=30.0)

    # Proactive coaching (wave management, jungler tracking, gank danger)
    proactive_enabled: bool = Field(default=True)
    # Ranked-safe: keep passive timers/tracking on screen but mute live directive voice calls.
    ranked_safe_mode: bool = Field(default=False)
    # League client folder (for champ select prep via the client's lockfile)
    league_install_path: str = Field(default=r"C:\Riot Games\League of Legends")
    # Periodic AI strategic read (needs a Gemini key)
    ai_game_plan_enabled: bool = Field(default=True)
    role_override: Literal["AUTO", "TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"] = Field(default="AUTO")


settings = Settings()
