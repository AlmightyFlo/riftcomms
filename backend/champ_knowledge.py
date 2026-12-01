"""Small built-in champion knowledge used when no AI key is set (and as AI context)."""

from __future__ import annotations

# Junglers who look for early (level 2-3) ganks vs. ones who full clear and scale.
EARLY_GANKERS = {
    "Lee Sin", "Elise", "Xin Zhao", "Jarvan IV", "Rek'Sai", "Nidalee", "Rengar", "Kha'Zix",
    "Pantheon", "Wukong", "Vi", "Briar", "Naafiri", "Sejuani", "Rammus", "Warwick", "Nocturne",
    "Zac", "Ivern", "Skarner", "Volibear", "Poppy", "Talon", "Qiyana", "Taliyah",
}
FARMING_JUNGLERS = {
    "Karthus", "Shyvana", "Master Yi", "Bel'Veth", "Lillia", "Kayn", "Fiddlesticks", "Udyr",
    "Diana", "Graves", "Kindred", "Viego", "Hecarim", "Nunu & Willump", "Ekko", "Gragas",
    "Evelynn", "Zyra", "Brand", "Morgana", "Amumu", "Maokai", "Trundle", "Mordekaiser",
}
LEVEL6_GANKERS = {
    "Evelynn", "Nocturne", "Shaco", "Kayn", "Fiddlesticks", "Diana", "Hecarim", "Amumu",
    "Jarvan IV", "Vi", "Rengar", "Kha'Zix", "Pantheon", "Karthus", "Nunu & Willump",
}
INVISIBLE_JUNGLERS = {"Evelynn", "Shaco", "Rengar", "Kha'Zix", "Twitch", "Talon", "Wukong"}

# Laners that are dangerous at level 2/3 or level 6
STRONG_EARLY_LANERS = {
    "Darius", "Renekton", "Pantheon", "Draven", "Lucian", "Kalista", "Samira", "Tristana",
    "Leona", "Nautilus", "Blitzcrank", "Pyke", "Riven", "Irelia", "Jayce", "Kled", "Sett",
    "Olaf", "Lee Sin", "Talon", "Qiyana", "Zed", "LeBlanc", "Syndra", "Caitlyn", "Draven",
}
LEVEL6_ALLIN = {
    "Ahri", "Zed", "Talon", "Katarina", "Fizz", "Syndra", "Veigar", "Annie", "Malphite",
    "Nautilus", "Leona", "Samira", "Kennen", "Diana", "Akali", "Yasuo", "Yone", "Riven",
    "Darius", "Volibear", "Ekko", "Kassadin", "LeBlanc", "Sylas", "Vex", "Brand", "Hwei",
}
SCALING = {
    "Kayle", "Kassadin", "Veigar", "Nasus", "Jinx", "Vayne", "Kog'Maw", "Smolder", "Aurelion Sol",
    "Azir", "Ryze", "Vladimir", "Twitch", "Senna", "Gangplank", "Cassiopeia", "Bel'Veth",
}


def jungler_profile(champ: str) -> list[str]:
    lines: list[str] = []
    if champ in EARLY_GANKERS:
        lines.append(f"{champ} wants early ganks: expect a level 2-3 gank around 2:15-3:00 on the side he starts.")
    elif champ in FARMING_JUNGLERS:
        lines.append(f"{champ} usually full clears first: first gank or scuttle around 3:15-3:45.")
    else:
        lines.append(f"{champ}: standard clear, respect a gank from about 2:45.")
    if champ in LEVEL6_GANKERS:
        lines.append(f"{champ} gets a big gank threat at level 6. Ward deeper once he's 6.")
    if champ in INVISIBLE_JUNGLERS:
        lines.append(f"{champ} can approach unseen. Control Wards and sweepers matter.")
    return lines


def laner_spikes(champ: str) -> list[str]:
    lines: list[str] = []
    if champ in STRONG_EARLY_LANERS:
        lines.append(f"{champ} is strong at levels 1-3: don't trade into their level 2 first.")
    if champ in LEVEL6_ALLIN:
        lines.append(f"{champ} has a kill threat at level 6: back off when they hit 6 before you.")
    if champ in SCALING:
        lines.append(f"{champ} scales: punish early, trade before their first item.")
    if not lines:
        lines.append(f"{champ}: main spikes are level 6 and their first completed item.")
    return lines
