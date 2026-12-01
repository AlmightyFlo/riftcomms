from __future__ import annotations

from PIL import Image, ImageDraw

from backend.macro_engine import MacroEngine
from backend.minimap_tracker import detect_enemy_icons
from backend.proactive import ProactiveCoach
from backend.rift_geometry import classify_region, eta_to_lane
from backend.simulator import MatchSimulator


def _snap(t: float, mutate=None):
    sim = MatchSimulator(start_game_time=t, speed=1.0)
    raw = sim.get_payload()
    if mutate:
        mutate(raw)
    engine = MacroEngine()
    return engine.parse_snapshot(raw, source="simulator"), raw, sim


def _set(raw, champ, **fields):
    for p in raw["allPlayers"]:
        if p["championName"] == champ:
            p.update(fields)


def test_region_classification_and_travel():
    assert classify_region(0.05, 0.95) == "blue_base"
    assert classify_region(0.95, 0.05) == "red_base"
    assert classify_region(0.5, 0.5) == "mid_lane"
    assert classify_region(0.3, 0.3) == "top_river"
    assert classify_region(0.7, 0.7) == "bot_river"
    assert classify_region(0.76, 0.48) == "red_bot_jungle"
    assert classify_region(0.24, 0.52) == "blue_top_jungle"
    # Bot river is much closer to bot lane than top lane
    assert eta_to_lane("bot_river", "BOT") < eta_to_lane("bot_river", "TOP")


def test_lane_opponent_dead_means_crash_wave():
    snap, raw, _ = _snap(400, lambda r: _set(r, "Syndra", isDead=True, respawnTimer=20.0))
    coach = ProactiveCoach()
    state, _ = coach.update(snap, raw)
    assert state.my_lane == "MID"
    assert state.wave.action in ("PUSH", "CRASH_RECALL")
    assert any("Syndra" in r for r in state.wave.reasons)


def test_enemy_jungler_dead_is_zero_threat():
    snap, raw, _ = _snap(340)  # Viego is dead in the simulator here
    coach = ProactiveCoach()
    state, _ = coach.update(snap, raw)
    assert state.jungler.status == "dead"
    assert state.jungler.lane_threat["MID"] == 0
    assert state.danger_level == "low"


def test_visible_jungler_next_to_lane_triggers_urgent_call_and_freeze():
    snap, raw, _ = _snap(400)
    coach = ProactiveCoach()
    state, triggers = coach.update(snap, raw, simulated_sighting=("mid_lane", 0.95))
    assert state.jungler.status == "visible"
    assert state.danger_level == "high"
    assert state.wave.action == "FREEZE"
    assert any(t.urgent and t.skip_ai and "Viego" in (t.spoken or "") for t in triggers)


def test_far_sighting_opens_push_window():
    snap, raw, _ = _snap(400)
    snap.current_hp_pct = 90
    coach = ProactiveCoach()
    state, triggers = coach.update(snap, raw, simulated_sighting=("red_top_jungle", 0.95), role_override="BOTTOM")
    assert state.my_lane == "BOT"
    assert state.jungler.lane_threat["BOT"] < 30
    assert any(t.event_key.startswith("spot_far") for t in triggers)


def test_cs_stall_marks_jungler_missing():
    coach = ProactiveCoach()
    engine = MacroEngine()
    sim = MatchSimulator(start_game_time=250, speed=1.0)
    statuses = []
    t = 250.0
    while t <= 330:
        sim.jump_to(t)
        raw = sim.get_payload()
        snap = engine.parse_snapshot(raw, source="simulator")
        state, triggers = coach.update(snap, raw)
        coach.confirm(triggers)
        statuses.append(state.jungler.status)
        t += 1.5
    assert "farming" in statuses
    assert statuses[-1] == "missing"  # simulator freezes Viego's CS from 300s while he walks to gank


def test_kill_event_reveals_jungler_location():
    snap, raw, _ = _snap(605)
    coach = ProactiveCoach()
    state, _ = coach.update(snap, raw)
    # Viego killed Camille top at 600s
    assert state.jungler.last_seen_region == "top_lane"
    assert state.jungler.lane_threat["TOP"] >= state.jungler.lane_threat["BOT"]


def test_ranked_safe_mutes_directives():
    snap, raw, _ = _snap(400)
    coach = ProactiveCoach()
    state, triggers = coach.update(snap, raw, simulated_sighting=("mid_lane", 0.95), ranked_safe=True)
    assert triggers == []
    assert state.wave.action == "NONE"
    assert state.jungler.status == "visible"  # passive tracking still shown


def test_early_game_danger_windows():
    snap, raw, _ = _snap(100)
    coach = ProactiveCoach()
    state, _ = coach.update(snap, raw, simulated_sighting=("red_bot_jungle", 0.95))
    labels = [w.label for w in state.danger_windows]
    assert any(label.startswith("Level 3") for label in labels)
    # Started botside -> full clear should end topside
    assert any("likely top side" in label for label in labels)


def test_minimap_detects_red_ring_icons_only():
    img = Image.new("RGB", (320, 320), (40, 70, 45))
    d = ImageDraw.Draw(img)
    # Enemy champion: red ring with a portrait inside, in bot river
    d.ellipse((214, 214, 238, 238), fill=(150, 120, 90), outline=(225, 30, 30), width=3)
    # Ally champion: blue ring (must be ignored)
    d.ellipse((60, 200, 84, 224), fill=(150, 120, 90), outline=(40, 90, 230), width=3)
    # Enemy turret: small solid red square (must be ignored)
    d.rectangle((280, 30, 287, 37), fill=(230, 30, 30))
    icons = detect_enemy_icons(img)
    assert len(icons) == 1
    assert icons[0].region == "bot_river"


def test_proactive_calls_feed_macro_engine_selection():
    snap, raw, _ = _snap(400)
    coach = ProactiveCoach()
    state, extras = coach.update(snap, raw, simulated_sighting=("mid_lane", 0.95))
    snap.coach = state
    engine = MacroEngine()
    engine.parse_snapshot(raw, source="simulator")
    chosen = engine.detect_triggers(snap, raw, cooldown_seconds=18, now_wall=500.0, extra_candidates=extras)
    assert len(chosen) == 1
    coach.confirm(chosen)
