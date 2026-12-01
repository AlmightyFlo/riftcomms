"""Enemy summoner spell timers from MANUAL marks (click a chip or say "mid flash").

The Live Client Data API does not expose enemy cooldowns, so nothing is read from
the game: you tell RiftComms when you saw a spell used and it times the cooldown.

NOTE: Riot's third-party policy explicitly bans enemy summoner cooldown tracking.
Using this in ranked risks your account (the user chose to accept that).
"""

from __future__ import annotations

import re

from backend.models import EnemySpellState, GameStateSnapshot, PlayerSnapshot

BASE_COOLDOWNS = {
    "Flash": 300,
    "Teleport": 330,
    "Unleashed Teleport": 330,
    "Ignite": 180,
    "Exhaust": 240,
    "Heal": 240,
    "Barrier": 180,
    "Cleanse": 240,
    "Ghost": 240,
}
LUCIDITY_HASTE = 10  # Ionian Boots of Lucidity summoner spell haste

ROLE_ALIASES = {
    "top": "TOP", "jungle": "JUNGLE", "jungler": "JUNGLE", "jg": "JUNGLE", "jgl": "JUNGLE",
    "mid": "MIDDLE", "middle": "MIDDLE", "adc": "BOTTOM", "bot": "BOTTOM", "ad": "BOTTOM",
    "marksman": "BOTTOM", "support": "UTILITY", "supp": "UTILITY", "sup": "UTILITY",
}
SPELL_ALIASES = {
    "flash": "Flash", "flashed": "Flash", "tp": "Teleport", "teleport": "Teleport",
    "ignite": "Ignite", "ign": "Ignite", "exhaust": "Exhaust", "exh": "Exhaust",
    "heal": "Heal", "barrier": "Barrier", "cleanse": "Cleanse", "ghost": "Ghost",
}
MARK_RE = re.compile(r"^\s*(?:enemy\s+)?([a-z' .&]+?)\s+(?:no\s+|used\s+|burned\s+|burnt\s+)?([a-z]+)\s*(?:down|used|gone)?[.!]?\s*$")


def cooldown_for(spell: str, player: PlayerSnapshot | None) -> float:
    base = BASE_COOLDOWNS.get(spell, 300)
    haste = LUCIDITY_HASTE if player and any("Lucidity" in i for i in player.items) else 0
    return base * 100.0 / (100.0 + haste)


class SpellTracker:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.ready_at: dict[tuple[str, str], float] = {}
        self._announced_up: set[tuple[str, str, int]] = set()

    def parse_command(self, text: str, snapshot: GameStateSnapshot) -> tuple[PlayerSnapshot, str] | None:
        """Turns 'mid flash' / 'syndra flash' / 'adc no flash' into (enemy, spell)."""
        m = MARK_RE.match(text.lower())
        if not m:
            return None
        who, spell_word = m.group(1).strip(), m.group(2)
        spell = SPELL_ALIASES.get(spell_word)
        if not spell:
            return None
        enemies = [p for p in snapshot.players if p.team != snapshot.active_team]
        target: PlayerSnapshot | None = None
        if who in ROLE_ALIASES:
            target = next((e for e in enemies if e.position.upper() == ROLE_ALIASES[who]), None)
        if target is None:
            norm = re.sub(r"[^a-z]", "", who)
            target = next((e for e in enemies if re.sub(r"[^a-z]", "", e.champion.lower()).startswith(norm)), None)
        if target is None:
            return None
        if spell == "Teleport" and any("Unleashed" in s for s in target.summoner_spells):
            spell = "Unleashed Teleport"
        return target, spell

    def mark(self, snapshot: GameStateSnapshot, champion: str, spell: str) -> EnemySpellState | None:
        enemy = next((p for p in snapshot.players if p.team != snapshot.active_team and p.champion == champion), None)
        if enemy is None:
            return None
        key = (champion, spell)
        if key in self.ready_at and self.ready_at[key] > snapshot.game_time:
            # Second click on a spell that's already down: treat as "it's back up / mis-click"
            del self.ready_at[key]
            return EnemySpellState(champion=champion, position=enemy.position, spell=spell, up=True)
        ready = snapshot.game_time + cooldown_for(spell, enemy)
        self.ready_at[key] = ready
        return EnemySpellState(
            champion=champion,
            position=enemy.position,
            spell=spell,
            ready_at=ready,
            seconds_left=int(ready - snapshot.game_time),
            up=False,
        )

    def is_down(self, champion: str, spell: str, t: float) -> bool:
        r = self.ready_at.get((champion, spell))
        return r is not None and r > t

    def states(self, snapshot: GameStateSnapshot) -> list[EnemySpellState]:
        t = snapshot.game_time
        out: list[EnemySpellState] = []
        for e in snapshot.players:
            if e.team == snapshot.active_team:
                continue
            for spell in e.summoner_spells:
                if spell == "Smite" or spell not in BASE_COOLDOWNS:
                    continue
                r = self.ready_at.get((e.champion, spell))
                down = r is not None and r > t
                out.append(
                    EnemySpellState(
                        champion=e.champion,
                        position=e.position,
                        spell=spell,
                        ready_at=r if down else None,
                        seconds_left=int(r - t) if down and r else 0,
                        up=not down,
                    )
                )
        return out

    def newly_up(self, t: float) -> list[tuple[str, str]]:
        """Spells whose timer just finished (each reported once)."""
        out: list[tuple[str, str]] = []
        for (champ, spell), r in list(self.ready_at.items()):
            if r <= t:
                tag = (champ, spell, int(r))
                if tag not in self._announced_up and t - r < 20:
                    self._announced_up.add(tag)
                    out.append((champ, spell))
                del self.ready_at[(champ, spell)]
        return out
