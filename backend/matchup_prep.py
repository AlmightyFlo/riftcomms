"""Matchup prep: lane plan, power spikes and enemy-jungler expectations.

Built in champ select (from the League client) and refined at game start once the
Live Client API reveals exact enemy positions. The offline version is rule-based;
with a Gemini key the AI writes the plan (this is judgment-heavy work where an LLM
actually adds value).
"""

from __future__ import annotations

from backend.champ_knowledge import (
    EARLY_GANKERS,
    FARMING_JUNGLERS,
    LEVEL6_ALLIN,
    SCALING,
    STRONG_EARLY_LANERS,
    jungler_profile,
    laner_spikes,
)
from backend.models import GameStateSnapshot, MatchupPrep

ROLE_NAMES = {"TOP": "Top", "JUNGLE": "Jungle", "MIDDLE": "Mid", "BOTTOM": "ADC", "UTILITY": "Support"}
LCU_POS = {"TOP": "TOP", "JUNGLE": "JUNGLE", "MIDDLE": "MIDDLE", "BOTTOM": "BOTTOM", "UTILITY": "UTILITY", "MID": "MIDDLE", "ADC": "BOTTOM", "SUPPORT": "UTILITY"}


def guess_enemy_jungler(enemies: list[str]) -> str:
    return next((e for e in enemies if e in EARLY_GANKERS or e in FARMING_JUNGLERS), "")


def offline_prep(
    phase: str,
    my_champion: str,
    my_role: str,
    allies: list[str],
    enemies: list[str],
    lane_opponent: str = "",
    enemy_jungler: str = "",
) -> MatchupPrep:
    enemy_jungler = enemy_jungler or guess_enemy_jungler(enemies)
    role = LCU_POS.get(my_role.upper(), my_role.upper())
    lane_plan: list[str] = []
    spikes: list[str] = []

    if lane_opponent:
        spikes.extend(laner_spikes(lane_opponent))
    if my_champion in LEVEL6_ALLIN:
        spikes.append(f"Your {my_champion} spikes hard at 6: all-in when you hit it before them.")
    elif my_champion in STRONG_EARLY_LANERS:
        spikes.append(f"Your {my_champion} is strong at levels 1-3: trade aggressively early.")
    elif my_champion in SCALING:
        spikes.append(f"Your {my_champion} scales: farm safely and skip bad early fights.")

    if role == "JUNGLE":
        lane_plan.append("Start on the side opposite their jungler's likely start, or where your lanes have priority.")
        lane_plan.append("Plan a level 3 gank on the lane with the most CC and the enemy who will be pushed.")
        lane_plan.append("Track their first clear and be at the opposite scuttle or invade when he shows.")
    elif role == "UTILITY":
        lane_plan.append("Ward your river at 2:30 for the level 3 gank and again before Dragon.")
        lane_plan.append("Win level 2 with your ADC, then play around your jungler's side.")
    else:
        lane_plan.append("Win the level 2 race: push the first wave and trade when you hit 2 first.")
        if lane_opponent:
            lane_plan.append(f"Trade when {lane_opponent} uses their main spell on the wave.")
        lane_plan.append("Ward river before 2:45 and play safe until their jungler shows.")

    jungle_threat = jungler_profile(enemy_jungler) if enemy_jungler else ["Enemy jungler unknown yet."]
    headline = (
        f"{my_champion or 'You'} vs {lane_opponent}" if lane_opponent else f"{my_champion or 'You'} ({ROLE_NAMES.get(role, role)})"
    )
    if enemy_jungler:
        headline += f", watch {enemy_jungler}"
    return MatchupPrep(
        phase=phase,  # type: ignore[arg-type]
        my_champion=my_champion,
        my_role=role,
        allies=allies,
        enemies=enemies,
        lane_opponent=lane_opponent,
        enemy_jungler=enemy_jungler,
        headline=headline,
        lane_plan=lane_plan[:3],
        power_spikes=spikes[:3],
        jungle_threat=jungle_threat[:3],
        win_condition="",
        source="offline",
    )


def prep_from_snapshot(snapshot: GameStateSnapshot) -> MatchupPrep:
    allies = [p for p in snapshot.players if p.team == snapshot.active_team]
    enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
    role = snapshot.active_position.upper()
    opp = next((e.champion for e in enemies if role and e.position.upper() == role), "")
    jg = next((e.champion for e in enemies if e.position.upper() == "JUNGLE"), "") or next(
        (e.champion for e in enemies if any("smite" in s.lower() for s in e.summoner_spells)), ""
    )
    return offline_prep(
        "in_game",
        snapshot.active_champion,
        role,
        [a.champion for a in allies if a.champion != snapshot.active_champion],
        [e.champion for e in enemies],
        lane_opponent=opp,
        enemy_jungler=jg,
    )
