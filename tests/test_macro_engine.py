from __future__ import annotations

from backend.macro_engine import MacroEngine
from backend.simulator import MatchSimulator


def test_parse_snapshot_and_objective_timers():
    sim = MatchSimulator(start_game_time=255.0, speed=1.0)
    raw = sim.get_payload()
    engine = MacroEngine()

    snap = engine.parse_snapshot(raw, source="simulator")
    assert snap.connected is True
    assert snap.active_champion == "Ahri"
    assert snap.active_position == "MIDDLE"
    assert snap.active_team == "ORDER"

    obj_map = {o.key: o for o in snap.objectives}
    assert obj_map["dragon"].status == "spawning_soon"
    assert obj_map["dragon"].seconds_remaining is not None
    assert obj_map["dragon"].seconds_remaining <= 60
    assert obj_map["grubs"].status == "countdown"
    assert obj_map["plates"].status == "countdown"


def test_detect_dragon_prep_and_cooldown():
    sim = MatchSimulator(start_game_time=250.0, speed=1.0)
    engine = MacroEngine()

    raw = sim.get_payload()
    snap = engine.parse_snapshot(raw, source="simulator")
    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=100.0)
    assert len(triggers) == 1
    assert triggers[0].event_key.startswith("dragon_")

    # Immediately checking again within cooldown should suppress non-urgent callouts
    triggers_again = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=105.0)
    assert triggers_again == []


def test_detect_enemy_jungler_down_urgent_trigger():
    sim = MatchSimulator(start_game_time=340.0, speed=1.0)
    engine = MacroEngine()

    raw = sim.get_payload()
    snap = engine.parse_snapshot(raw, source="simulator")
    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=20, now_wall=200.0)
    assert len(triggers) == 1
    assert triggers[0].urgent is True
    assert triggers[0].event_key.startswith("enemy_jg_down")


def test_detect_first_tower_swap_and_plates_falling():
    sim = MatchSimulator(start_game_time=740.0, speed=1.0)
    engine = MacroEngine()

    raw = sim.get_payload()
    snap = engine.parse_snapshot(raw, source="simulator")
    triggers = engine.detect_triggers(snap, raw, cooldown_seconds=5, now_wall=100.0)
    assert len(triggers) == 1
    assert triggers[0].event_key == "first_tower_swap"

    # Jump right before plates fall (13:20 -> 40s left)
    sim.jump_to(800.0)
    raw2 = sim.get_payload()
    snap2 = engine.parse_snapshot(raw2, source="simulator")
    triggers2 = engine.detect_triggers(snap2, raw2, cooldown_seconds=5, now_wall=150.0)
    assert len(triggers2) == 1
    assert triggers2[0].event_key == "plates_falling_45"
