"""Enemy jungler tracking and gank-danger estimation.

Combines every legitimate signal available to the player:
  * Live Client Data API events (kills/assists, epic monsters, turrets) that reveal
    where the enemy jungler just was.
  * Enemy jungler scoreboard data (CS stops rising -> not farming -> likely ganking;
    items change -> he is in base; dead -> respawn timer).
  * Optional: enemy icons on the player's own minimap capture.
  * Standard first-clear timings and objective spawn timers.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.minimap_tracker import DetectedIcon
from backend.models import DangerWindow, GameStateSnapshot, JunglerIntel, PlayerSnapshot
from backend.rift_geometry import (
    LANE_REGION,
    enemy_base_region,
    enemy_jungle_region,
    eta_to_lane,
    region_label,
    region_side,
)

LANES = ("TOP", "MID", "BOT")
POSITION_TO_LANE = {"TOP": "TOP", "MIDDLE": "MID", "BOTTOM": "BOT", "UTILITY": "BOT"}

# Standard early-game jungle timings (seconds)
CAMPS_SPAWN = 90
LVL3_GANK_START, LVL3_GANK_END = 135, 170       # 02:15 - 02:50 (3-camp clear)
FULLCLEAR_GANK_START, FULLCLEAR_GANK_END = 180, 235  # 03:00 - 03:55 (full clear + scuttle)
CS_STALL_SECONDS = 25
WALK_OUT_OF_BASE = 22


@dataclass
class Sighting:
    time: float
    region: str
    source: str
    confidence: float


def find_enemy_jungler(snapshot: GameStateSnapshot) -> PlayerSnapshot | None:
    enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
    return next((p for p in enemies if p.position.upper() == "JUNGLE"), None) or next(
        (p for p in enemies if any("smite" in s.lower() for s in p.summoner_spells)), None
    )


class JunglerTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.champion = ""
        self.sighting: Sighting | None = None
        self.prev_sighting: Sighting | None = None
        self.visible = False
        self.early_side_seen: str | None = None  # side of the enemy jungle where he started
        self._last_cs: int | None = None
        self._last_cs_change: float | None = None
        self._cs_changes = 0
        self._last_item_gold: int | None = None
        self._base_time: float | None = None
        self._was_dead = False
        self._respawned_at: float | None = None
        self._seen_events: set[int] = set()
        self.new_sighting = False  # True on the tick a fresh minimap sighting arrives
        self.just_based = False

    # ------------------------------------------------------------------ updates
    def update(
        self,
        snapshot: GameStateSnapshot,
        raw: dict[str, Any],
        icons: list[DetectedIcon] | None,
        simulated_sighting: tuple[str, float] | None = None,
    ) -> None:
        t = snapshot.game_time
        self.new_sighting = False
        self.just_based = False
        jg = find_enemy_jungler(snapshot)
        if not jg:
            return
        if jg.champion != self.champion:
            self.reset()
            self.champion = jg.champion

        # Death / respawn
        if jg.is_dead:
            self._was_dead = True
            self.visible = False
        elif self._was_dead:
            self._was_dead = False
            self._respawned_at = t
            self._record(Sighting(t, enemy_base_region(snapshot.active_team), "respawn", 0.9))

        # CS progression (only trusted once we've seen it move, proving the data is live)
        if self._last_cs is None or jg.cs != self._last_cs:
            if self._last_cs is not None and jg.cs > self._last_cs:
                self._cs_changes += 1
                self._last_cs_change = t
            elif self._last_cs is None:
                self._last_cs_change = t
            self._last_cs = jg.cs

        # Item purchases happen in base -> he just recalled
        if self._last_item_gold is not None and jg.item_gold_value > self._last_item_gold and not jg.is_dead:
            self._base_time = t
            self.just_based = True
            self._record(Sighting(t, enemy_base_region(snapshot.active_team), "bought items", 0.85))
        self._last_item_gold = jg.item_gold_value

        self._ingest_events(snapshot, raw, jg)

        # Minimap sightings
        seen_now: Sighting | None = None
        if icons:
            named = [i for i in icons if i.champion == jg.champion]
            if named:
                best = max(named, key=lambda i: i.match_score)
                seen_now = Sighting(t, best.region, "minimap", 0.95)
            else:
                # Unidentified enemy icons in jungle/river are most likely the jungler
                off_lane = [i for i in icons if i.region.endswith("jungle") or i.region.endswith("river")]
                if len(off_lane) == 1:
                    seen_now = Sighting(t, off_lane[0].region, "minimap", 0.6)
        if simulated_sighting:
            seen_now = Sighting(t, simulated_sighting[0], "minimap", simulated_sighting[1])

        if seen_now and not jg.is_dead:
            prev = self.sighting
            fresh = (
                not self.visible
                or prev is None
                or prev.region != seen_now.region
                or prev.source != "minimap"
            )
            self._record(seen_now)
            if fresh:
                self.new_sighting = True
            self.visible = True
            if t < CAMPS_SPAWN + 45 and self.early_side_seen is None:
                side = region_side(seen_now.region)
                if side in ("TOP", "BOT"):
                    self.early_side_seen = side
        else:
            self.visible = False

    def _record(self, s: Sighting) -> None:
        if self.sighting and self.sighting.time > s.time:
            return
        if self.sighting and (self.sighting.region != s.region or self.sighting.source != s.source):
            self.prev_sighting = self.sighting
        self.sighting = s

    def _ingest_events(self, snapshot: GameStateSnapshot, raw: dict[str, Any], jg: PlayerSnapshot) -> None:
        events = (raw.get("events") or {}).get("Events") or []
        by_name: dict[str, PlayerSnapshot] = {}
        for p in snapshot.players:
            by_name[p.riot_id] = p
            by_name[p.riot_id.split("#")[0]] = p

        def is_jg(name: str) -> bool:
            p = by_name.get(name) or by_name.get(name.split("#")[0])
            return bool(p and p.champion == jg.champion and p.team == jg.team)

        for ev in events:
            ev_id = int(ev.get("EventID") if ev.get("EventID") is not None else -1)
            if ev_id in self._seen_events:
                continue
            self._seen_events.add(ev_id)
            name = str(ev.get("EventName") or "")
            ev_time = float(ev.get("EventTime") or 0.0)
            if snapshot.game_time - ev_time > 90:
                continue
            killer = str(ev.get("KillerName") or "")
            assisters = [str(a) for a in (ev.get("Assisters") or [])]
            involved = is_jg(killer) or any(is_jg(a) for a in assisters)

            region: str | None = None
            if name == "ChampionKill":
                victim = by_name.get(str(ev.get("VictimName") or "")) or by_name.get(
                    str(ev.get("VictimName") or "").split("#")[0]
                )
                if involved and victim:
                    lane = POSITION_TO_LANE.get(victim.position.upper())
                    region = LANE_REGION[lane] if lane else None
            elif involved and name == "DragonKill":
                region = "bot_river"
            elif involved and name in ("HordeKill", "HeraldKill", "BaronKill"):
                region = "top_river"
            elif involved and name == "TurretKilled":
                tname = str(ev.get("TurretKilled") or "")
                lane = "TOP" if "_L_" in tname else ("MID" if "_C_" in tname else ("BOT" if "_R_" in tname else None))
                region = LANE_REGION[lane] if lane else None
            if region:
                self._record(Sighting(ev_time, region, name, 0.9))

    # ------------------------------------------------------------------ outputs
    def seconds_since_farm(self, t: float) -> int | None:
        if self._cs_changes < 2 or self._last_cs_change is None:
            return None
        return int(t - self._last_cs_change)

    def is_farming(self, t: float) -> bool:
        s = self.seconds_since_farm(t)
        return s is not None and s <= 12

    def is_stalling(self, t: float) -> bool:
        s = self.seconds_since_farm(t)
        return s is not None and s >= CS_STALL_SECONDS and t >= CAMPS_SPAWN + 60

    def predicted_side(self, snapshot: GameStateSnapshot) -> str:
        t = snapshot.game_time
        if self.sighting and t - self.sighting.time < 45:
            side = region_side(self.sighting.region)
            if side in ("TOP", "BOT"):
                return side
        if t < FULLCLEAR_GANK_END + 20 and self.early_side_seen:
            # Full clear ends on the opposite side from where it started
            return "BOT" if self.early_side_seen == "TOP" else "TOP"
        # Junglers path toward objectives that spawn soon
        for o in snapshot.objectives:
            if o.seconds_remaining is not None and 0 < o.seconds_remaining <= 50:
                if o.key == "dragon":
                    return "BOT"
                if o.key in ("grubs", "herald", "baron"):
                    return "TOP"
        return "UNKNOWN"

    def lane_threat(self, snapshot: GameStateSnapshot) -> tuple[dict[str, int], dict[str, float]]:
        """Returns (threat 0-100 per lane, seconds until the jungler could reach each lane)."""
        t = snapshot.game_time
        jg = find_enemy_jungler(snapshot)
        threats: dict[str, int] = {}
        safe_for: dict[str, float] = {}
        if not jg:
            return {lane: 35 for lane in LANES}, {}

        if jg.is_dead:
            for lane in LANES:
                eta = eta_to_lane(enemy_base_region(snapshot.active_team), lane)
                threats[lane] = 0
                safe_for[lane] = jg.respawn_timer + eta
            return threats, safe_for

        if t < CAMPS_SPAWN + 20:
            return {lane: 5 for lane in LANES}, {}

        side = self.predicted_side(snapshot)
        stalling = self.is_stalling(t)
        farming = self.is_farming(t)

        for lane in LANES:
            if self.sighting and (t - self.sighting.time) < 75:
                age = t - self.sighting.time
                eta = eta_to_lane(self.sighting.region, lane)
                if self.visible:
                    # He is on screen right now
                    if eta <= 8:
                        threat = 90
                    else:
                        threat = max(5, int(60 - eta * 1.6))
                    safe_for[lane] = max(0.0, eta)
                elif age < eta * 0.65:
                    threat = 12
                    safe_for[lane] = max(0.0, eta * 0.65 - age)
                else:
                    threat = min(85, int(30 + (age - eta * 0.65) * 1.8))
            else:
                threat = 40  # no info: assume he could be anywhere

            # Early-game clear windows
            if LVL3_GANK_START <= t <= LVL3_GANK_END:
                if self.early_side_seen is None or region_side(LANE_REGION[lane]) in (self.early_side_seen, "MID"):
                    threat = max(threat, 55)
            if FULLCLEAR_GANK_START <= t <= FULLCLEAR_GANK_END:
                if side == "UNKNOWN" or lane == side or lane == "MID":
                    threat = max(threat, 60)

            if stalling and not self.visible:
                threat = min(95, threat + 22)
            elif farming and not self.visible:
                threat = int(threat * 0.7)
            if side != "UNKNOWN" and not self.visible:
                if lane == side:
                    threat = min(95, threat + 12)
                elif lane != "MID":
                    threat = int(threat * 0.75)
            if self._base_time is not None and t - self._base_time < 15 and not self.visible:
                threat = min(threat, 10)
                safe_for[lane] = max(safe_for.get(lane, 0.0), WALK_OUT_OF_BASE + eta_to_lane(enemy_base_region(snapshot.active_team), lane) - (t - self._base_time))

            threats[lane] = max(0, min(100, threat))
        return threats, safe_for

    def danger_windows(self, snapshot: GameStateSnapshot, my_lane: str) -> list[DangerWindow]:
        t = snapshot.game_time
        jg = find_enemy_jungler(snapshot)
        name = jg.champion if jg else "Enemy jungler"
        windows: list[DangerWindow] = []

        if t <= LVL3_GANK_END:
            lanes = (
                [lane for lane in LANES if region_side(LANE_REGION[lane]) in (self.early_side_seen, "MID")]
                if self.early_side_seen
                else list(LANES)
            )
            windows.append(DangerWindow(start=LVL3_GANK_START, end=LVL3_GANK_END, label="Level 3 gank window (3-camp clear)", lanes=lanes, severity="medium"))
        if t <= FULLCLEAR_GANK_END:
            side = (
                ("BOT" if self.early_side_seen == "TOP" else "TOP")
                if self.early_side_seen
                else self.predicted_side(snapshot)
            )
            lanes = [side, "MID"] if side in ("TOP", "BOT") else list(LANES)
            label = "Full clear done, gank or scuttle"
            if side in ("TOP", "BOT"):
                label += f" (likely {side.lower()} side)"
            windows.append(DangerWindow(start=FULLCLEAR_GANK_START, end=FULLCLEAR_GANK_END, label=label, lanes=lanes, severity="high" if my_lane in lanes else "medium"))

        if jg and jg.is_dead:
            back = t + jg.respawn_timer
            windows.append(DangerWindow(start=back + WALK_OUT_OF_BASE, end=back + WALK_OUT_OF_BASE + 35, label=f"{name} back on the map after respawn", lanes=list(LANES), severity="medium"))

        if self.sighting and t - self.sighting.time < 60 and jg and not jg.is_dead:
            where = region_label(self.sighting.region, snapshot.active_team)
            for lane in ([my_lane] if my_lane in LANES else LANES):
                eta = eta_to_lane(self.sighting.region, lane)
                start = self.sighting.time + eta * 0.65
                if start + 25 >= t:
                    windows.append(
                        DangerWindow(
                            start=start,
                            end=start + 25,
                            label=f"{name} can reach {lane.lower()} (seen {where})",
                            lanes=[lane],
                            severity="high" if lane == my_lane else "low",
                        )
                    )

        for o in snapshot.objectives:
            if o.key not in ("dragon", "grubs", "herald", "baron") or o.next_spawn_time is None:
                continue
            if o.status in ("expired",):
                continue
            spawn = float(o.next_spawn_time)
            if spawn - 45 <= t + 120 and spawn + 15 >= t:
                lanes = ["BOT", "MID"] if o.key == "dragon" else ["TOP", "MID"]
                windows.append(
                    DangerWindow(
                        start=spawn - 45,
                        end=spawn + 15,
                        label=f"{name} likely near {o.name} setup",
                        lanes=lanes,
                        severity="high" if my_lane in lanes else "low",
                    )
                )

        windows = [w for w in windows if w.end >= t and w.start <= t + 150]
        windows.sort(key=lambda w: w.start)
        return windows[:6]

    def intel(self, snapshot: GameStateSnapshot) -> JunglerIntel:
        t = snapshot.game_time
        jg = find_enemy_jungler(snapshot)
        threats, _ = self.lane_threat(snapshot)
        if not jg:
            return JunglerIntel(lane_threat=threats)

        if jg.is_dead:
            status = "dead"
        elif self.visible:
            status = "visible"
        elif self._base_time is not None and t - self._base_time < 12:
            status = "in_base"
        elif self.is_stalling(t):
            status = "missing"
        elif self.is_farming(t):
            status = "farming"
        else:
            status = "unknown"

        notes: list[str] = []
        sff = self.seconds_since_farm(t)
        if status == "missing" and sff is not None:
            notes.append(f"No CS for {sff}s: not farming, probably looking for a gank or invade.")
        if status == "farming":
            notes.append("CS is still rising: he is clearing camps.")
        if self.early_side_seen and t < FULLCLEAR_GANK_END + 20:
            end_side = "bot" if self.early_side_seen == "TOP" else "top"
            notes.append(f"Started {self.early_side_seen.lower()} side, so the full clear should end {end_side} side.")

        s = self.sighting
        return JunglerIntel(
            champion=jg.champion,
            status=status,  # type: ignore[arg-type]
            last_seen_region=s.region if s else "",
            last_seen_label=region_label(s.region, snapshot.active_team) if s else "",
            last_seen_time=s.time if s else None,
            last_seen_source=s.source if s else "",
            predicted_side=self.predicted_side(snapshot),  # type: ignore[arg-type]
            seconds_since_farm=sff,
            respawn_in=int(jg.respawn_timer) if jg.is_dead else 0,
            level=jg.level,
            lane_threat=threats,
            notes=notes,
        )


__all__ = ["JunglerTracker", "find_enemy_jungler", "Sighting", "enemy_jungle_region"]
