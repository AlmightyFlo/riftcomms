from __future__ import annotations

from backend.macro_engine import MacroEngine
from backend.simulator import MatchSimulator


def test_parse_snapshot_map_structures_and_wave_clock():
    sim = MatchSimulator(start_game_time=750.0, speed=1.0)
    raw = sim.get_payload()
    engine = MacroEngine()

    snap = engine.parse_snapshot(raw, source="simulator")
    assert snap.connected is True
    assert snap.active_champion == "Ahri"
    assert snap.active_position == "MIDDLE"
    assert snap.active_has_tp is True
    # Turret_T2_R_03_A fell at 735s -> Enemy BOT outer tower should be marked down
    assert snap.lanes["BOT"].enemy_outer_alive is False
    assert snap.lanes["TOP"].enemy_outer_alive is True
    assert len(snap.matchups) == 5
    assert snap.wave_clock.wave_number >= 20


def test_detect_dragon_prep_and_cooldown():
    sim = MatchSimulator(start_game_time=250.0, speed=1.0)
    engine = MacroEngine()

    raw = sim.get_payload()
    snap = engine.parse_snapshot(raw, source="simulator")
    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=100.0)
    assert len(triggers) == 1
    assert triggers[0].event_key.startswith("dragon_")

    triggers_again = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=105.0)
    assert triggers_again == []


def test_dead_player_gets_respawn_plan_not_push_calls():
    sim = MatchSimulator(start_game_time=250.0, speed=1.0)
    raw = sim.get_payload()
    for p in raw["allPlayers"]:
        if p["championName"] == "Ahri":
            p["isDead"] = True
            p["respawnTimer"] = 6.0
    engine = MacroEngine()
    snap = engine.parse_snapshot(raw, source="simulator")
    assert snap.active_is_dead is True

    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=10, now_wall=100.0)
    assert len(triggers) == 1
    assert triggers[0].event_key.startswith("respawn_plan")


def test_outnumbered_triggers_give_and_trade():
    sim = MatchSimulator(start_game_time=305.0, speed=1.0)
    raw = sim.get_payload()
    # Two allies dead while Dragon is live
    for p in raw["allPlayers"]:
        if p["championName"] in ("Lee Sin", "Thresh"):
            p["isDead"] = True
            p["respawnTimer"] = 24.0
    engine = MacroEngine()
    snap = engine.parse_snapshot(raw, source="simulator")

    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=10, now_wall=100.0)
    assert len(triggers) == 1
    assert triggers[0].event_key.startswith("give_and_trade")
    assert triggers[0].urgent is True


def test_detect_enemy_jungler_down_urgent_trigger():
    sim = MatchSimulator(start_game_time=340.0, speed=1.0)
    engine = MacroEngine()

    raw = sim.get_payload()
    snap = engine.parse_snapshot(raw, source="simulator")
    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=200.0)
    assert len(triggers) == 1
    assert triggers[0].urgent is True
    assert triggers[0].event_key.startswith("enemy_jg_down")
