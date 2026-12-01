from __future__ import annotations

import time
from typing import Any

from backend.map_state import (
    classify_archetype,
    compute_lane_matchups,
    compute_wave_clock,
    parse_turret_structures,
    summarize_recent_events,
)
from backend.models import GameStateSnapshot, ObjectiveTimer, PlayerSnapshot, TriggerEvent

# Standard Summoner's Rift objective timings (seconds)
DRAGON_FIRST_SPAWN = 300        # 05:00
DRAGON_RESPAWN = 300            # 05:00
ELDER_RESPAWN = 360             # 06:00
GRUBS_FIRST_SPAWN = 360         # 06:00
GRUBS_DESPAWN = 885             # 14:45 (before Herald)
PLATES_FALL_TIME = 840          # 14:00
HERALD_SPAWN = 900              # 15:00
BARON_FIRST_SPAWN = 1200        # 20:00
BARON_RESPAWN = 360             # 06:00

SUMMONERS_RIFT_MODES = {"CLASSIC", "PRACTICETOOL", "SWIFTPLAY", "ULTBOOK", "URF"}


def format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


class MacroEngine:
    """High-IQ deterministic state parser, map/wave tracker, and situational trigger engine.

    Parses full Summoner's Rift telemetry (turret layout, lane-by-lane gold diffs,
    completed items, summoner spells, wave/cannon clock, death counts, momentum)
    and fires only high-signal, contextually valid TriggerEvents.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._fired_once: set[str] = set()
        self._last_callout_wall_time: float = 0.0
        self._last_recall_alert_game_time: float = -999.0
        self._last_numbers_alert_game_time: float = -999.0
        self._last_disadvantage_alert_game_time: float = -999.0
        self._last_jg_dead_alert_game_time: float = -999.0
        self._last_respawn_plan_game_time: float = -999.0
        self._seen_enemy_items: dict[str, set[str]] = {}
        self._seen_event_ids: set[int] = set()
        self._initialized_items: bool = False

    def parse_snapshot(
        self,
        raw: dict[str, Any],
        source: str = "live",
        minimap_b64: str | None = None,
        minimap_status: str = "",
        ai_status: str = "offline_no_key",
        last_ai_error: str | None = None,
    ) -> GameStateSnapshot:
        game_data = raw.get("gameData") or {}
        game_time = float(game_data.get("gameTime") or 0.0)
        game_mode = str(game_data.get("gameMode") or "CLASSIC")

        active_raw = raw.get("activePlayer") or {}
        active_name = str(
            active_raw.get("riotId")
            or active_raw.get("summonerName")
            or active_raw.get("riotIdGameName")
            or ""
        )
        current_gold = int(float(active_raw.get("currentGold") or 0.0))
        active_level = int(active_raw.get("level") or 1)
        champ_stats = active_raw.get("championStats") or {}
        max_hp = float(champ_stats.get("maxHealth") or 1.0)
        cur_hp = float(champ_stats.get("currentHealth") or max_hp)
        hp_pct = max(0, min(100, int(round((cur_hp / max(1.0, max_hp)) * 100))))

        max_res = float(champ_stats.get("resourceMax") or 0.0)
        cur_res = float(champ_stats.get("resourceValue") or 0.0)
        res_pct = 100 if max_res <= 1.0 else max(0, min(100, int(round((cur_res / max_res) * 100))))

        players: list[PlayerSnapshot] = []
        active_team: str = "ORDER"
        active_champion = ""
        active_position = ""
        active_is_dead = False
        active_respawn_timer = 0.0
        active_has_tp = False

        for p in raw.get("allPlayers") or []:
            riot_id = str(p.get("riotId") or p.get("summonerName") or "")
            team = "CHAOS" if p.get("team") == "CHAOS" else "ORDER"
            scores = p.get("scores") or {}
            items_raw = p.get("items") or []
            item_names = [str(it.get("displayName")) for it in items_raw if it.get("displayName")]
            item_ids = [int(it.get("itemID") or 0) for it in items_raw if it.get("itemID")]
            completed_items = [
                str(it.get("displayName"))
                for it in items_raw
                if it.get("displayName") and int(it.get("price") or 0) >= 2200
            ]
            item_gold = sum(int(it.get("price") or 0) * max(1, int(it.get("count") or 1)) for it in items_raw)
            spells_raw = p.get("summonerSpells") or {}
            spells = [
                str((spells_raw.get("summonerSpellOne") or {}).get("displayName") or ""),
                str((spells_raw.get("summonerSpellTwo") or {}).get("displayName") or ""),
            ]
            spells = [s for s in spells if s]

            snap = PlayerSnapshot(
                riot_id=riot_id,
                champion=str(p.get("championName") or "Unknown"),
                champion_key=str(p.get("rawChampionName") or ""),
                team=team,
                position=str(p.get("position") or ""),
                level=int(p.get("level") or 1),
                kills=int(scores.get("kills") or 0),
                deaths=int(scores.get("deaths") or 0),
                assists=int(scores.get("assists") or 0),
                cs=int(scores.get("creepScore") or 0),
                ward_score=float(scores.get("wardScore") or 0.0),
                is_dead=bool(p.get("isDead") or False),
                respawn_timer=float(p.get("respawnTimer") or 0.0),
                items=item_names,
                item_ids=item_ids,
                completed_items=completed_items,
                item_gold_value=item_gold,
                summoner_spells=spells,
            )
            players.append(snap)

            if active_name and (
                riot_id == active_name
                or str(p.get("summonerName") or "") == active_name
                or riot_id.split("#")[0] == active_name.split("#")[0]
            ):
                active_team = team
                active_champion = snap.champion
                active_position = snap.position
                active_is_dead = snap.is_dead
                active_respawn_timer = snap.respawn_timer
                active_has_tp = any("teleport" in s.lower() for s in spells)

        if not active_champion and players:
            fallback_player = next((p for p in players if p.team == "ORDER"), players[0])
            active_team = fallback_player.team
            active_champion = fallback_player.champion
            active_position = fallback_player.position
            active_name = active_name or fallback_player.riot_id
            active_is_dead = fallback_player.is_dead
            active_respawn_timer = fallback_player.respawn_timer
            active_has_tp = any("teleport" in s.lower() for s in fallback_player.summoner_spells)

        player_info: dict[str, tuple[str, str]] = {}
        for p in players:
            player_info[p.riot_id] = (p.champion, p.team)
            player_info[p.riot_id.split("#")[0]] = (p.champion, p.team)

        events = (raw.get("events") or {}).get("Events") or []
        ally_dragons = 0
        enemy_dragons = 0
        ally_grubs = 0
        enemy_grubs = 0
        ally_towers = 0
        enemy_towers = 0

        last_dragon_kill: float | None = None
        last_baron_kill: float | None = None
        herald_killed = False
        grubs_killed_count = 0

        for ev in events:
            name = str(ev.get("EventName") or "")
            ev_time = float(ev.get("EventTime") or 0.0)
            killer = str(ev.get("KillerName") or "")
            k_info = player_info.get(killer) or player_info.get(killer.split("#")[0])
            killer_team = k_info[1] if k_info else None

            if name == "DragonKill":
                last_dragon_kill = ev_time
                if killer_team == active_team:
                    ally_dragons += 1
                elif killer_team is not None:
                    enemy_dragons += 1
            elif name == "HordeKill":
                grubs_killed_count += 1
                if killer_team == active_team:
                    ally_grubs += 1
                elif killer_team is not None:
                    enemy_grubs += 1
            elif name == "HeraldKill":
                herald_killed = True
            elif name == "BaronKill":
                last_baron_kill = ev_time
            elif name == "TurretKilled":
                turret_name = str(ev.get("TurretKilled") or "")
                if "T2_" in turret_name:
                    if active_team == "ORDER":
                        ally_towers += 1
                    else:
                        enemy_towers += 1
                elif "T1_" in turret_name:
                    if active_team == "CHAOS":
                        ally_towers += 1
                    else:
                        enemy_towers += 1
                elif killer_team == active_team:
                    ally_towers += 1
                elif killer_team is not None:
                    enemy_towers += 1

        ally_kills = sum(p.kills for p in players if p.team == active_team)
        enemy_kills = sum(p.kills for p in players if p.team != active_team)
        ally_team_gold = sum(p.item_gold_value for p in players if p.team == active_team)
        enemy_team_gold = sum(p.item_gold_value for p in players if p.team != active_team)

        lanes = parse_turret_structures(events, active_team)
        matchups, strong_side, weak_side = compute_lane_matchups(players, active_team)
        wave_clock = compute_wave_clock(game_time)
        recent_events = summarize_recent_events(events, game_time, player_info, active_team)
        archetype = classify_archetype(active_champion, active_position)

        objectives = self._compute_objectives(
            game_time=game_time,
            ally_dragons=ally_dragons,
            enemy_dragons=enemy_dragons,
            ally_grubs=ally_grubs,
            enemy_grubs=enemy_grubs,
            grubs_killed_count=grubs_killed_count,
            last_dragon_kill=last_dragon_kill,
            herald_killed=herald_killed,
            last_baron_kill=last_baron_kill,
        )

        return GameStateSnapshot(
            connected=True,
            source="simulator" if source == "simulator" else "live",
            game_mode=game_mode,
            game_time=game_time,
            active_player_name=active_name,
            active_champion=active_champion,
            active_team="CHAOS" if active_team == "CHAOS" else "ORDER",
            active_position=active_position,
            active_archetype=archetype,
            active_level=active_level,
            active_is_dead=active_is_dead,
            active_respawn_timer=active_respawn_timer,
            active_has_tp=active_has_tp,
            current_gold=current_gold,
            current_hp_pct=hp_pct,
            current_resource_pct=res_pct,
            ally_kills=ally_kills,
            enemy_kills=enemy_kills,
            ally_team_item_gold=ally_team_gold,
            enemy_team_item_gold=enemy_team_gold,
            ally_towers_taken=ally_towers,
            enemy_towers_taken=enemy_towers,
            ally_dragons=ally_dragons,
            enemy_dragons=enemy_dragons,
            ally_grubs=ally_grubs,
            enemy_grubs=enemy_grubs,
            strong_side=strong_side,
            weak_side=weak_side,
            lanes=lanes,
            matchups=matchups,
            wave_clock=wave_clock,
            recent_events=recent_events,
            players=players,
            objectives=objectives,
            minimap_preview_b64=minimap_b64,
            minimap_status=minimap_status,
            ai_status="live_ai"
            if ai_status == "live_ai"
            else ("api_error" if ai_status == "api_error" else "offline_no_key"),
            last_ai_error=last_ai_error,
        )

    def _compute_objectives(
        self,
        *,
        game_time: float,
        ally_dragons: int,
        enemy_dragons: int,
        ally_grubs: int,
        enemy_grubs: int,
        grubs_killed_count: int,
        last_dragon_kill: float | None,
        herald_killed: bool,
        last_baron_kill: float | None,
    ) -> list[ObjectiveTimer]:
        objectives: list[ObjectiveTimer] = []

        # 1. Dragon / Elder Dragon
        has_soul = ally_dragons >= 4 or enemy_dragons >= 4
        dragon_name = "Elder Dragon" if has_soul else "Dragon"
        dragon_respawn = ELDER_RESPAWN if has_soul else DRAGON_RESPAWN
        next_drag = DRAGON_FIRST_SPAWN if last_dragon_kill is None else int(last_dragon_kill + dragon_respawn)
        drag_rem = max(0, int(next_drag - game_time))
        soul_detail = (
            "Elder Execute Buff"
            if has_soul
            else "SOUL POINT"
            if (ally_dragons == 3 or enemy_dragons == 3)
            else f"{ally_dragons}–{enemy_dragons}"
        )
        objectives.append(
            ObjectiveTimer(
                key="dragon",
                name=dragon_name,
                status="up" if drag_rem == 0 else ("spawning_soon" if drag_rem <= 65 else "countdown"),
                seconds_remaining=drag_rem,
                next_spawn_time=next_drag,
                ally_count=ally_dragons,
                enemy_count=enemy_dragons,
                detail=soul_detail,
            )
        )

        # 2. Voidgrubs (06:00 -> 14:45)
        if game_time >= GRUBS_DESPAWN or grubs_killed_count >= 3:
            grub_status, grub_rem = "expired", None
            grub_detail = "Cleared" if grubs_killed_count >= 3 else "Despawned"
        elif game_time >= GRUBS_FIRST_SPAWN:
            grub_status, grub_rem = "up", 0
            grub_detail = f"{3 - grubs_killed_count} remaining"
        else:
            grub_rem = int(GRUBS_FIRST_SPAWN - game_time)
            grub_status = "spawning_soon" if grub_rem <= 60 else "countdown"
            grub_detail = "Top river"
        objectives.append(
            ObjectiveTimer(
                key="grubs",
                name="Voidgrubs",
                status=grub_status,
                seconds_remaining=grub_rem,
                next_spawn_time=GRUBS_FIRST_SPAWN,
                ally_count=ally_grubs,
                enemy_count=enemy_grubs,
                detail=grub_detail,
            )
        )

        # 3. Rift Herald (15:00 -> 20:00)
        if herald_killed or game_time >= BARON_FIRST_SPAWN:
            herald_status, herald_rem = "expired", None
            herald_detail = "Taken" if herald_killed else "Despawned"
        elif game_time >= HERALD_SPAWN:
            herald_status, herald_rem = "up", 0
            herald_detail = "Live in pit"
        else:
            herald_rem = int(HERALD_SPAWN - game_time)
            herald_status = "spawning_soon" if herald_rem <= 60 else "countdown"
            herald_detail = "Spawns 15:00"
        objectives.append(
            ObjectiveTimer(
                key="herald",
                name="Rift Herald",
                status=herald_status,
                seconds_remaining=herald_rem,
                next_spawn_time=HERALD_SPAWN,
                detail=herald_detail,
            )
        )

        # 4. Baron Nashor (20:00 + 6:00 respawn)
        next_baron = BARON_FIRST_SPAWN if last_baron_kill is None else int(last_baron_kill + BARON_RESPAWN)
        baron_rem = max(0, int(next_baron - game_time))
        objectives.append(
            ObjectiveTimer(
                key="baron",
                name="Baron Nashor",
                status="up" if baron_rem == 0 else ("spawning_soon" if baron_rem <= 65 else "countdown"),
                seconds_remaining=baron_rem,
                next_spawn_time=next_baron,
                detail="Live in pit" if baron_rem == 0 else f"At {format_clock(next_baron)}",
            )
        )

        # 5. Turret Plates (fall at 14:00)
        if game_time >= PLATES_FALL_TIME:
            plate_status, plate_rem, plate_detail = "expired", None, "Plates fallen"
        else:
            plate_rem = int(PLATES_FALL_TIME - game_time)
            plate_status = "spawning_soon" if plate_rem <= 60 else "countdown"
            plate_detail = "125g each"
        objectives.append(
            ObjectiveTimer(
                key="plates",
                name="Turret Plates",
                status=plate_status,
                seconds_remaining=plate_rem,
                next_spawn_time=PLATES_FALL_TIME,
                detail=plate_detail,
            )
        )

        return objectives

    def detect_triggers(
        self,
        snapshot: GameStateSnapshot,
        raw: dict[str, Any],
        cooldown_seconds: int = 18,
        now_wall: float | None = None,
        extra_candidates: list[TriggerEvent] | None = None,
    ) -> list[TriggerEvent]:
        """Evaluates the current snapshot and returns at most one highest-priority
        contextually valid TriggerEvent.
        """
        if not snapshot.connected or snapshot.game_mode not in SUMMONERS_RIFT_MODES:
            return []

        now = now_wall if now_wall is not None else time.monotonic()
        t = snapshot.game_time
        candidates: list[TriggerEvent] = []

        allies = [p for p in snapshot.players if p.team == snapshot.active_team]
        enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
        dead_allies = [p for p in allies if p.is_dead and p.respawn_timer >= 10]
        dead_enemies = [p for p in enemies if p.is_dead and p.respawn_timer >= 12]
        obj_map = {o.key: o for o in snapshot.objectives}

        # Seed seen enemy items silently on first snapshot so mid-game reconnects don't spam
        if not self._initialized_items:
            for e in enemies:
                self._seen_enemy_items[e.champion] = set(e.completed_items)
            self._initialized_items = True

        # 0. Player is dead -> ONLY fire a Respawn Plan when 3-8s left (never tell a dead player to push/reset!)
        if snapshot.active_is_dead:
            if (
                2.0 <= snapshot.active_respawn_timer <= 8.5
                and (t - self._last_respawn_plan_game_time) >= 40
            ):
                self._last_respawn_plan_game_time = t
                candidates.append(
                    TriggerEvent(
                        event_key=f"respawn_plan_{int(t // 40)}",
                        category="macro",
                        summary=(
                            f"You respawn in {int(snapshot.active_respawn_timer)}s with {snapshot.current_gold}g. "
                            "Call the exact lane or objective to path toward straight out of base."
                        ),
                        game_time=t,
                        urgent=False,
                    )
                )
            return self._select_with_cooldown(candidates, cooldown_seconds, now)

        # 1. Disadvantage / Cross-Map Trade alert (2+ allies dead while objective is live/soon)
        live_major = [
            o
            for o in snapshot.objectives
            if o.key in ("dragon", "baron", "herald")
            and (o.status == "up" or (o.seconds_remaining is not None and o.seconds_remaining <= 35))
        ]
        if (
            len(dead_allies) >= 2
            and len(dead_enemies) == 0
            and live_major
            and (t - self._last_disadvantage_alert_game_time) >= 45
        ):
            self._last_disadvantage_alert_game_time = t
            obj_name = live_major[0].name
            dead_names = ", ".join(f"{p.champion}({int(p.respawn_timer)}s)" for p in dead_allies)
            candidates.append(
                TriggerEvent(
                    event_key=f"give_and_trade_{int(t // 45)}",
                    category="urgent",
                    summary=(
                        f"OUTNUMBERED: {len(dead_allies)} allies dead ({dead_names}) with {obj_name} contested. "
                        "Do NOT facecheck/contest; call exact cross-map trade (side T2 tower, opposite camps, or wave defense)."
                    ),
                    game_time=t,
                    urgent=True,
                )
            )

        # 2. Enemy jungler down -> Urgent Smite-advantage objective / invade window
        enemy_jg = next((p for p in enemies if p.position == "JUNGLE" or "Smite" in p.summoner_spells), None)
        ally_jg = next((p for p in allies if p.position == "JUNGLE" or "Smite" in p.summoner_spells), None)
        if (
            enemy_jg
            and enemy_jg.is_dead
            and enemy_jg.respawn_timer >= 15
            and len(dead_allies) <= 1
            and (t - self._last_jg_dead_alert_game_time) >= 45
        ):
            live_objs = [
                o.name
                for o in snapshot.objectives
                if o.key in ("dragon", "grubs", "herald", "baron")
                and o.status in ("up", "spawning_soon")
                and (o.seconds_remaining or 0) <= 25
            ]
            if live_objs or t >= 240:
                self._last_jg_dead_alert_game_time = t
                ally_smite_note = "Ally jungler is ALIVE with Smite." if (ally_jg and not ally_jg.is_dead) else "Ally jungler is ALSO dead."
                target_str = ", ".join(live_objs) if live_objs else "top/bot river control or enemy jungle camps"
                candidates.append(
                    TriggerEvent(
                        event_key=f"enemy_jg_down_{int(t // 45)}",
                        category="urgent",
                        summary=(
                            f"Enemy jungler {enemy_jg.champion} dead for {int(enemy_jg.respawn_timer)}s. "
                            f"{ally_smite_note} Window for {target_str}."
                        ),
                        game_time=t,
                        urgent=True,
                    )
                )

        # 3. Multi-enemy numbers advantage (2+ enemies dead while our team is mostly alive)
        if (
            len(dead_enemies) >= 2
            and len(dead_allies) < len(dead_enemies)
            and (t - self._last_numbers_alert_game_time) >= 50
        ):
            self._last_numbers_alert_game_time = t
            names = ", ".join(f"{p.champion}({int(p.respawn_timer)}s)" for p in dead_enemies)
            candidates.append(
                TriggerEvent(
                    event_key=f"numbers_adv_{int(t // 50)}",
                    category="urgent",
                    summary=f"NUMBERS ADVANTAGE: {len(dead_enemies)} enemies dead ({names}). Pick the highest-value conversion (Baron/Dragon/open T1 or T2 tower).",
                    game_time=t,
                    urgent=True,
                )
            )

        # 4. Objective setup windows WITH real recall-timing math (60s reset window vs 28s position window)
        dragon = obj_map.get("dragon")
        if dragon and dragon.next_spawn_time and dragon.seconds_remaining is not None:
            for window in (60, 28):
                key = f"dragon_{dragon.next_spawn_time}_{window}"
                if 0 < dragon.seconds_remaining <= window and key not in self._fired_once:
                    self._fired_once.add(key)
                    urgent = window <= 30 or dragon.detail == "SOUL POINT" or dragon.name == "Elder Dragon"
                    recall_note = self._build_objective_prep_note(snapshot, dragon.seconds_remaining, side="BOT")
                    candidates.append(
                        TriggerEvent(
                            event_key=key,
                            category="urgent" if urgent else "macro",
                            summary=f"{dragon.name} spawns in {dragon.seconds_remaining}s ({dragon.detail}). {recall_note}",
                            game_time=t,
                            urgent=urgent,
                        )
                    )

        baron = obj_map.get("baron")
        if baron and baron.next_spawn_time and baron.seconds_remaining is not None and t >= 1080:
            for window in (60, 28):
                key = f"baron_{baron.next_spawn_time}_{window}"
                if 0 < baron.seconds_remaining <= window and key not in self._fired_once:
                    self._fired_once.add(key)
                    recall_note = self._build_objective_prep_note(snapshot, baron.seconds_remaining, side="TOP")
                    candidates.append(
                        TriggerEvent(
                            event_key=key,
                            category="urgent" if window <= 30 else "macro",
                            summary=f"Baron Nashor spawns in {baron.seconds_remaining}s. {recall_note}",
                            game_time=t,
                            urgent=window <= 30,
                        )
                    )

        grubs = obj_map.get("grubs")
        if grubs and grubs.status == "spawning_soon" and grubs.seconds_remaining is not None:
            key = "grubs_prep_45"
            if 0 < grubs.seconds_remaining <= 45 and key not in self._fired_once:
                self._fired_once.add(key)
                candidates.append(
                    TriggerEvent(
                        event_key=key,
                        category="macro",
                        summary=f"Voidgrubs spawn in {grubs.seconds_remaining}s (top river). Give a role-specific call for {snapshot.active_position or 'your lane'}.",
                        game_time=t,
                    )
                )

        herald = obj_map.get("herald")
        if herald and herald.status == "spawning_soon" and herald.seconds_remaining is not None:
            key = "herald_prep_45"
            if 0 < herald.seconds_remaining <= 45 and key not in self._fired_once:
                self._fired_once.add(key)
                candidates.append(
                    TriggerEvent(
                        event_key=key,
                        category="macro",
                        summary=f"Rift Herald spawns in {herald.seconds_remaining}s (top river). Role={snapshot.active_position}, TP={snapshot.active_has_tp}.",
                        game_time=t,
                    )
                )

        # 5. Turret plates falling soon (13:15)
        plates = obj_map.get("plates")
        if plates and plates.seconds_remaining is not None and 0 < plates.seconds_remaining <= 45:
            key = "plates_falling_45"
            if key not in self._fired_once:
                self._fired_once.add(key)
                candidates.append(
                    TriggerEvent(
                        event_key=key,
                        category="tempo",
                        summary=f"Turret plates fall in {plates.seconds_remaining}s. Gold={snapshot.current_gold}g, HP={snapshot.current_hp_pct}%. Decide whether to take final plate or early reset.",
                        game_time=t,
                    )
                )

        # 6. Exact Turret Destroyed -> Lane-specific rotation/swap call
        events = (raw.get("events") or {}).get("Events") or []
        for ev in events:
            ev_id = int(ev.get("EventID") or -1)
            if ev_id in self._seen_event_ids:
                continue
            self._seen_event_ids.add(ev_id)
            if ev.get("EventName") == "TurretKilled":
                tname = str(ev.get("TurretKilled") or "")
                lane_label = "TOP" if "_L_" in tname else ("MID" if "_C_" in tname else ("BOT" if "_R_" in tname else "outer"))
                is_enemy_tower = ("T2_" in tname and snapshot.active_team == "ORDER") or ("T1_" in tname and snapshot.active_team == "CHAOS")
                owner_str = "Enemy" if is_enemy_tower else "Ally"
                if "first_tower_swap" not in self._fired_once:
                    self._fired_once.add("first_tower_swap")
                    candidates.append(
                        TriggerEvent(
                            event_key="first_tower_swap",
                            category="macro",
                            summary=(
                                f"{owner_str} {lane_label} outer turret just fell. "
                                f"Call the exact lane swap for {snapshot.active_champion} ({snapshot.active_position}, TP={snapshot.active_has_tp})."
                            ),
                            game_time=t,
                        )
                    )

        # 7. Enemy completed legendary item spike
        for enemy in enemies:
            known = self._seen_enemy_items.setdefault(enemy.champion, set())
            for item_name in enemy.completed_items:
                if item_name not in known:
                    known.add(item_name)
                    if t >= 300:
                        is_my_laner = enemy.position and enemy.position == snapshot.active_position
                        scope = "YOUR LANE OPPONENT" if is_my_laner else f"Enemy {enemy.position or ''}"
                        candidates.append(
                            TriggerEvent(
                                event_key=f"enemy_spike_{enemy.champion}_{item_name}",
                                category="tempo",
                                summary=f"{scope} {enemy.champion} just completed {item_name} (you have {snapshot.current_gold}g unspent). Advise combat/reset discipline.",
                                game_time=t,
                            )
                        )

        # 8. Gold recall breakpoint (only when alive, NOT right as an objective is <35s away, and wave-aware)
        imminent_obj = any(
            o.key in ("dragon", "baron") and o.seconds_remaining is not None and 0 < o.seconds_remaining < 35
            for o in snapshot.objectives
        )
        if (
            extra_candidates is None  # proactive wave advisor already owns recall timing
            and not imminent_obj
            and t >= 210
            and (snapshot.current_gold >= 1450 or (snapshot.current_gold >= 1050 and snapshot.current_hp_pct < 42))
            and (t - self._last_recall_alert_game_time) >= 120
        ):
            self._last_recall_alert_game_time = t
            wc = snapshot.wave_clock
            wave_note = (
                f"Next wave in {wc.next_wave_in_sec}s is a CANNON wave (great crash/recall timing)."
                if wc.is_next_wave_cannon
                else f"Next wave spawns in {wc.next_wave_in_sec}s."
            )
            candidates.append(
                TriggerEvent(
                    event_key=f"gold_recall_{int(t // 120)}",
                    category="tempo",
                    summary=f"You hold {snapshot.current_gold}g unspent at {snapshot.current_hp_pct}% HP. {wave_note} Call clean reset window.",
                    game_time=t,
                )
            )

        # Proactive coaching calls (wave management, gank danger, jungler tracking)
        candidates.extend(extra_candidates or [])
        return self._select_with_cooldown(candidates, cooldown_seconds, now)

    def _build_objective_prep_note(self, snapshot: GameStateSnapshot, sec_remaining: int, side: str) -> str:
        needs_reset = snapshot.current_gold >= 1050 or snapshot.current_hp_pct < 55
        if sec_remaining >= 45:
            if needs_reset:
                return (
                    f"Recall window IS OPEN (~34s recall+walk). Player has {snapshot.current_gold}g and "
                    f"{snapshot.current_hp_pct}% HP -> crash wave and reset NOW to arrive on time."
                )
            return (
                f"Player only has {snapshot.current_gold}g and {snapshot.current_hp_pct}% HP (healthy). "
                "Do NOT tell them to base; call lane push, river vision, or opposite-side TP pressure."
            )
        # <= 30s left -> too late to recall!
        return (
            f"TOO LATE TO RECALL ({sec_remaining}s left; recall+walk takes 34s). "
            f"Either position for {side}-side objective immediately or commit to an opposite-side push/TP play."
        )

    def _select_with_cooldown(
        self,
        candidates: list[TriggerEvent],
        cooldown_seconds: int,
        now: float,
    ) -> list[TriggerEvent]:
        if not candidates:
            return []
        candidates.sort(key=lambda c: (not c.urgent, c.category != "macro"))
        chosen = candidates[0]
        min_gap = 6.0 if chosen.urgent else float(cooldown_seconds)
        if (now - self._last_callout_wall_time) < min_gap:
            return []
        self._last_callout_wall_time = now
        return [chosen]
