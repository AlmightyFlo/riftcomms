"""Proactive coaching layer.

Runs every tick (not only on events) and produces:
  * CoachState: always-on decision support for the dashboard (wave call, gank
    danger, enemy jungler intel, danger timeline, minimap markers).
  * TriggerEvents with ready-to-speak lines for the voice channel when something
    changes that you should act on right now.
"""

from __future__ import annotations

from typing import Any

from backend.ddragon import DataDragon
from backend.item_planner import CONTROL_WARD, advise_recall
from backend.jungle_coach import coach_jungle
from backend.jungle_tracker import JunglerTracker, find_enemy_jungler
from backend.minimap_tracker import DetectedIcon
from backend.models import CoachState, GameStateSnapshot, MinimapMarker, TriggerEvent, VisionTip
from backend.rift_geometry import eta_to_lane, region_label
from backend.spell_tracker import SpellTracker
from backend.wave_advisor import LaneContext, advise

STEALTH_WARD, ORACLE_LENS, FARSIGHT = 3340, 3364, 3363
SUPPORT_QUEST_DONE = ("Bounty of Worlds", "Celestial Opposition", "Dream Maker", "Zaz'Zak", "Solstice Sleigh", "Bloodsong")

POSITION_TO_LANE = {"TOP": "TOP", "MIDDLE": "MID", "BOTTOM": "BOT", "UTILITY": "BOT", "JUNGLE": "JUNGLE"}
WAVE_CALL_MIN_GAP = 25.0
DANGER_CALL_GAP = 30.0
SPOT_CALL_GAP = 18.0


def resolve_role(snapshot: GameStateSnapshot, role_override: str = "AUTO") -> str:
    if role_override and role_override != "AUTO":
        return role_override
    pos = (snapshot.active_position or "").upper()
    if pos:
        return pos
    me = next((p for p in snapshot.players if p.team == snapshot.active_team and p.champion == snapshot.active_champion), None)
    if me and any("smite" in s.lower() for s in me.summoner_spells):
        return "JUNGLE"
    return ""


class ProactiveCoach:
    def __init__(self, dd: DataDragon | None = None) -> None:
        self.tracker = JunglerTracker()
        self.spells = SpellTracker()
        self.dd = dd or DataDragon()
        self.reset()

    def reset(self) -> None:
        self.tracker.reset()
        self.spells.reset()
        self._my_item_ids: list[int] | None = None
        self._my_base_time = -999.0
        self._holding_since: float | None = None
        self._last_gank_call = -999.0
        self._last_gank_lane = ""
        self._was_dead = False
        self._last_ward_voice = -999.0
        self._enemy_item_gold: dict[str, int] = {}
        self._enemy_base_time: dict[str, float] = {}
        self._last_wave_action = ""
        self._pending_action = ""
        self._pending_ticks = 0
        self._last_wave_call = -999.0
        self._danger_announced = False
        self._last_danger_call = -999.0
        self._commits: dict[str, Any] = {}
        self._last_spot_call = -999.0
        self._stall_called_at: float | None = None
        self._last_urgent_call = -999.0
        self._fired: set[str] = set()

    # ------------------------------------------------------------------
    def update(
        self,
        snapshot: GameStateSnapshot,
        raw: dict[str, Any],
        *,
        icons: list[DetectedIcon] | None = None,
        minimap_tracking: bool = False,
        simulated_sighting: tuple[str, float] | None = None,
        role_override: str = "AUTO",
        ranked_safe: bool = False,
    ) -> tuple[CoachState, list[TriggerEvent]]:
        t = snapshot.game_time
        self.tracker.update(snapshot, raw, icons, simulated_sighting)

        role = resolve_role(snapshot, role_override)
        my_lane = POSITION_TO_LANE.get(role, "")
        enemies = [p for p in snapshot.players if p.team != snapshot.active_team]

        # Enemy purchases happen in base: track who just recalled
        for e in enemies:
            prev = self._enemy_item_gold.get(e.champion)
            if prev is not None and e.item_gold_value > prev and not e.is_dead:
                self._enemy_base_time[e.champion] = t
            self._enemy_item_gold[e.champion] = e.item_gold_value

        me = next((p for p in snapshot.players if p.team == snapshot.active_team and p.champion == snapshot.active_champion), None)
        my_items = list(me.item_ids) if me else []
        if self._my_item_ids is not None and sum(my_items) != sum(self._my_item_ids) and len(my_items) >= len(self._my_item_ids):
            self._my_base_time = t  # you bought something: you're in base
        self._my_item_ids = my_items

        recall = advise_recall(snapshot, self.dd, my_items, self._holding_since)
        if recall.target_item and recall.gold >= recall.remaining_cost > 0:
            if self._holding_since is None:
                self._holding_since = t
        else:
            self._holding_since = None

        threats, safe_for = self.tracker.lane_threat(snapshot)
        intel = self.tracker.intel(snapshot)
        jg = find_enemy_jungler(snapshot)
        jg_name = jg.champion if jg else "their jungler"

        # Lane context
        if role == "UTILITY" or role == "BOTTOM":
            opp_positions = {"BOTTOM", "UTILITY"}
        elif role:
            opp_positions = {role}
        else:
            opp_positions = set()
        opponents = [e for e in enemies if e.position.upper() in opp_positions]
        matchup_positions = {"BOTTOM", "UTILITY"} if role in ("BOTTOM", "UTILITY") else {role}
        gold_diff = sum(m.gold_diff for m in snapshot.matchups if m.position in matchup_positions)
        level_diff = next((m.level_diff for m in snapshot.matchups if m.position == role), 0)

        lane_threat = threats.get(my_lane, 40) if my_lane in ("TOP", "MID", "BOT") else max(threats.values() or [40])
        visible_far = bool(
            self.tracker.visible
            and self.tracker.sighting
            and my_lane in ("TOP", "MID", "BOT")
            and eta_to_lane(self.tracker.sighting.region, my_lane) >= 18
        )
        if role == "JUNGLE":
            visible_far = bool(self.tracker.visible)

        ctx = LaneContext(
            my_lane=my_lane,
            role=role,
            opponents=opponents,
            opponents_dead=[o for o in opponents if o.is_dead and o.respawn_timer >= 8],
            opponents_in_base=[o for o in opponents if not o.is_dead and t - self._enemy_base_time.get(o.champion, -999) < 12],
            gold_diff=gold_diff,
            level_diff=level_diff,
            threat=lane_threat,
            safe_for=safe_for.get(my_lane, 0.0),
            jungler_name=jg_name,
            jungler_dead=bool(jg and jg.is_dead),
            jungler_visible_far=visible_far,
            recall=recall,
            opponents_no_flash=[o.champion for o in opponents if not o.is_dead and self.spells.is_down(o.champion, "Flash", t)],
        )
        jungle = coach_jungle(snapshot, self.tracker, self.spells, self._enemy_base_time) if role == "JUNGLE" else None
        ctx.jungle = jungle
        wave = advise(snapshot, ctx)

        # Personal danger score
        danger = lane_threat
        danger_reasons: list[str] = []
        if snapshot.active_is_dead or role == "JUNGLE" or not my_lane:
            danger = min(danger, 30) if role == "JUNGLE" else 0
        else:
            if snapshot.current_hp_pct < 45:
                danger += 12
                danger_reasons.append(f"Low HP ({snapshot.current_hp_pct}%)")
            if gold_diff <= -600:
                danger += 8
                danger_reasons.append("Behind in lane")
            if ctx.opponents_dead or ctx.opponents_in_base:
                danger -= 15
        danger = max(0, min(100, danger))
        level = "high" if danger >= 65 else ("medium" if danger >= 40 else "low")
        if jg:
            if jg.is_dead:
                danger_reasons.insert(0, f"{jg.champion} dead ({int(jg.respawn_timer)}s)")
            elif intel.status == "visible":
                danger_reasons.insert(0, f"{jg.champion} visible in {intel.last_seen_label}")
            elif intel.last_seen_time is not None:
                danger_reasons.insert(0, f"{jg.champion} last seen {intel.last_seen_label} {int(t - intel.last_seen_time)}s ago")
            else:
                danger_reasons.insert(0, f"{jg.champion} position unknown")
            if intel.status == "missing":
                danger_reasons.append(f"Not farming for {intel.seconds_since_farm}s")

        markers = [
            MinimapMarker(
                x=round(i.x, 4),
                y=round(i.y, 4),
                radius=round(i.radius, 4),
                region=i.region,
                champion=i.champion,
                is_jungler=bool(jg and i.champion == jg.champion),
                confidence=i.match_score,
            )
            for i in (icons or [])
        ]

        state = CoachState(
            enabled=True,
            ranked_safe=ranked_safe,
            my_lane=my_lane or role,
            danger_level=level,  # type: ignore[arg-type]
            danger_score=danger,
            danger_reasons=danger_reasons[:4],
            wave=wave,
            jungler=intel,
            danger_windows=self.tracker.danger_windows(snapshot, my_lane),
            minimap_markers=markers,
            minimap_tracking=minimap_tracking,
            recall=recall,
            vision=self._vision_tips(snapshot, role, my_lane, my_items, state_windows=self.tracker.danger_windows(snapshot, my_lane)),
            jungle=jungle,
            spells=self.spells.states(snapshot),
        )
        if ranked_safe:
            # Keep passive information only: hide directive wave/danger calls.
            state.wave = state.wave.model_copy(update={"action": "NONE", "headline": "", "reasons": []})

        if ranked_safe:
            triggers: list[TriggerEvent] = []
        elif snapshot.active_is_dead:
            triggers = self._dead_triggers(snapshot, state)
        else:
            triggers = self._build_triggers(snapshot, state, jg_name)
        self._was_dead = snapshot.active_is_dead
        return state, triggers

    # ------------------------------------------------------------------
    def _vision_tips(
        self,
        snapshot: GameStateSnapshot,
        role: str,
        my_lane: str,
        my_items: list[int],
        state_windows: list[Any],
    ) -> list[VisionTip]:
        t = snapshot.game_time
        tips: list[VisionTip] = []
        me = next((p for p in snapshot.players if p.team == snapshot.active_team and p.champion == snapshot.active_champion), None)
        names = " ".join(me.items) if me else ""

        # River ward before a likely gank on your lane
        for w in state_windows:
            if my_lane in w.lanes and w.severity != "low" and -5 <= w.start - t <= 25:
                side = "your river" if my_lane != "MID" else "both river brushes"
                tips.append(VisionTip(key=f"ward_gank_{int(w.start)}", text=f"Ward {side} now: {w.label.lower()} at {int(w.start // 60)}:{int(w.start % 60):02d}.", priority="high"))
                break

        # Objective vision
        for o in snapshot.objectives:
            if o.key in ("dragon", "baron", "herald") and o.seconds_remaining is not None and 45 <= o.seconds_remaining <= 80:
                involved = role in ("JUNGLE", "UTILITY") or (o.key == "dragon" and my_lane in ("BOT", "MID")) or (o.key != "dragon" and my_lane in ("TOP", "MID"))
                if involved:
                    tips.append(VisionTip(key=f"ward_obj_{o.key}_{o.next_spawn_time}", text=f"Ward the {o.name} entrances now ({o.seconds_remaining}s to spawn) so you see them walk in.", priority="medium"))

        # Control ward
        if t >= 300 and CONTROL_WARD not in my_items and snapshot.current_gold >= 75:
            tips.append(VisionTip(key="control_ward", text="You have no Control Ward. Buy one on your next back (75g).", priority="medium" if role in ("JUNGLE", "UTILITY") else "low"))

        # Trinket swaps
        if STEALTH_WARD in my_items:
            if role == "UTILITY" and any(n in names for n in SUPPORT_QUEST_DONE):
                tips.append(VisionTip(key="trinket_oracle_sup", text="Support quest done: swap your trinket to Oracle Lens (sweeper).", priority="high"))
            elif role == "JUNGLE" and (t >= 780 or snapshot.active_level >= 9):
                tips.append(VisionTip(key="trinket_oracle_jg", text="Swap to Oracle Lens so you can sweep before objectives.", priority="medium"))
            elif role == "BOTTOM" and t >= 1200:
                tips.append(VisionTip(key="trinket_farsight", text="Consider Farsight Alteration: scout fog without walking in.", priority="low"))
        return tips

    def _dead_triggers(self, snapshot: GameStateSnapshot, state: CoachState) -> list[TriggerEvent]:
        """While you're dead you're in the shop: one shopping reminder per death."""
        t = snapshot.game_time
        self._commits = {}
        if self._was_dead or snapshot.active_respawn_timer < 6:
            return []
        lines: list[str] = []
        if not state.recall.has_control_ward and snapshot.current_gold >= 75:
            lines.append("buy a Control Ward")
        trinket = next((v for v in state.vision if v.key.startswith("trinket")), None)
        if trinket:
            lines.append("swap your trinket")
        if state.recall.best_buy:
            lines.insert(0, f"buy {state.recall.best_buy}")
        if not lines:
            return []
        return [self._trigger(f"dead_shop_{int(t)}", "tempo", "While you're dead: " + ", ".join(lines) + ".", "You're in the shop.", t)]

    # ------------------------------------------------------------------
    def _build_triggers(self, snapshot: GameStateSnapshot, state: CoachState, jg_name: str) -> list[TriggerEvent]:
        t = snapshot.game_time
        out: list[TriggerEvent] = []
        self._commits = {}
        intel = state.jungler
        my_lane = state.my_lane
        tracker = self.tracker

        # 1. Gank danger escalates to HIGH
        if state.danger_level != "high":
            self._danger_announced = False
        elif not self._danger_announced and t - self._last_danger_call >= DANGER_CALL_GAP:
            if intel.status == "visible":
                line = f"{jg_name} is right next to you in {intel.last_seen_label}. Back off now."
            elif intel.status == "missing":
                line = f"{jg_name} stopped farming. Gank danger {my_lane.lower()}, play safe."
            elif intel.last_seen_time is not None:
                line = f"Gank danger. {jg_name} can reach you now. Back off."
            else:
                line = f"Gank window. {jg_name} could be on you, don't overstep."
            key = f"danger_high_{int(t)}"
            out.append(self._trigger(key, "urgent", line, "; ".join(state.danger_reasons), t, urgent=True))
            self._commits[key] = lambda: (setattr(self, "_danger_announced", True), setattr(self, "_last_danger_call", t))

        # 2. Fresh minimap sighting
        if tracker.new_sighting and tracker.sighting and tracker.sighting.source == "minimap" and t - self._last_spot_call >= SPOT_CALL_GAP:
            self._commits["spot_"] = lambda: setattr(self, "_last_spot_call", t)
            where = region_label(tracker.sighting.region, snapshot.active_team)
            if my_lane in ("TOP", "MID", "BOT"):
                eta = eta_to_lane(tracker.sighting.region, my_lane)
                if eta <= 12:
                    out.append(self._trigger(f"spot_near_{int(t)}", "urgent", f"{jg_name} spotted {where}, close to you. Careful.", f"Can reach {my_lane} in about {int(eta)}s.", t, urgent=True))
                elif eta * 0.65 >= 12:
                    out.append(self._trigger(f"spot_far_{int(t)}", "macro", f"{jg_name} shown {where}. You're safe to push for about {int(eta * 0.65)} seconds.", f"{int(eta)}s walk to {my_lane.lower()} lane.", t))
                else:
                    out.append(self._trigger(f"spot_mid_{int(t)}", "macro", f"{jg_name} shown {where}. Track him, he's {int(eta)} seconds from you.", "Minimap sighting.", t))
            else:
                out.append(self._trigger(f"spot_any_{int(t)}", "macro", f"{jg_name} spotted {where}.", "Minimap sighting.", t))

        # 3. Jungler stops farming (likely ganking/invading)
        recent_urgent = t - self._last_urgent_call < 20
        if intel.status == "missing":
            if self._stall_called_at is None and not recent_urgent and not out:
                self._commits["jg_stall_"] = lambda: setattr(self, "_stall_called_at", t)
                if my_lane == "JUNGLE":
                    line = f"{jg_name} stopped farming. He's ganking or invading, be ready to counter-gank."
                else:
                    line = f"{jg_name} hasn't farmed in {intel.seconds_since_farm} seconds. Likely ganking, ward and play safe."
                out.append(self._trigger(f"jg_stall_{int(t)}", "urgent", line, "Enemy jungler CS has not moved.", t, urgent=True))
        elif intel.status in ("farming", "dead", "in_base"):
            self._stall_called_at = None

        # 4. Enemy jungler just recalled
        if tracker.just_based and my_lane in ("TOP", "MID", "BOT"):
            out.append(self._trigger(f"jg_based_{int(t)}", "macro", f"{jg_name} just recalled. Free window to push for about 30 seconds.", "Enemy jungler bought items, so he is in base.", t))

        # 5. Early gank windows (once each)
        for w in state.danger_windows:
            key = f"window_{w.label}_{int(w.start)}"
            if w.label.startswith(("Level 3", "Full clear")) and w.start <= t <= w.start + 8 and key not in self._fired:
                self._commits[key] = lambda key=key: self._fired.add(key)
                if (my_lane in w.lanes or not my_lane) and not recent_urgent and not out and t - self._last_ward_voice > 25:
                    out.append(self._trigger(key, "urgent" if w.severity == "high" else "tempo", f"{w.label}. Watch your river until {int(w.end // 60)}:{int(w.end % 60):02d}.", "Standard jungle clear timing.", t, urgent=w.severity == "high"))

        # 6. Wave management call when the recommended action changes (with hysteresis)
        action = state.wave.action
        if my_lane == "JUNGLE" and state.wave.headline.startswith("Gank "):
            action = ""  # the dedicated gank call covers this
        if action not in ("NONE", "") and state.wave.headline:
            if action == self._pending_action:
                self._pending_ticks += 1
            else:
                self._pending_action = action
                self._pending_ticks = 1
            urgent_change = action in ("CRASH_RECALL", "ROTATE") or (action == "PUSH" and "Shove the wave and hit" in state.wave.headline)
            stable = self._pending_ticks >= (1 if urgent_change else 2)
            if stable and action != self._last_wave_action and t - self._last_wave_call >= WAVE_CALL_MIN_GAP:
                self._commits["wave_"] = lambda: (setattr(self, "_last_wave_action", action), setattr(self, "_last_wave_call", t))
                reason = state.wave.reasons[0] if state.wave.reasons else ""
                out.append(self._trigger(f"wave_{action}_{int(t)}", "tempo", f"{state.wave.headline}.", reason, t))
        self._extra_triggers(snapshot, state, out)
        return out

    def _extra_triggers(self, snapshot: GameStateSnapshot, state: CoachState, out: list[TriggerEvent]) -> None:
        t = snapshot.game_time

        # Enemy summoner spells coming back up (from your manual marks)
        for champ, spell in self.spells.newly_up(t):
            out.append(self._trigger(f"spell_up_{champ}_{spell}_{int(t)}", "macro", f"{champ} {spell} is back up.", "Timer from your mark.", t))

        # Jungler: best gank target
        jc = state.jungle
        if jc and jc.gank_targets:
            best = jc.gank_targets[0]
            if best.verdict == "GANK" and (best.lane != self._last_gank_lane or t - self._last_gank_call >= 90) and t - self._last_gank_call >= 25:
                why = f" {best.reasons[0]}." if best.reasons else ""
                key = f"gank_call_{best.lane}_{int(t)}"
                out.append(self._trigger(key, "macro", f"Gank {best.lane.lower()} now.{why}", "; ".join(best.reasons), t))
                self._commits[key] = lambda lane=best.lane: (setattr(self, "_last_gank_lane", lane), setattr(self, "_last_gank_call", t))

        # Vision reminders (each once)
        in_base = t - self._my_base_time < 10
        for tip in state.vision:
            if tip.key in self._fired:
                continue
            speak = (
                (tip.key.startswith("ward_gank") and t - self._last_ward_voice >= 90 and "likely near" not in tip.text)
                or (tip.key.startswith("ward_obj") and state.my_lane in ("JUNGLE", "BOT") and snapshot.active_position.upper() in ("JUNGLE", "UTILITY"))
                or (tip.key.startswith("trinket") and in_base and tip.priority != "low")
            )
            if speak:
                key = f"vision_{tip.key}"
                out.append(self._trigger(key, "tempo", tip.text, "Vision reminder.", t))
                if tip.key.startswith("ward_gank"):
                    self._commits[key] = lambda k=tip.key: (self._fired.add(k), setattr(self, "_last_ward_voice", t))
                else:
                    self._commits[key] = lambda k=tip.key: self._fired.add(k)

        # Recall: sitting on a completed item
        if state.recall.verdict == "OVERSTAYING" and "overstay" not in self._fired:
            out.append(self._trigger("overstay_call", "tempo", state.recall.headline + ".", "; ".join(state.recall.reasons), t))
            self._commits["overstay_call"] = lambda: self._fired.add("overstay")
        elif state.recall.verdict != "OVERSTAYING":
            self._fired.discard("overstay")

    def confirm(self, spoken: list[TriggerEvent]) -> None:
        """Commit cooldown state only for proactive calls that were actually voiced."""
        for trig in spoken:
            if trig.urgent:
                self._last_urgent_call = trig.game_time
            for prefix, commit in self._commits.items():
                if trig.event_key.startswith(prefix) or trig.event_key == prefix:
                    commit()
        self._commits = {}

    @staticmethod
    def _trigger(key: str, category: str, spoken: str, reason: str, t: float, urgent: bool = False) -> TriggerEvent:
        return TriggerEvent(
            event_key=key,
            category=category,  # type: ignore[arg-type]
            summary=f"PROACTIVE: {spoken} ({reason})" if reason else f"PROACTIVE: {spoken}",
            game_time=t,
            urgent=urgent,
            spoken=spoken,
            reason=reason,
            skip_ai=True,
        )
