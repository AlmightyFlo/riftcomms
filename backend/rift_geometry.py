"""Coarse Summoner's Rift geometry for the proactive coach.

Coordinates are normalized minimap coordinates: x grows to the right, y grows
downwards, (0, 0) is the top-left corner. Blue side (ORDER) base is bottom-left,
red side (CHAOS) base is top-right. The river runs top-left -> bottom-right
(x == y) and mid lane runs bottom-left -> top-right (x + y == 1).
"""

from __future__ import annotations

import math

# Region centers in normalized minimap space
REGION_CENTERS: dict[str, tuple[float, float]] = {
    "top_lane": (0.10, 0.10),
    "mid_lane": (0.50, 0.50),
    "bot_lane": (0.90, 0.90),
    "top_river": (0.30, 0.30),
    "bot_river": (0.70, 0.70),
    "blue_top_jungle": (0.24, 0.52),
    "blue_bot_jungle": (0.50, 0.78),
    "red_top_jungle": (0.50, 0.22),
    "red_bot_jungle": (0.76, 0.48),
    "blue_base": (0.07, 0.93),
    "red_base": (0.93, 0.07),
}

LANE_REGION = {"TOP": "top_lane", "MID": "mid_lane", "BOT": "bot_lane"}

# Full normalized map width ~= 14,800 game units; jungler with boots ~= 370 u/s.
# Paths are never straight lines, so add a 20% detour factor.
SECONDS_PER_MAP_UNIT = 14800 / 370 * 1.2


def classify_region(x: float, y: float) -> str:
    """Maps a normalized minimap point to a named Rift region."""
    x = min(1.0, max(0.0, x))
    y = min(1.0, max(0.0, y))

    if x < 0.17 and y > 0.83:
        return "blue_base"
    if x > 0.83 and y < 0.17:
        return "red_base"
    if x < 0.13 or y < 0.13:
        return "top_lane"
    if x > 0.87 or y > 0.87:
        return "bot_lane"
    if abs(x + y - 1.0) < 0.09:
        return "mid_lane"
    if abs(x - y) < 0.09:
        return "top_river" if x + y < 1.0 else "bot_river"

    blue_side = x < y
    top_half = x + y < 1.0
    side = "blue" if blue_side else "red"
    half = "top" if top_half else "bot"
    return f"{side}_{half}_jungle"


def region_side(region: str) -> str:
    """Returns TOP / MID / BOT side for a region."""
    if region.startswith("top") or "_top_" in region:
        return "TOP"
    if region.startswith("bot") or "_bot_" in region:
        return "BOT"
    if region == "mid_lane":
        return "MID"
    return "BASE"


def region_label(region: str, my_team: str) -> str:
    """Human label for a region relative to the player's team."""
    mine = "blue" if my_team == "ORDER" else "red"
    fixed = {
        "top_lane": "top lane",
        "mid_lane": "mid lane",
        "bot_lane": "bot lane",
        "top_river": "top river",
        "bot_river": "bot river",
    }
    if region in fixed:
        return fixed[region]
    if region.endswith("_base"):
        return "your base" if region.startswith(mine) else "their base"
    owner = "your" if region.startswith(mine) else "their"
    half = "topside" if "_top_" in region else "botside"
    return f"{owner} {half} jungle"


def travel_seconds(region_a: str, region_b: str) -> float:
    ax, ay = REGION_CENTERS.get(region_a, (0.5, 0.5))
    bx, by = REGION_CENTERS.get(region_b, (0.5, 0.5))
    return math.hypot(ax - bx, ay - by) * SECONDS_PER_MAP_UNIT


def eta_to_lane(region: str, lane: str) -> float:
    """Seconds for the enemy jungler to walk from `region` to a lane's fighting area."""
    target = LANE_REGION.get(lane, "mid_lane")
    return travel_seconds(region, target)


def enemy_base_region(my_team: str) -> str:
    return "red_base" if my_team == "ORDER" else "blue_base"


def enemy_jungle_region(my_team: str, side: str) -> str:
    color = "red" if my_team == "ORDER" else "blue"
    return f"{color}_{'top' if side == 'TOP' else 'bot'}_jungle"
