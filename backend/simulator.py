from __future__ import annotations

import time
from typing import Any


class MatchSimulator:
    """Generates authentic Riot Live Client Data API payloads over time.

    Lets you test macro triggers, objective countdowns, Gemini shotcalling, and
    voice Q&A end-to-end without launching a live League of Legends match.
    """

    def __init__(self, start_game_time: float = 245.0, speed: float = 6.0) -> None:
        self.speed = speed
        self._start_game_time = start_game_time
        self._base_wall_time = time.monotonic()
        self._accumulated_game_time = start_game_time
        self._running = True

    def reset(self, start_game_time: float = 245.0) -> None:
        self._start_game_time = start_game_time
        self._accumulated_game_time = start_game_time
        self._base_wall_time = time.monotonic()

    def set_speed(self, speed: float) -> None:
        self._accumulated_game_time = self.current_game_time()
        self._base_wall_time = time.monotonic()
        self.speed = max(1.0, min(30.0, speed))

    def jump_to(self, game_time: float) -> None:
        self._accumulated_game_time = max(0.0, game_time)
        self._base_wall_time = time.monotonic()

    def current_game_time(self) -> float:
        elapsed = time.monotonic() - self._base_wall_time
        return self._accumulated_game_time + elapsed * self.speed

    # Scripted enemy-jungler (Viego) minimap sightings for demoing the jungle tracker:
    # (start, end, region, confidence)
    JUNGLER_SIGHTINGS = [
        (98.0, 112.0, "red_bot_jungle", 0.95),   # starts botside -> lvl3 gank bot, full clear ends top
        (290.0, 300.0, "top_river", 0.95),
        (560.0, 572.0, "bot_river", 0.95),
        (700.0, 708.0, "red_top_jungle", 0.6),
        (1000.0, 1010.0, "blue_bot_jungle", 0.95),
    ]

    def get_jungler_sighting(self) -> tuple[str, float] | None:
        t = self.current_game_time()
        for start, end, region, conf in self.JUNGLER_SIGHTINGS:
            if start <= t <= end:
                return region, conf
        return None

    @staticmethod
    def _jungler_cs(t: float) -> int:
        """Enemy jungler CS with realistic stalls while he walks to gank (CS stops rising)."""
        stalls = [(145.0, 175.0), (300.0, 335.0), (528.0, 575.0), (870.0, 905.0)]
        frozen = 0.0
        for a, b in stalls:
            if t >= b:
                frozen += b - a
            elif t > a:
                frozen += t - a
        active = max(0.0, t - 90.0 - frozen)
        return int(active * 0.13)

    def get_payload(self) -> dict[str, Any]:
        t = self.current_game_time()

        # Simulate realistic progression across early -> mid -> late macro moments
        level = min(18, max(4, int(t // 80) + 2))
        enemy_jg_dead = 335 <= t <= 362 or 810 <= t <= 845 or 1215 <= t <= 1255
        enemy_jg_respawn = (
            max(0.0, 362 - t)
            if 335 <= t <= 362
            else max(0.0, 845 - t)
            if 810 <= t <= 845
            else max(0.0, 1255 - t)
            if 1215 <= t <= 1255
            else 0.0
        )

        # Gold accumulates until simulated recalls at 420s, 720s, 1020s
        recall_cycle = t % 280
        unspent_gold = int(320 + recall_cycle * 6.2)

        ally_items: list[dict[str, Any]] = [
            {"itemID": 1056, "displayName": "Doran's Ring", "price": 400, "count": 1, "slot": 0},
            {"itemID": 3020, "displayName": "Sorcerer's Shoes", "price": 1100, "count": 1, "slot": 1},
        ]
        if t >= 460:
            ally_items.append(
                {"itemID": 6655, "displayName": "Luden's Companion", "price": 2850, "count": 1, "slot": 2}
            )
        if t >= 960:
            ally_items.append(
                {"itemID": 4645, "displayName": "Shadowflame", "price": 3200, "count": 1, "slot": 3}
            )

        enemy_adc_items: list[dict[str, Any]] = [
            {"itemID": 1055, "displayName": "Doran's Blade", "price": 450, "count": 1, "slot": 0},
            {"itemID": 3006, "displayName": "Berserker's Greaves", "price": 1100, "count": 1, "slot": 1},
        ]
        if t >= 520:
            enemy_adc_items.append(
                {"itemID": 6672, "displayName": "Kraken Slayer", "price": 3100, "count": 1, "slot": 2}
            )
        if t >= 920:
            enemy_adc_items.append(
                {"itemID": 3031, "displayName": "Infinity Edge", "price": 3400, "count": 1, "slot": 3}
            )

        events: list[dict[str, Any]] = [
            {"EventID": 0, "EventName": "GameStart", "EventTime": 0.0},
            {"EventID": 1, "EventName": "MinionsSpawning", "EventTime": 65.0},
        ]

        if t >= 335:
            events.append(
                {
                    "EventID": 2,
                    "EventName": "ChampionKill",
                    "EventTime": 335.0,
                    "KillerName": "Summoner#EUW",
                    "VictimName": "ViegoMain#EUW",
                    "Assisters": ["LeeSinPro#EUW"],
                }
            )
        if t >= 385:
            events.append(
                {
                    "EventID": 3,
                    "EventName": "DragonKill",
                    "EventTime": 385.0,
                    "DragonType": "Fire",
                    "Stolen": "False",
                    "KillerName": "LeeSinPro#EUW",
                }
            )
        if t >= 490:
            events.append(
                {
                    "EventID": 4,
                    "EventName": "HordeKill",
                    "EventTime": 490.0,
                    "KillerName": "LeeSinPro#EUW",
                }
            )
        if t >= 735:
            events.append(
                {
                    "EventID": 5,
                    "EventName": "TurretKilled",
                    "EventTime": 735.0,
                    "TurretKilled": "Turret_T2_R_03_A",
                    "KillerName": "JinxCarry#EUW",
                }
            )
        if t >= 760:
            events.append(
                {
                    "EventID": 6,
                    "EventName": "DragonKill",
                    "EventTime": 760.0,
                    "DragonType": "Earth",
                    "Stolen": "False",
                    "KillerName": "ViegoMain#EUW",
                }
            )
        if t >= 810:
            events.append(
                {
                    "EventID": 7,
                    "EventName": "ChampionKill",
                    "EventTime": 810.0,
                    "KillerName": "Summoner#EUW",
                    "VictimName": "ViegoMain#EUW",
                    "Assisters": ["ThreshHook#EUW"],
                }
            )
        if t >= 940:
            events.append(
                {
                    "EventID": 8,
                    "EventName": "HeraldKill",
                    "EventTime": 940.0,
                    "Stolen": "False",
                    "KillerName": "LeeSinPro#EUW",
                }
            )
        if t >= 1110:
            events.append(
                {
                    "EventID": 9,
                    "EventName": "DragonKill",
                    "EventTime": 1110.0,
                    "DragonType": "Air",
                    "Stolen": "False",
                    "KillerName": "LeeSinPro#EUW",
                }
            )
        if t >= 600:
            events.append(
                {
                    "EventID": 11,
                    "EventName": "ChampionKill",
                    "EventTime": 600.0,
                    "KillerName": "ViegoMain#EUW",
                    "VictimName": "CamilleTop#EUW",
                    "Assisters": ["JaxSplit#EUW"],
                }
            )
        if t >= 1215:
            events.append(
                {
                    "EventID": 10,
                    "EventName": "ChampionKill",
                    "EventTime": 1215.0,
                    "KillerName": "JinxCarry#EUW",
                    "VictimName": "ViegoMain#EUW",
                    "Assisters": ["Summoner#EUW"],
                }
            )

        cs_active = int(t * 0.135)
        all_players = [
            {
                "riotId": "CamilleTop#EUW",
                "summonerName": "CamilleTop#EUW",
                "championName": "Camille",
                "team": "ORDER",
                "position": "TOP",
                "level": level,
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 2 if t > 600 else 1, "deaths": 1, "assists": 2, "creepScore": int(t * 0.12), "wardScore": round(t / 45, 1)},
                "items": [{"itemID": 3078, "displayName": "Trinity Force", "price": 3333, "count": 1, "slot": 0}] if t >= 620 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Teleport"}},
            },
            {
                "riotId": "LeeSinPro#EUW",
                "summonerName": "LeeSinPro#EUW",
                "championName": "Lee Sin",
                "team": "ORDER",
                "position": "JUNGLE",
                "level": max(4, level - 1),
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 3 if t > 700 else 1, "deaths": 1, "assists": 4, "creepScore": int(t * 0.10), "wardScore": round(t / 35, 1)},
                "items": [{"itemID": 6692, "displayName": "Eclipse", "price": 2900, "count": 1, "slot": 0}] if t >= 550 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Smite"}},
            },
            {
                "riotId": "Summoner#EUW",
                "summonerName": "Summoner#EUW",
                "championName": "Ahri",
                "team": "ORDER",
                "position": "MIDDLE",
                "level": level,
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 4 if t > 810 else (2 if t > 335 else 1), "deaths": 1, "assists": 3, "creepScore": cs_active, "wardScore": round(t / 40, 1)},
                "items": ally_items,
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Teleport"}},
            },
            {
                "riotId": "JinxCarry#EUW",
                "summonerName": "JinxCarry#EUW",
                "championName": "Jinx",
                "team": "ORDER",
                "position": "BOTTOM",
                "level": max(4, level - 1),
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 3 if t > 735 else 1, "deaths": 2, "assists": 3, "creepScore": int(t * 0.13), "wardScore": round(t / 55, 1)},
                "items": [{"itemID": 3032, "displayName": "Yun Tal Wildarrows", "price": 3000, "count": 1, "slot": 0}] if t >= 580 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Barrier"}},
            },
            {
                "riotId": "ThreshHook#EUW",
                "summonerName": "ThreshHook#EUW",
                "championName": "Thresh",
                "team": "ORDER",
                "position": "UTILITY",
                "level": max(3, level - 2),
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 0, "deaths": 2, "assists": 7, "creepScore": 24, "wardScore": round(t / 22, 1)},
                "items": [{"itemID": 3190, "displayName": "Locket of the Iron Solari", "price": 2200, "count": 1, "slot": 0}] if t >= 660 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Ignite"}},
            },
            {
                "riotId": "JaxSplit#EUW",
                "summonerName": "JaxSplit#EUW",
                "championName": "Jax",
                "team": "CHAOS",
                "position": "TOP",
                "level": level,
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 2, "deaths": 2, "assists": 1, "creepScore": int(t * 0.125), "wardScore": round(t / 50, 1)},
                "items": [{"itemID": 3078, "displayName": "Trinity Force", "price": 3333, "count": 1, "slot": 0}] if t >= 640 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Teleport"}},
            },
            {
                "riotId": "ViegoMain#EUW",
                "summonerName": "ViegoMain#EUW",
                "championName": "Viego",
                "team": "CHAOS",
                "position": "JUNGLE",
                "level": max(4, level - 1),
                "isDead": enemy_jg_dead,
                "respawnTimer": round(enemy_jg_respawn, 1),
                "scores": {"kills": 3 if t > 600 else 2, "deaths": 4 if t > 1215 else (3 if t > 810 else 2), "assists": 2, "creepScore": self._jungler_cs(t), "wardScore": round(t / 40, 1)},
                "items": [{"itemID": 6672, "displayName": "Kraken Slayer", "price": 3100, "count": 1, "slot": 0}] if t >= 590 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Smite"}},
            },
            {
                "riotId": "SyndraMid#EUW",
                "summonerName": "SyndraMid#EUW",
                "championName": "Syndra",
                "team": "CHAOS",
                "position": "MIDDLE",
                "level": level,
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 2, "deaths": 2, "assists": 2, "creepScore": int(t * 0.125), "wardScore": round(t / 45, 1)},
                "items": [{"itemID": 6655, "displayName": "Luden's Companion", "price": 2850, "count": 1, "slot": 0}] if t >= 540 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Teleport"}},
            },
            {
                "riotId": "KaisaBot#EUW",
                "summonerName": "KaisaBot#EUW",
                "championName": "Kai'Sa",
                "team": "CHAOS",
                "position": "BOTTOM",
                "level": max(4, level - 1),
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 4 if t > 900 else 2, "deaths": 2, "assists": 2, "creepScore": int(t * 0.135), "wardScore": round(t / 52, 1)},
                "items": enemy_adc_items,
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Barrier"}},
            },
            {
                "riotId": "NautSup#EUW",
                "summonerName": "NautSup#EUW",
                "championName": "Nautilus",
                "team": "CHAOS",
                "position": "UTILITY",
                "level": max(3, level - 2),
                "isDead": False,
                "respawnTimer": 0.0,
                "scores": {"kills": 0, "deaths": 3, "assists": 5, "creepScore": 21, "wardScore": round(t / 24, 1)},
                "items": [{"itemID": 3190, "displayName": "Locket of the Iron Solari", "price": 2200, "count": 1, "slot": 0}] if t >= 700 else [],
                "summonerSpells": {"summonerSpellOne": {"displayName": "Flash"}, "summonerSpellTwo": {"displayName": "Ignite"}},
            },
        ]

        return {
            "activePlayer": {
                "riotId": "Summoner#EUW",
                "summonerName": "Summoner#EUW",
                "level": level,
                "currentGold": float(unspent_gold),
                "championStats": {
                    "currentHealth": 1120.0,
                    "maxHealth": 1480.0,
                    "resourceValue": 640.0,
                    "resourceMax": 920.0,
                },
            },
            "allPlayers": all_players,
            "events": {"Events": events},
            "gameData": {
                "gameMode": "CLASSIC",
                "gameTime": round(t, 2),
                "mapName": "Map11",
                "mapNumber": 11,
            },
        }
