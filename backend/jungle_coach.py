"""Coaching for when YOU are the jungler: who to gank, counter-jungling, objective setup.

The Live Client Data API does not give enemy HP or minion positions, so gank
scores use what is actually known: level/gold leads per lane, enemy Flash (from
your marks), enemy laner dead/in base, the enemy jungler's position (counter-gank
risk), and upcoming objectives on that side.
"""

from __future__ import annotations

from backend.jungle_tracker import JunglerTracker, find_enemy_jungler
from backend.models import GameStateSnapshot, GankTarget, JungleCoach
from backend.rift_geometry import eta_to_lane, region_label, region_side
from backend.spell_tracker import SpellTracker

LANE_POSITIONS = {"TOP": ("TOP",), "MID": ("MIDDLE",), "BOT": ("BOTTOM", "UTILITY")}
SCUTTLE_SPAWN = 210  # 3:30


def coach_jungle(
    snapshot: GameStateSnapshot,
    tracker: JunglerTracker,
    spells: SpellTracker,
    enemy_base_times: dict[str, float],
) -> JungleCoach:
    t = snapshot.game_time
    allies = [p for p in snapshot.players if p.team == snapshot.active_team]
    enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
    ejg = find_enemy_jungler(snapshot)
    targets: list[GankTarget] = []

    for lane, positions in LANE_POSITIONS.items():
        score = 50
        reasons: list[str] = []
        lane_allies = [a for a in allies if a.position.upper() in positions]
        lane_enemies = [e for e in enemies if e.position.upper() in positions]
        if not lane_enemies:
            continue

        lvl = sum(a.level for a in lane_allies) - sum(e.level for e in lane_enemies)
        gold = sum(m.gold_diff for m in snapshot.matchups if m.position in positions)
        score += max(-20, min(20, lvl * 7 + gold // 150))
        if lvl >= 1:
            reasons.append(f"Your {lane.lower()} is {lvl} level{'s' if lvl > 1 else ''} up")
        elif lvl <= -1:
            reasons.append(f"Your {lane.lower()} is {abs(lvl)} level{'s' if lvl < -1 else ''} down")

        alive_enemies = [e for e in lane_enemies if not e.is_dead]
        if not alive_enemies:
            score = 0
            reasons.insert(0, "Enemy laner dead, nothing to gank")
        elif any(t - enemy_base_times.get(e.champion, -999) < 15 for e in alive_enemies):
            score -= 35
            reasons.append("Enemy laner just recalled")
        if any(a.is_dead for a in lane_allies):
            score -= 45
            reasons.append("Your laner is dead")

        no_flash = [e.champion for e in alive_enemies if spells.is_down(e.champion, "Flash", t)]
        if no_flash:
            score += 22
            reasons.insert(0, f"{', '.join(no_flash)} has no Flash")

        if ejg:
            if ejg.is_dead:
                score += 12
                reasons.append(f"{ejg.champion} is dead, no counter-gank")
            elif tracker.sighting and t - tracker.sighting.time < 25:
                eta = eta_to_lane(tracker.sighting.region, lane)
                if eta <= 14:
                    score -= 25
                    reasons.append(f"{ejg.champion} is close ({region_label(tracker.sighting.region, snapshot.active_team)}), counter-gank risk")
                elif eta >= 25:
                    score += 10
                    reasons.append(f"{ejg.champion} is on the other side")

        side_objs = ("dragon",) if lane == "BOT" else (("grubs", "herald", "baron") if lane == "TOP" else ())
        for o in snapshot.objectives:
            if o.key in side_objs and o.seconds_remaining is not None and 0 < o.seconds_remaining <= 90:
                score += 10
                reasons.append(f"Gank sets up {o.name} in {o.seconds_remaining}s")
                break

        score = max(0, min(100, score))
        verdict = "GANK" if score >= 65 else ("AVOID" if score < 40 else "MAYBE")
        targets.append(GankTarget(lane=lane, score=score, verdict=verdict, reasons=reasons[:3]))  # type: ignore[arg-type]

    targets.sort(key=lambda g: -g.score)

    # Counter-jungling
    counter = ""
    if ejg:
        if ejg.is_dead:
            counter = f"{ejg.champion} is dead for {int(ejg.respawn_timer)}s: take his camps or an objective."
        elif tracker.visible and tracker.sighting:
            side = region_side(tracker.sighting.region)
            opp = "bot" if side == "TOP" else ("top" if side == "BOT" else "")
            if opp:
                counter = f"{ejg.champion} is {side.lower()} side: invade his {opp}side camps or gank {opp} now."
        elif tracker.is_stalling(t):
            counter = f"{ejg.champion} stopped farming: he's ganking or invading. Cover the lane he's closest to."
        elif tracker.just_based:
            counter = f"{ejg.champion} just recalled: free window to invade for ~30s."

    # Objective setup
    plan = ""
    if SCUTTLE_SPAWN - 40 <= t < SCUTTLE_SPAWN + 15:
        best_side = max((g for g in targets if g.lane in ("TOP", "BOT")), key=lambda g: g.score, default=None)
        side_txt = f"{best_side.lane.lower()} side, where your lane is stronger" if best_side else "the side with lane priority"
        plan = f"Scuttle spawns at 3:30: be at {side_txt}."
    else:
        upcoming = sorted(
            (o for o in snapshot.objectives if o.key in ("dragon", "grubs", "herald", "baron") and o.seconds_remaining is not None and 0 < o.seconds_remaining <= 120),
            key=lambda o: o.seconds_remaining or 0,
        )
        if upcoming:
            o = upcoming[0]
            side = "bot" if o.key == "dragon" else "top"
            lanes = "bot and mid" if o.key == "dragon" else "top and mid"
            if (o.seconds_remaining or 0) > 50:
                plan = f"{o.name} in {o.seconds_remaining}s: end your clear {side} side, ask {lanes} for priority, recall now if you need items."
            else:
                plan = f"{o.name} in {o.seconds_remaining}s: ward the pit entrances and sweep before you start it."

    strong = snapshot.strong_side.split(" ")[0] if snapshot.strong_side != "EVEN" else ""
    path = f"Play around your strong side ({strong.lower()})." if strong else ""
    return JungleCoach(gank_targets=targets, counter_jungle=counter, objective_plan=plan, path_hint=path)
