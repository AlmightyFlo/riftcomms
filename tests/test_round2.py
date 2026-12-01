from __future__ import annotations

from fastapi.testclient import TestClient

from backend.ai_shotcaller import offline_game_plan
from backend.ddragon import DataDragon
from backend.item_planner import plan_next_item
from backend.jungle_coach import coach_jungle
from backend.jungle_tracker import JunglerTracker
from backend.lcu_client import parse_session
from backend.macro_engine import MacroEngine
from backend.matchup_prep import offline_prep, prep_from_snapshot
from backend.proactive import ProactiveCoach
from backend.simulator import MatchSimulator
from backend.spell_tracker import SpellTracker

ITEMS = {
    "data": {
        "1052": {"name": "Amplifying Tome", "gold": {"total": 400, "purchasable": True}, "into": ["3802", "1026"], "maps": {"11": True}},
        "1026": {"name": "Blasting Wand", "gold": {"total": 850, "purchasable": True}, "into": ["6655"], "maps": {"11": True}},
        "1027": {"name": "Sapphire Crystal", "gold": {"total": 300, "purchasable": True}, "into": ["3802"], "maps": {"11": True}},
        "3802": {"name": "Lost Chapter", "gold": {"total": 1200, "purchasable": True}, "from": ["1052", "1027"], "into": ["6655"], "depth": 2, "maps": {"11": True}},
        "6655": {"name": "Luden's Companion", "gold": {"total": 2750, "purchasable": True}, "from": ["3802", "1026"], "depth": 3, "maps": {"11": True}},
    }
}


def _dd() -> DataDragon:
    dd = DataDragon()
    dd.load_from_json(None, ITEMS)
    return dd


def _snap(t: float, mutate=None):
    sim = MatchSimulator(start_game_time=t, speed=1.0)
    raw = sim.get_payload()
    if mutate:
        mutate(raw)
    return MacroEngine().parse_snapshot(raw, source="simulator"), raw


def test_item_planner_finds_completion_and_components():
    dd = _dd()
    target, remaining, buy, cost, done = plan_next_item(dd, [3802], 900)
    assert target == "Luden's Companion" and remaining == 1550
    assert buy == "Blasting Wand" and cost == 850 and not done
    target, remaining, buy, cost, done = plan_next_item(dd, [3802], 1600)
    assert done and buy == "Luden's Companion"


def test_recall_advice_overstaying_and_objective_block():
    dd = _dd()
    coach = ProactiveCoach(dd=dd)

    def give_lost_chapter(raw):
        for p in raw["allPlayers"]:
            if p["championName"] == "Ahri":
                p["items"] = [{"itemID": 3802, "displayName": "Lost Chapter", "price": 1200, "count": 1}]
        raw["activePlayer"]["currentGold"] = 1700.0

    snap, raw = _snap(560, give_lost_chapter)
    state, _ = coach.update(snap, raw)
    assert state.recall.target_item == "Luden's Companion"
    assert state.recall.verdict in ("RECALL_AFTER_WAVE", "OVERSTAYING")
    snap2, raw2 = _snap(605, give_lost_chapter)
    state2, _ = coach.update(snap2, raw2)
    assert state2.recall.verdict == "OVERSTAYING"

    snap3, raw3 = _snap(1040, give_lost_chapter)  # Dragon at 1060
    state3, _ = ProactiveCoach(dd=dd).update(snap3, raw3)
    assert state3.recall.verdict == "STAY"


def test_spell_tracker_parse_mark_and_return():
    snap, _ = _snap(400)
    tr = SpellTracker()
    parsed = tr.parse_command("mid flash", snap)
    assert parsed and parsed[0].champion == "Syndra" and parsed[1] == "Flash"
    assert tr.parse_command("kaisa flash", snap)[0].champion == "Kai'Sa"
    assert tr.parse_command("should I recall", snap) is None
    st = tr.mark(snap, "Syndra", "Flash")
    assert not st.up and st.seconds_left == 300
    assert tr.is_down("Syndra", "Flash", 500)
    assert tr.newly_up(701) == [("Syndra", "Flash")]
    assert not tr.is_down("Syndra", "Flash", 702)


def test_no_flash_turns_into_allin_call_for_laner():
    snap, raw = _snap(400)
    coach = ProactiveCoach()
    coach.spells.mark(snap, "Syndra", "Flash")
    state, _ = coach.update(snap, raw)
    assert "no Flash" in state.wave.headline


def test_jungle_coach_prefers_lane_without_flash_and_away_from_enemy_jungler():
    snap, raw = _snap(400)
    tracker = JunglerTracker()
    tracker.update(snap, raw, None, simulated_sighting=("top_river", 0.95))
    spells = SpellTracker()
    spells.mark(snap, "Kai'Sa", "Flash")
    jc = coach_jungle(snap, tracker, spells, {})
    best = jc.gank_targets[0]
    assert best.lane == "BOT"
    top = next(g for g in jc.gank_targets if g.lane == "TOP")
    assert any("counter-gank" in r for r in top.reasons)
    assert "top side" in jc.counter_jungle


def test_jungler_role_gets_gank_call():
    snap, raw = _snap(400)
    coach = ProactiveCoach()
    coach.spells.mark(snap, "Kai'Sa", "Flash")
    state, triggers = coach.update(snap, raw, role_override="JUNGLE", simulated_sighting=("top_river", 0.95))
    assert state.jungle is not None
    assert state.wave.headline.startswith("Gank bot")
    assert any(t.event_key.startswith("gank_call_BOT") for t in triggers)


def test_vision_tips_ward_before_gank_and_trinket_for_support():
    snap, raw = _snap(130)
    state, _ = ProactiveCoach().update(snap, raw)
    assert any(v.key.startswith("ward_gank") for v in state.vision)

    def support_done(raw):
        for p in raw["allPlayers"]:
            if p["championName"] == "Ahri":
                p["items"] = [
                    {"itemID": 3867, "displayName": "Bounty of Worlds", "price": 400, "count": 1},
                    {"itemID": 3340, "displayName": "Stealth Ward", "price": 0, "count": 1},
                ]

    snap2, raw2 = _snap(700, support_done)
    state2, _ = ProactiveCoach().update(snap2, raw2, role_override="UTILITY")
    assert any(v.key == "trinket_oracle_sup" for v in state2.vision)
    assert any(v.key == "control_ward" for v in state2.vision)


def test_dead_player_gets_shopping_reminder_once():
    def dead(raw):
        for p in raw["allPlayers"]:
            if p["championName"] == "Ahri":
                p["isDead"] = True
                p["respawnTimer"] = 20.0

    coach = ProactiveCoach()
    snap, raw = _snap(700, dead)
    _, trig = coach.update(snap, raw)
    assert any("Control Ward" in (t.spoken or "") for t in trig)
    _, trig2 = coach.update(snap, raw)
    assert trig2 == []


def test_lcu_session_parse_and_offline_prep():
    session = {
        "localPlayerCellId": 2,
        "myTeam": [
            {"cellId": 2, "championId": 103, "assignedPosition": "middle", "spell1Id": 4, "spell2Id": 12},
            {"cellId": 1, "championId": 64, "assignedPosition": "jungle"},
        ],
        "theirTeam": [{"championId": 134}, {"championId": 234}],
    }
    info = parse_session(session)
    assert info.my_champion_id == 103 and info.my_position == "MIDDLE"
    assert info.my_spells == ["Flash", "Teleport"]
    assert info.enemy_champion_ids == [134, 234]

    prep = offline_prep("champ_select", "Ahri", "MIDDLE", ["Lee Sin"], ["Syndra", "Viego"])
    assert prep.enemy_jungler == "Viego"
    assert prep.jungle_threat and prep.lane_plan


def test_ingame_prep_and_offline_game_plan():
    snap, _ = _snap(400)
    prep = prep_from_snapshot(snap)
    assert prep.lane_opponent == "Syndra" and prep.enemy_jungler == "Viego"
    plan = offline_game_plan(snap, "test")
    assert plan.win_condition and plan.next_90s


def test_api_mark_spell_and_voice_command():
    from backend.main import app

    with TestClient(app) as client:
        client.patch("/api/config", json={"data_source": "simulator", "voice_enabled": False})
        client.post("/api/simulator/reset?start_time=400")
        import time

        time.sleep(1.8)
        r = client.post("/api/spells/mark", json={"champion": "Syndra", "spell": "Flash"})
        assert r.status_code == 200
        assert "Flash down" in r.json()["text"]
        r2 = client.post("/api/ask", json={"question": "adc flash"})
        assert "Kai'Sa Flash down" in r2.json()["text"]
