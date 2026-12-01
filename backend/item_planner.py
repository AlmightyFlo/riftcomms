"""Recall timing coach: weighs your gold against your next real item spike.

Uses Data Dragon build paths when available ("you can finish Luden's now",
"Blasting Wand is affordable"), otherwise sensible gold thresholds.
"""

from __future__ import annotations

from backend.ddragon import DataDragon
from backend.models import GameStateSnapshot, RecallAdvice

TRINKETS = {3340, 3363, 3364}
CONTROL_WARD = 2055
NON_BUILD = TRINKETS | {CONTROL_WARD, 2003, 2031, 2033, 2138, 2139, 2140, 2010, 1001}
LEGENDARY_MIN_COST = 2200
RECALL_TRAVEL = 34  # recall channel + walk back to lane (seconds)


_COMP_CACHE: dict[tuple[str | None, int], list[int]] = {}


def _components(dd: DataDragon, item_id: int, depth: int = 0) -> list[int]:
    key = (dd.version, item_id)
    if key in _COMP_CACHE:
        return _COMP_CACHE[key]
    it = dd.items.get(item_id)
    if not it or depth > 4:
        return []
    out: list[int] = []
    for c in it["from"]:
        out.append(c)
        out.extend(_components(dd, c, depth + 1))
    _COMP_CACHE[key] = out
    return out


def plan_next_item(dd: DataDragon, owned_ids: list[int], gold: int) -> tuple[str, int, str, int, bool]:
    """Returns (target_name, remaining_cost, best_buy_name, best_buy_cost, can_complete)."""
    owned = [i for i in owned_ids if i not in NON_BUILD]
    if not dd.items or not owned:
        return "", 0, "", 0, False

    best: tuple[int, int, list[int]] | None = None  # (remaining, item_id, used components)
    owned_set = set(owned)
    for iid, it in dd.items.items():
        if iid in owned_set or not it["purchasable"] or it["total"] < LEGENDARY_MIN_COST or it["into"]:
            continue
        tree = _components(dd, iid)
        if not owned_set.intersection(tree):
            continue
        pool = list(owned)
        credit = 0
        used: list[int] = []
        # Credit the largest owned components first (each owned copy counts once)
        for comp in sorted(set(tree), key=lambda c: -dd.items.get(c, {"total": 0})["total"]):
            if comp in pool and not any(comp in _components(dd, u) for u in used):
                pool.remove(comp)
                used.append(comp)
                credit += dd.items[comp]["total"]
        remaining = max(0, it["total"] - credit)
        if best is None or remaining < best[0]:
            best = (remaining, iid, used)

    if best is None:
        return "", 0, "", 0, False
    remaining, target_id, used = best
    target = dd.items[target_id]
    if gold >= remaining:
        return target["name"], remaining, target["name"], remaining, True

    # Most expensive affordable missing component of the target
    used_trees = set(used)
    for u in used:
        used_trees.update(_components(dd, u))
    candidates = [
        c for c in set(_components(dd, target_id))
        if c not in used_trees and dd.items.get(c, {}).get("purchasable", False)
    ]
    affordable = sorted(
        (dd.items[c]["total"], dd.items[c]["name"]) for c in candidates if dd.items[c]["total"] <= gold
    )
    if affordable:
        cost, name = affordable[-1]
        return target["name"], remaining, name, cost, False
    return target["name"], remaining, "", 0, False


def advise_recall(
    snapshot: GameStateSnapshot,
    dd: DataDragon,
    owned_ids: list[int],
    holding_since: float | None,
) -> RecallAdvice:
    t = snapshot.game_time
    gold = snapshot.current_gold
    hp = snapshot.current_hp_pct
    target, remaining, buy, buy_cost, can_complete = plan_next_item(dd, owned_ids, gold)
    reasons: list[str] = []

    imminent = next(
        (
            o for o in snapshot.objectives
            if o.key in ("dragon", "baron", "herald", "grubs")
            and o.seconds_remaining is not None
            and 0 < o.seconds_remaining < RECALL_TRAVEL + 4
        ),
        None,
    )

    if can_complete:
        value = 100
        reasons.append(f"You can finish {target} ({remaining}g).")
    elif buy_cost >= 1000:
        value = 75
        reasons.append(f"{buy} ({buy_cost}g) is a real power jump toward {target}.")
    elif buy_cost >= 700:
        value = 55
        reasons.append(f"{buy} ({buy_cost}g) is affordable.")
    elif not target:
        value = 85 if gold >= 1300 else (55 if gold >= 1000 else 20)
        if gold >= 1000:
            reasons.append(f"{gold}g buys a full component.")
    else:
        value = 20
        if target:
            reasons.append(f"Only {gold}g: {target} still needs {remaining}g.")

    if hp < 30:
        value = max(value, 80)
        reasons.append(f"{hp}% HP: you can't hold lane or fight like this.")
    elif hp < 50:
        value += 15

    overstaying = bool(can_complete and holding_since is not None and t - holding_since >= 40)
    if imminent and hp >= 30:
        verdict = "STAY"
        headline = f"Don't recall: {imminent.name} in {imminent.seconds_remaining}s"
        reasons.insert(0, f"Recall + walk takes ~{RECALL_TRAVEL}s, you'd miss {imminent.name}.")
    elif overstaying:
        verdict = "OVERSTAYING"
        headline = f"You've had {target} money for {int(t - holding_since)}s. Crash and back now"
    elif value >= 75:
        verdict = "RECALL_AFTER_WAVE"
        headline = f"Crash the wave and recall for {buy or 'your items'}" if not can_complete else f"Crash the wave and recall to finish {target}"
    elif value >= 55:
        verdict = "RECALL_AFTER_WAVE" if t > 300 else "STAY"
        headline = f"Good recall window soon: {buy or str(gold) + 'g'} on the next crash" if verdict != "STAY" else "Stay for now, next crash is a fine back"
    else:
        verdict = "STAY"
        headline = "Stay in lane, your gold isn't worth a back yet"

    return RecallAdvice(
        verdict=verdict,  # type: ignore[arg-type]
        headline=headline,
        reasons=reasons[:3],
        gold=gold,
        target_item=target,
        remaining_cost=remaining,
        best_buy=buy,
        best_buy_cost=buy_cost,
        value=min(100, value),
        has_control_ward=CONTROL_WARD in owned_ids,
    )
