from __future__ import annotations

import time
from typing import Any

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


def format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


class MacroEngine:
    """Deterministic state parser, objective timer tracker, and macro trigger detector.

    Converts raw Riot Live Client Data API JSON into structured GameStateSnapshot
    objects and emits high-signal TriggerEvents only when a meaningful macro
    decision window opens—preventing LLM spam during quiet laning.
    """

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._fired_once: set[str] = set()
        self._last_callout_wall_time: float = 0.0
        self._last_recall_alert_game_time: float = -999.0
        self._last_numbers_alert_game_time: float = -999.0
        self._last_jg_dead_alert_game_time: float = -999.0
        self._seen_enemy_items: dict[str, set[str]] = {}
        self._seen_event_ids: set[int] = set()

    def parse_snapshot(
        self,
        raw: dict[str, Any],
        source: str = "live",
        minimap_b64: str | None = None,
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

        players: list[PlayerSnapshot] = []
        active_team: str = "ORDER"
        active_champion = ""
        active_position = ""

        for p in raw.get("allPlayers") or []:
            riot_id = str(p.get("riotId") or p.get("summonerName") or "")
            team = "CHAOS" if p.get("team") == "CHAOS" else "ORDER"
            scores = p.get("scores") or {}
            items_raw = p.get("items") or []
            item_names = [str(it.get("displayName")) for it in items_raw if it.get("displayName")]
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

        if not active_champion and players:
            # Replay / spectator mode omits activePlayer; default perspective to first ORDER player
            fallback_player = next((p for p in players if p.team == "ORDER"), players[0])
            active_team = fallback_player.team
            active_champion = fallback_player.champion
            active_position = fallback_player.position
            active_name = active_name or fallback_player.riot_id

        player_team_map = {p.riot_id: p.team for p in players}
        player_team_map.update({p.riot_id.split("#")[0]: p.team for p in players})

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
            killer_team = player_team_map.get(killer) or player_team_map.get(killer.split("#")[0])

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
                # T1 turrets belong to ORDER (Blue), T2 turrets belong to CHAOS (Red)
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
            active_level=active_level,
            current_gold=current_gold,
            current_hp_pct=hp_pct,
            ally_kills=ally_kills,
            enemy_kills=enemy_kills,
            ally_towers_taken=ally_towers,
            enemy_towers_taken=enemy_towers,
            ally_dragons=ally_dragons,
            enemy_dragons=enemy_dragons,
            ally_grubs=ally_grubs,
            enemy_grubs=enemy_grubs,
            players=players,
            objectives=objectives,
            minimap_preview_b64=minimap_b64,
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
        if last_dragon_kill is None:
            next_drag = DRAGON_FIRST_SPAWN
        else:
            next_drag = int(last_dragon_kill + dragon_respawn)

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
                status="up" if drag_rem == 0 else ("spawning_soon" if drag_rem <= 60 else "countdown"),
                seconds_remaining=drag_rem,
                next_spawn_time=next_drag,
                ally_count=ally_dragons,
                enemy_count=enemy_dragons,
                detail=soul_detail,
            )
        )

        # 2. Voidgrubs (06:00 -> 14:45)
        if game_time >= GRUBS_DESPAWN or grubs_killed_count >= 3:
            grub_status = "expired"
            grub_rem = None
            grub_detail = "Cleared" if grubs_killed_count >= 3 else "Despawned"
        elif game_time >= GRUBS_FIRST_SPAWN:
            grub_status = "up"
            grub_rem = 0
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
            herald_status = "expired"
            herald_rem = None
            herald_detail = "Taken" if herald_killed else "Despawned"
        elif game_time >= HERALD_SPAWN:
            herald_status = "up"
            herald_rem = 0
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
                status="up" if baron_rem == 0 else ("spawning_soon" if baron_rem <= 60 else "countdown"),
                seconds_remaining=baron_rem,
                next_spawn_time=next_baron,
                detail="Live in pit" if baron_rem == 0 else f"At {format_clock(next_baron)}",
            )
        )

        # 5. Turret Plates (fall at 14:00)
        if game_time >= PLATES_FALL_TIME:
            plate_status = "expired"
            plate_rem = None
            plate_detail = "Plates fallen"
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
    ) -> list[TriggerEvent]:
        """Evaluates the current snapshot and returns at most one highest-priority
        actionable TriggerEvent (respecting anti-spam cooldowns).
        """
        sr_modes = {"CLASSIC", "PRACTICETOOL", "SWIFTPLAY", "ULTBOOK", "URF"}
        if not snapshot.connected or snapshot.game_mode not in sr_modes:
            return []

        now = now_wall if now_wall is not None else time.monotonic()
        t = snapshot.game_time
        candidates: list[TriggerEvent] = []

        obj_map = {o.key: o for o in snapshot.objectives}

        # 1. Enemy jungler down -> Urgent cross-map/objective window
        enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
        enemy_jg = next((p for p in enemies if p.position == "JUNGLE" or "Smite" in p.summoner_spells), None)
        if (
            enemy_jg
            and enemy_jg.is_dead
            and enemy_jg.respawn_timer >= 15
            and (t - self._last_jg_dead_alert_game_time) >= 45
        ):
            live_objs = [
                o.name
                for o in snapshot.objectives
                if o.key in ("dragon", "grubs", "herald", "baron")
                and o.status in ("up", "spawning_soon")
                and (o.seconds_remaining or 0) <= 30
            ]
            if live_objs or t >= 240:
                self._last_jg_dead_alert_game_time = t
                target_str = ", ".join(live_objs) if live_objs else "invade or river control"
                candidates.append(
                    TriggerEvent(
                        event_key=f"enemy_jg_down_{int(t // 45)}",
                        category="urgent",
                        summary=f"Enemy jungler {enemy_jg.champion} dead for {int(enemy_jg.respawn_timer)}s; open window for {target_str}.",
                        game_time=t,
                        urgent=True,
                        context_notes=[f"No enemy Smite for {int(enemy_jg.respawn_timer)}s."],
                    )
                )

        # 2. Multi-enemy numbers advantage (2+ dead)
        dead_enemies = [p for p in enemies if p.is_dead and p.respawn_timer >= 14]
        if len(dead_enemies) >= 2 and (t - self._last_numbers_alert_game_time) >= 50:
            self._last_numbers_alert_game_time = t
            names = ", ".join(p.champion for p in dead_enemies)
            candidates.append(
                TriggerEvent(
                    event_key=f"numbers_adv_{int(t // 50)}",
                    category="urgent",
                    summary=f"Numbers advantage: {len(dead_enemies)} enemies dead ({names}). Convert tempo into tower or neutral objective.",
                    game_time=t,
                    urgent=True,
                )
            )

        # 3. Objective setup timers (60s and 30s windows)
        dragon = obj_map.get("dragon")
        if dragon and dragon.next_spawn_time and dragon.seconds_remaining is not None:
            for window in (60, 28):
                key = f"dragon_{dragon.next_spawn_time}_{window}"
                if 0 < dragon.seconds_remaining <= window and key not in self._fired_once:
                    self._fired_once.add(key)
                    urgent = window <= 30 or dragon.detail == "SOUL POINT" or dragon.name == "Elder Dragon"
                    candidates.append(
                        TriggerEvent(
                            event_key=key,
                            category="urgent" if urgent else "macro",
                            summary=f"{dragon.name} spawns in {dragon.seconds_remaining}s ({dragon.detail}). Time wave crash, recall spend, and river vision.",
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
                    candidates.append(
                        TriggerEvent(
                            event_key=key,
                            category="urgent" if window <= 30 else "macro",
                            summary=f"Baron Nashor spawns in {baron.seconds_remaining}s. Prep mid prio, side wave push, and top river wards.",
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
                        summary=f"Voidgrubs spawn in {grubs.seconds_remaining}s. Look for top/mid wave prio to rotate first.",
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
                        summary=f"Rift Herald spawns in {herald.seconds_remaining}s. Set up mid push and top river vision.",
                        game_time=t,
                    )
                )

        # 4. Turret plates falling soon (13:15)
        plates = obj_map.get("plates")
        if plates and plates.seconds_remaining is not None and 0 < plates.seconds_remaining <= 45:
            key = "plates_falling_45"
            if key not in self._fired_once:
                self._fired_once.add(key)
                candidates.append(
                    TriggerEvent(
                        event_key=key,
                        category="tempo",
                        summary=f"Turret plates fall in {plates.seconds_remaining}s. Cash in last plate or take a clean tempo reset.",
                        game_time=t,
                    )
                )

        # 5. First outer tower destroyed -> Bot/Mid swap macro check
        events = (raw.get("events") or {}).get("Events") or []
        for ev in events:
            ev_id = int(ev.get("EventID") or -1)
            if ev_id in self._seen_event_ids:
                continue
            self._seen_event_ids.add(ev_id)
            if ev.get("EventName") == "TurretKilled" and "first_tower_swap" not in self._fired_once:
                self._fired_once.add("first_tower_swap")
                candidates.append(
                    TriggerEvent(
                        event_key="first_tower_swap",
                        category="macro",
                        summary="First turret just fell. Re-evaluate lane assignments (bot rotate mid, solo laners catch side waves).",
                        game_time=t,
                    )
                )

        # 6. Enemy major item completion spike (price >= 2600g)
        for enemy_raw in raw.get("allPlayers") or []:
            team = "CHAOS" if enemy_raw.get("team") == "CHAOS" else "ORDER"
            if team == snapshot.active_team:
                continue
            champ = str(enemy_raw.get("championName") or "Enemy")
            known = self._seen_enemy_items.setdefault(champ, set())
            for it in enemy_raw.get("items") or []:
                item_name = str(it.get("displayName") or "")
                price = int(it.get("price") or 0)
                if item_name and price >= 2600 and item_name not in known:
                    known.add(item_name)
                    # Avoid firing on initial snapshot when connecting mid-game
                    if len(self._seen_event_ids) > 0 and t >= 300:
                        candidates.append(
                            TriggerEvent(
                                event_key=f"enemy_spike_{champ}_{item_name}",
                                category="tempo",
                                summary=f"Enemy {champ} just completed {item_name}. Respect their combat spike before forcing skirmishes.",
                                game_time=t,
                            )
                        )

        # 7. Active player high unspent gold breakpoint
        active_player = next(
            (p for p in snapshot.players if p.champion == snapshot.active_champion and p.team == snapshot.active_team),
            None,
        )
        is_alive = not (active_player.is_dead if active_player else False)
        if (
            is_alive
            and t >= 210
            and snapshot.current_gold >= 1450
            and (t - self._last_recall_alert_game_time) >= 120
        ):
            self._last_recall_alert_game_time = t
            candidates.append(
                TriggerEvent(
                    event_key=f"gold_recall_{int(t // 120)}",
                    category="tempo",
                    summary=f"Sitting on {snapshot.current_gold}g unspent gold. Crash next wave and reset before fighting.",
                    game_time=t,
                )
            )

        if not candidates:
            return []

        # Prioritize urgent events first
        candidates.sort(key=lambda c: (not c.urgent, c.category != "macro"))
        chosen = candidates[0]

        # Enforce cooldown for non-urgent callouts; urgent calls only need 6s gap
        min_gap = 6.0 if chosen.urgent else float(cooldown_seconds)
        if (now - self._last_callout_wall_time) < min_gap:
            return []

        self._last_callout_wall_time = now
        return [chosen]
