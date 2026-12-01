"""Wave management advisor: tells you to PUSH, SLOW PUSH, FREEZE, CRASH & RECALL, etc.

The Live Client Data API does not expose minion positions, so the advice is built
from what decides wave management in practice: whether your lane opponent is on
the map, where the enemy jungler can be, your HP/gold, matchup leads, the wave
clock (cannon waves), plates and upcoming objectives.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from backend.models import GameStateSnapshot, JungleCoach, PlayerSnapshot, RecallAdvice, WaveAdvice

PLATES_END = 840
LANE_OBJECTIVES = {"TOP": ("grubs", "herald", "baron"), "MID": ("dragon", "grubs", "herald", "baron"), "BOT": ("dragon",)}


@dataclass
class LaneContext:
    my_lane: str
    role: str
    opponents: list[PlayerSnapshot] = field(default_factory=list)
    opponents_dead: list[PlayerSnapshot] = field(default_factory=list)
    opponents_in_base: list[PlayerSnapshot] = field(default_factory=list)
    gold_diff: int = 0
    level_diff: int = 0
    threat: int = 40
    safe_for: float = 0.0
    jungler_name: str = "their jungler"
    jungler_dead: bool = False
    jungler_visible_far: bool = False
    recall: RecallAdvice | None = None
    opponents_no_flash: list[str] = field(default_factory=list)
    jungle: JungleCoach | None = None


def _fmt_secs(s: float) -> str:
    return f"{int(max(0, s))}s"


def advise(snapshot: GameStateSnapshot, ctx: LaneContext) -> WaveAdvice:
    t = snapshot.game_time
    lane = ctx.my_lane
    if not lane or snapshot.active_is_dead:
        return WaveAdvice(action="NONE", headline="", lane=lane)
    if ctx.role == "JUNGLE":
        return _jungle_advice(snapshot, ctx)
    if t < 62:
        return WaveAdvice(action="NONE", headline="", lane=lane)
    if t < 115 and ctx.threat < 65:
        return WaveAdvice(
            action="PUSH",
            headline="Win the level 2 race: hit the first wave hard",
            reasons=["Level 2 comes after the first wave plus 3 melee minions of wave 2. Getting it first wins the trade."],
            lane=lane,
        )

    hp = snapshot.current_hp_pct
    gold = snapshot.current_gold
    wc = snapshot.wave_clock
    reasons: list[str] = []
    obj_map = {o.key: o for o in snapshot.objectives}
    my_objs = [
        obj_map[k]
        for k in LANE_OBJECTIVES.get(lane, ())
        if k in obj_map and obj_map[k].seconds_remaining is not None and obj_map[k].status != "expired"
    ]
    soon_obj = next((o for o in sorted(my_objs, key=lambda o: o.seconds_remaining or 0) if 0 < (o.seconds_remaining or 0) <= 100), None)
    laning = t < PLATES_END

    n_opp = max(1, len(ctx.opponents))
    opp_gone = len(ctx.opponents_dead) + len(ctx.opponents_in_base)
    lane_free = ctx.opponents and opp_gone >= n_opp
    if ctx.recall is not None:
        needs_reset = ctx.recall.verdict in ("RECALL_AFTER_WAVE", "RECALL_NOW", "OVERSTAYING")
    else:
        needs_reset = gold >= 1300 or hp < 35 or (gold >= 1000 and hp < 50)
    ward_note = (
        " Grab a Control Ward."
        if ctx.recall is not None and not ctx.recall.has_control_ward and gold >= 900
        else ""
    )

    # 1. Opponent dead or in base: free lane
    if lane_free:
        who = ", ".join(p.champion for p in ctx.opponents_dead + ctx.opponents_in_base)
        state = "dead" if ctx.opponents_dead else "in base"
        reasons.append(f"{who} {state}: nobody can contest the wave.")
        if needs_reset:
            reasons.append(f"You have {gold}g and {hp}% HP, so crash then recall and you lose nothing.{ward_note}")
            return WaveAdvice(action="CRASH_RECALL", headline="Crash the wave into their tower, then recall", reasons=reasons, lane=lane)
        if laning:
            reasons.append("Plates are still up until 14:00. Take one while the lane is empty.")
            return WaveAdvice(action="PUSH", headline="Shove the wave and hit their tower", reasons=reasons, lane=lane)
        return WaveAdvice(action="PUSH", headline="Shove the wave, then look for the next play", reasons=reasons, lane=lane)

    # 2. Gank danger high and we're not clearly winning the 2v2 / 1v1
    if ctx.threat >= 65 and not ctx.jungler_dead:
        reasons.append(f"{ctx.jungler_name} can reach your lane right now (threat {ctx.threat}%).")
        if ctx.gold_diff < 300:
            reasons.append("You are not far enough ahead to win a 2v1.")
        if hp < 60:
            reasons.append(f"You are at {hp}% HP.")
        return WaveAdvice(action="FREEZE", headline="Don't push. Let the wave come to you near your tower", reasons=reasons, lane=lane)

    # 2b. Lane opponent has no Flash (from your marks)
    if ctx.opponents_no_flash and ctx.gold_diff >= -300 and ctx.threat < 55 and hp >= 50:
        reasons.append(f"{', '.join(ctx.opponents_no_flash)} has no Flash, so they can't escape your engage.")
        return WaveAdvice(action="PUSH", headline=f"{ctx.opponents_no_flash[0]} no Flash: push and look for the all-in", reasons=reasons, lane=lane)

    # 3. Need to reset
    if needs_reset:
        if ctx.recall is not None and ctx.recall.reasons:
            reasons.extend(ctx.recall.reasons[:2])
        else:
            reasons.append(f"{gold}g unspent at {hp}% HP. Your items win the next fight, not the extra CS.")
        if ward_note:
            reasons.append(ward_note.strip())
        if soon_obj and (soon_obj.seconds_remaining or 0) < 38:
            reasons.append(f"{soon_obj.name} is in {soon_obj.seconds_remaining}s, which is too late to recall. Stay and help first.")
            return WaveAdvice(action="ROTATE", headline=f"Crash the wave and move to {soon_obj.name}", reasons=reasons, lane=lane)
        if wc.is_next_wave_cannon and wc.next_wave_in_sec > 8:
            reasons.append("The next wave has a cannon. Stack it so it crashes big, then recall.")
            return WaveAdvice(action="CRASH_RECALL", headline="Slow push into the cannon wave, crash it, recall", reasons=reasons, lane=lane)
        reasons.append("Crash it so the wave bounces back to you while you shop.")
        headline = ctx.recall.headline if ctx.recall is not None and ctx.recall.headline else "Crash this wave and recall"
        return WaveAdvice(action="CRASH_RECALL", headline=headline, reasons=reasons, lane=lane)

    # 4. Objective on your side soon: build push timing for priority
    if soon_obj:
        s = soon_obj.seconds_remaining or 0
        if s <= 45:
            reasons.append(f"{soon_obj.name} spawns in {s}s. The team that moves first with lane prio controls the river.")
            return WaveAdvice(action="ROTATE", headline=f"Crash now and walk to {soon_obj.name}", reasons=reasons, lane=lane)
        reasons.append(f"{soon_obj.name} in {s}s. Slow pushing now crashes the wave right before the fight.")
        return WaveAdvice(action="SLOW_PUSH", headline=f"Start a slow push for {soon_obj.name} priority", reasons=reasons, lane=lane)

    # 5. Jungler accounted for far away or dead: free pressure window
    if ctx.jungler_dead or (ctx.jungler_visible_far and ctx.safe_for >= 12):
        why = f"{ctx.jungler_name} is dead" if ctx.jungler_dead else f"{ctx.jungler_name} is far away"
        reasons.append(f"{why}: about {_fmt_secs(ctx.safe_for)} of safety.")
        if ctx.gold_diff >= -300:
            return WaveAdvice(action="PUSH", headline="Safe window. Push and trade aggressively", reasons=reasons, lane=lane)
        reasons.append("You are behind, so use the window to shove and get a safe back or plate.")
        return WaveAdvice(action="PUSH", headline="Safe window. Shove the wave now", reasons=reasons, lane=lane)

    # 6. Matchup-driven default
    if ctx.gold_diff <= -600 or ctx.level_diff <= -2:
        reasons.append(f"You are behind in lane ({ctx.gold_diff:+d}g, {ctx.level_diff:+d} levels). A frozen wave near your tower keeps you safe and denies them.")
        return WaveAdvice(action="FREEZE", headline="Freeze near your tower and farm safely", reasons=reasons, lane=lane)
    if (ctx.gold_diff >= 600 or ctx.level_diff >= 1) and ctx.threat < 45:
        reasons.append(f"You are ahead ({ctx.gold_diff:+d}g, {ctx.level_diff:+d} levels) and their jungler is not close.")
        if laning:
            reasons.append("Turn the lead into plates.")
            return WaveAdvice(action="PUSH", headline="Push your lead: shove, trade, take plates", reasons=reasons, lane=lane)
        return WaveAdvice(action="PUSH", headline="Push your lead and pressure the tower", reasons=reasons, lane=lane)
    if ctx.threat >= 45:
        reasons.append(f"{ctx.jungler_name} location is unknown (threat {ctx.threat}%). Don't overextend without vision.")
        return WaveAdvice(action="PLAY_SAFE", headline="Keep the wave on your side until the jungler shows", reasons=reasons, lane=lane)
    reasons.append("Even lane. Build a slow push so it crashes on the cannon, then ward or roam.")
    return WaveAdvice(action="SLOW_PUSH", headline="Slow push toward the cannon wave", reasons=reasons, lane=lane)


def _jungle_advice(snapshot: GameStateSnapshot, ctx: LaneContext) -> WaveAdvice:
    reasons: list[str] = []
    jc = ctx.jungle
    if jc is not None:
        best = jc.gank_targets[0] if jc.gank_targets else None
        if jc.objective_plan and any(
            o.seconds_remaining is not None and 0 < o.seconds_remaining <= 50 and o.key in ("dragon", "grubs", "herald", "baron")
            for o in snapshot.objectives
        ):
            return WaveAdvice(action="ROTATE", headline=jc.objective_plan.split(": ")[0] + ": set up now", reasons=[jc.objective_plan], lane="JUNGLE")
        if best and best.verdict == "GANK":
            return WaveAdvice(action="ROTATE", headline=f"Gank {best.lane.lower()} now", reasons=best.reasons, lane="JUNGLE")
        if jc.counter_jungle:
            return WaveAdvice(action="ROTATE", headline=jc.counter_jungle.split(": ")[-1].strip().capitalize(), reasons=[jc.counter_jungle], lane="JUNGLE")
        if jc.objective_plan:
            return WaveAdvice(action="HOLD", headline=jc.objective_plan.split(": ")[0], reasons=[jc.objective_plan], lane="JUNGLE")
    strong = snapshot.strong_side.split(" ")[0] if snapshot.strong_side != "EVEN" else ""
    if ctx.jungler_dead:
        reasons.append(f"{ctx.jungler_name} is dead, so no Smite to contest.")
        return WaveAdvice(action="ROTATE", headline="Invade or take an objective now", reasons=reasons, lane="JUNGLE")
    if ctx.jungler_visible_far:
        reasons.append(f"{ctx.jungler_name} is shown on the other side of the map.")
        return WaveAdvice(action="ROTATE", headline="Play the opposite side: gank or counter-invade", reasons=reasons, lane="JUNGLE")
    if strong:
        reasons.append(f"Your strong side is {strong}. Path there to snowball and cover your weak side with vision.")
        return WaveAdvice(action="ROTATE", headline=f"Path toward {strong.lower()} side", reasons=reasons, lane="JUNGLE")
    reasons.append("No clear strong side. Farm efficiently and track their jungler's start.")
    return WaveAdvice(action="HOLD", headline="Farm and look for the jungler's position", reasons=reasons, lane="JUNGLE")
