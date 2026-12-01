from __future__ import annotations

from typing import Any

from backend.models import LaneMatchup, LaneStructureState, PlayerSnapshot, WaveClockState

# Champion macro archetypes for role-accurate rotation calls
SPLITPUSHERS = {
    "Camille", "Fiora", "Jax", "Tryndamere", "Yorick", "Trundle", "Nasus",
    "Gwen", "Irelia", "Shen", "Sion", "Garen", "Illaoi", "Kled", "Riven",
    "Darius", "Aatrox", "Sett", "Mordekaiser", "Urgot", "Kayle", "Yone",
    "Yasuo", "Akali", "Sylas", "Twisted Fate", "Ryze", "Kassadin",
}
ASSASSINS_ROAMERS = {
    "Ahri", "Talon", "Zed", "Katarina", "Qiyana", "Fizz", "LeBlanc", "Ekko",
    "Akali", "Pyke", "Bard", "Twisted Fate", "Taliyah", "Galio", "Pantheon",
    "Aurelion Sol", "Vex", "Naafiri", "Aurora",
}
CONTROL_MAGES = {
    "Orianna", "Syndra", "Viktor", "Azir", "Hwei", "Lux", "Xerath", "Vel'Koz",
    "Anivia", "Cassiopeia", "Veigar", "Malzahar", "Lissandra", "Mel", "Seraphine",
}
ENGAGE_SUPPORTS = {
    "Nautilus", "Thresh", "Leona", "Rell", "Alistar", "Blitzcrank", "Rakan",
    "Maokai", "Amumu", "Braum", "Pyke", "Poppy", "Tahm Kench",
}
ENCHANTERS = {
    "Lulu", "Janna", "Nami", "Soraka", "Milio", "Sona", "Karma", "Yuumi",
    "Renata Glasc", "Seraphine", "Taric", "Zilean",
}


def classify_archetype(champion: str, position: str) -> str:
    pos = position.upper()
    if pos == "TOP":
        return "Splitpush / Side-lane Duelist" if champion in SPLITPUSHERS else "Frontline / Teamfight Top"
    if pos == "JUNGLE":
        return "Jungle Macro / Objective Tempo"
    if pos == "MIDDLE":
        if champion in ASSASSINS_ROAMERS:
            return "Roaming / Pick Mid"
        if champion in SPLITPUSHERS:
            return "Side-lane Skirmisher Mid"
        if champion in CONTROL_MAGES:
            return "Control / Priority Mage"
        return "Mid Priority & Rotation"
    if pos == "BOTTOM":
        return "Bot Carry (ADC)"
    if pos == "UTILITY":
        if champion in ENGAGE_SUPPORTS:
            return "Engage / Vision Support"
        if champion in ENCHANTERS:
            return "Peel / Enchanter Support"
        return "Vision & Tempo Support"
    return "Flex Macro"


def get_role_macro_rules(position: str, archetype: str, has_tp: bool) -> str:
    pos = position.upper()
    if pos == "TOP":
        if has_tp:
            return (
                "ROLE=TOP (HAS TELEPORT): Mid/late game, push the lane OPPOSITE the next major objective "
                "(Top when Dragon spawns, Bot when Baron spawns) to draw 2 enemies or take 700g T2; TP only if numbers/flank win the fight."
            )
        return (
            "ROLE=TOP (NO TELEPORT): Rotate to the objective side 35-45s early after crashing a side wave, "
            "or explicitly trade for enemy T2 tower if your team cannot contest."
        )
    if pos == "JUNGLE":
        return (
            "ROLE=JUNGLE: Path toward your STRONG SIDE, never start objectives without lane priority or enemy jungler info, "
            "and instantly punish enemy jungler deaths or opposite-side ganks with cross-map objectives or camp invades."
        )
    if pos == "MIDDLE":
        if has_tp:
            return (
                "ROLE=MID (HAS TELEPORT): Before outer towers fall, crash mid wave before roaming or moving to river. "
                "Once Bot T1 falls, swap to side lane (usually Bot) so ADC farms safe mid, and push side waves opposite objectives with TP."
            )
        return (
            "ROLE=MID (NO TELEPORT): Prioritize mid wave push before every river rotation. "
            "Once Bot T1 falls, catch side wave safely and shadow the objective side early."
        )
    if pos == "BOTTOM":
        return (
            "ROLE=ADC: Never facecheck fog or walk alone into unwarded river. "
            "The moment either Bot outer tower falls, swap MID immediately so you control both rivers and farm safely. "
            "Prioritize clean recalls at 1,300g+ item spikes 45-60s before Dragon/Baron."
        )
    if pos == "UTILITY":
        return (
            "ROLE=SUPPORT: Recall 60-70s before major objectives to refill wards and buy a Control Ward, "
            "then move with your Jungler at T-45s to light up river entrances and deny enemy vision. "
            "Never leave your ADC in a diveable wave without a crash or recall."
        )
    return f"ROLE={pos or 'FLEX'} ({archetype}): Prioritize wave push before rotating, spend gold 45-60s before objectives, and trade cross-map when outnumbered."


def compute_wave_clock(game_time: float) -> WaveClockState:
    phase = "early_laning" if game_time < 840 else ("mid_game" if game_time < 1320 else "late_game")
    if game_time < 65.0:
        return WaveClockState(
            next_wave_in_sec=max(0, int(65 - game_time)),
            is_next_wave_cannon=False,
            wave_number=1,
            phase=phase,
        )

    elapsed = game_time - 65.0
    wave_idx = int(elapsed // 30) + 1  # Wave 1 spawns at 1:05
    next_wave_num = wave_idx + 1
    next_spawn_time = 65.0 + wave_idx * 30.0
    sec_until_next = max(0, int(round(next_spawn_time - game_time)))

    # Cannon wave rules: every 3rd wave < 15:00, every 2nd wave 15:00-25:00, every wave >= 25:00
    if next_spawn_time >= 1500:
        is_cannon = True
    elif next_spawn_time >= 900:
        is_cannon = (next_wave_num % 2) == 0
    else:
        is_cannon = (next_wave_num % 3) == 0

    return WaveClockState(
        next_wave_in_sec=sec_until_next,
        is_next_wave_cannon=is_cannon,
        wave_number=wave_idx,
        phase=phase,
    )


def parse_turret_structures(events: list[dict[str, Any]], active_team: str) -> dict[str, LaneStructureState]:
    """Parses exact Riot TurretKilled event identifiers into per-lane map state.

    Riot naming pattern:
      Turret_T1_L_03_A -> T1=ORDER (Blue), T2=CHAOS (Red)
      L=TOP, C=MID, R=BOT
      03=Outer (T1), 02=Inner (T2), 01=Inhibitor Turret (T3)
    """
    lanes: dict[str, LaneStructureState] = {
        "TOP": LaneStructureState(),
        "MID": LaneStructureState(),
        "BOT": LaneStructureState(),
    }
    lane_code_map = {"L": "TOP", "C": "MID", "R": "BOT"}

    for ev in events:
        if ev.get("EventName") != "TurretKilled":
            continue
        raw_name = str(ev.get("TurretKilled") or "")
        parts = raw_name.split("_")
        # Example: ['Turret', 'T2', 'R', '03', 'A']
        if len(parts) < 4:
            continue
        team_tag = parts[1]  # T1 (ORDER) or T2 (CHAOS)
        lane_tag = parts[2]  # L, C, R
        tier_tag = parts[3]  # 03, 02, 01

        lane_key = lane_code_map.get(lane_tag)
        if not lane_key:
            continue

        turret_owner = "ORDER" if team_tag == "T1" else ("CHAOS" if team_tag == "T2" else "")
        if not turret_owner:
            continue

        is_ally_turret = turret_owner == active_team
        st = lanes[lane_key]
        if tier_tag == "03":
            if is_ally_turret:
                st.ally_outer_alive = False
            else:
                st.enemy_outer_alive = False
        elif tier_tag == "02":
            if is_ally_turret:
                st.ally_inner_alive = False
            else:
                st.enemy_inner_alive = False
        elif tier_tag == "01":
            if is_ally_turret:
                st.ally_inhib_turret_alive = False
            else:
                st.enemy_inhib_turret_alive = False

    return lanes


def compute_lane_matchups(
    players: list[PlayerSnapshot],
    active_team: str,
) -> tuple[list[LaneMatchup], str, str]:
    """Computes role-by-role gold/level/CS diffs and identifies Strong Side vs Weak Side."""
    order = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]
    allies_by_pos = {p.position.upper(): p for p in players if p.team == active_team and p.position}
    enemies_by_pos = {p.position.upper(): p for p in players if p.team != active_team and p.position}

    matchups: list[LaneMatchup] = []
    for pos in order:
        a = allies_by_pos.get(pos)
        e = enemies_by_pos.get(pos)
        if not a and not e:
            continue
        a_gold = (a.item_gold_value if a else 0) + (a.kills * 180 + a.assists * 60 if a else 0)
        e_gold = (e.item_gold_value if e else 0) + (e.kills * 180 + e.assists * 60 if e else 0)
        diff = a_gold - e_gold
        lvl_diff = (a.level if a else 0) - (e.level if e else 0)
        cs_diff = (a.cs if a else 0) - (e.cs if e else 0)
        adv = "ally" if diff >= 650 else ("enemy" if diff <= -650 else "even")
        matchups.append(
            LaneMatchup(
                position=pos,
                ally_champion=a.champion if a else "",
                enemy_champion=e.champion if e else "",
                ally_gold_value=a.item_gold_value if a else 0,
                enemy_gold_value=e.item_gold_value if e else 0,
                gold_diff=diff,
                level_diff=lvl_diff,
                cs_diff=cs_diff,
                advantage=adv,
            )
        )

    # Strong side vs Weak side: compare Top-side (TOP) vs Bot-side (BOTTOM + UTILITY)
    top_diff = next((m.gold_diff for m in matchups if m.position == "TOP"), 0)
    bot_diff = sum(m.gold_diff for m in matchups if m.position in ("BOTTOM", "UTILITY"))
    mid_diff = next((m.gold_diff for m in matchups if m.position == "MIDDLE"), 0)

    sides = [("TOP", top_diff), ("MID", mid_diff), ("BOT", bot_diff)]
    best_side, best_val = max(sides, key=lambda x: x[1])
    worst_side, worst_val = min(sides, key=lambda x: x[1])

    strong_side = f"{best_side} (+{best_val}g)" if best_val >= 600 else "EVEN"
    weak_side = f"{worst_side} ({worst_val}g)" if worst_val <= -600 else "EVEN"
    return matchups, strong_side, weak_side


def summarize_recent_events(
    events: list[dict[str, Any]],
    game_time: float,
    player_info: dict[str, tuple[str, str]],
    active_team: str,
    window_sec: float = 90.0,
) -> list[str]:
    """Produces concise human-readable summaries of recent match momentum (last 90s)."""
    interesting = {"ChampionKill", "DragonKill", "HeraldKill", "HordeKill", "BaronKill", "TurretKilled", "InhibKilled", "Ace"}
    lines: list[str] = []

    for ev in events:
        name = str(ev.get("EventName") or "")
        if name not in interesting:
            continue
        ev_time = float(ev.get("EventTime") or 0.0)
        age = game_time - ev_time
        if age < 0 or age > window_sec:
            continue

        mm = int(ev_time // 60)
        ss = int(ev_time % 60)
        ts = f"{mm:02d}:{ss:02d}"

        killer = str(ev.get("KillerName") or "")
        k_champ, k_team = player_info.get(killer) or player_info.get(killer.split("#")[0]) or (killer, "")
        side = "ALLY" if k_team == active_team else ("ENEMY" if k_team else "")

        if name == "ChampionKill":
            victim = str(ev.get("VictimName") or "")
            v_champ, _ = player_info.get(victim) or player_info.get(victim.split("#")[0]) or (victim, "")
            lines.append(f"{ts} {side} {k_champ} killed {v_champ}")
        elif name == "DragonKill":
            dtype = str(ev.get("DragonType") or "")
            lines.append(f"{ts} {side} took {dtype} Dragon")
        elif name == "HordeKill":
            lines.append(f"{ts} {side} took Voidgrub")
        elif name == "HeraldKill":
            lines.append(f"{ts} {side} took Rift Herald")
        elif name == "BaronKill":
            lines.append(f"{ts} {side} took BARON")
        elif name == "TurretKilled":
            tname = str(ev.get("TurretKilled") or "")
            lines.append(f"{ts} Turret destroyed ({tname})")
        elif name == "InhibKilled":
            lines.append(f"{ts} Inhibitor destroyed")
        elif name == "Ace":
            lines.append(f"{ts} ACE!")

    return lines[-8:]
