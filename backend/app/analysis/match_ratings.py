"""Note FootIQ d'un match, sur 10.

Chaque performance d'un joueur est comparée aux autres performances au même poste :
1. stats du match ramenées à 90 minutes (les pourcentages restent tels quels), stats
   défensives ajustées à la possession adverse de ce match ;
2. centile de chaque stat clé face à toutes les performances de la saison au même poste
   (le poste occupé ce match-là) et au même niveau de ligue ;
3. moyenne pondérée des centiles avec les poids des stats clés du poste (KEY_STATS) ;
4. écart à la moyenne du poste converti sur 10 : 6,5 = match moyen. Une entrée courte pèse
   moins (l'écart est réduit selon le temps de jeu) et on ne note pas sous 30 minutes ;
5. bonus pour ce qui décide d'un match, à tous les postes : +0,8 par but, +0,5 par passe
   décisive ; au-delà de 8, la note progresse de moins en moins (10 = exceptionnel).

La note de match du fournisseur n'existe plus (PitchAPI l'a retirée le 21/12/2026).
"""

import bisect
import logging
import math
import time
from collections import defaultdict

from sqlalchemy import text

from app.analysis.catalog import (
    KEY_STATS,
    LOWER_IS_BETTER,
    PLAYER_THEMES,
    POSSESSION_ADJUSTED,
)
from app.config import DOMESTIC_LEAGUES

logger = logging.getLogger(__name__)

MIN_MINUTES = 30.0
AVERAGE = 6.5  # note d'un match dans la moyenne du poste
SPREAD = 0.9  # points de note par écart type
FLOOR, CEILING = 3.0, 10.0
GOAL_BONUS = 0.8
ASSIST_BONUS = 0.5

# Rôle tenu dans un match (positions.get_lineup_positions) -> groupe de comparaison
STARTER_GROUPS = {
    "Gardien": "Gardien",
    "Défenseur central": "Défenseur central",
    "Défenseur latéral": "Latéral",
    "Piston": "Latéral",
    "Milieu": "Milieu central",
    "Milieu latéral": "Ailier",
    "Milieu offensif": "Milieu offensif",
    "Ailier": "Ailier",
    "Avant-centre": "Avant-centre",
    "Défenseur": "Défenseur",
    "Attaquant": "Attaquant",
}
# Remplaçant : seul son grand poste est connu
SUB_LABELS = {"Gardien": "gardien", "Défenseur": "défense", "Milieu": "milieu",
              "Attaquant": "attaque"}
# Grand poste de chaque groupe (un remplaçant n'a que son grand poste)
GROUP_CATEGORY = {
    "Gardien": "Gardien", "Défenseur central": "Défenseur", "Latéral": "Défenseur",
    "Milieu central": "Milieu", "Milieu offensif": "Milieu", "Ailier": "Attaquant",
    "Avant-centre": "Attaquant", "Défenseur": "Défenseur", "Milieu": "Milieu",
    "Attaquant": "Attaquant",
}

_SOURCES = {d.key: d.source for _, defs in PLAYER_THEMES.values() for d in defs}
KEYS = sorted({k for weights in KEY_STATS.values() for k, _ in weights} | {"goals", "assists"})


def _soft_top(raw: float) -> float:
    """Au-delà de 8, chaque point compte de moins en moins : 9 -> 8,8 ; 10 -> 9,3 ;
    11 -> 9,6. Un 10 reste exceptionnel."""
    return raw if raw <= 8 else 8 + 2 * (1 - math.exp(-(raw - 8) / 2))


def match_group(role: tuple | None, main_group: str | None) -> str | None:
    """Groupe de comparaison pour un match : le rôle de titulaire ; pour un remplaçant, son
    poste habituel s'il est du même grand poste, sinon le grand poste du jour."""
    if role is None:
        return main_group
    label, started = role[0], role[1]
    if started:
        return STARTER_GROUPS.get(label, main_group)
    if main_group and GROUP_CATEGORY.get(main_group) == label:
        return main_group
    return label if label in KEY_STATS else main_group


def _pick(rows) -> dict[tuple[str, str], dict[str, tuple[float, str]]]:
    """Valeur de chaque stat clé par (match, joueur), prise dans le même groupe que la saison
    (catalog.curate) : le groupe d'origine indiqué, sinon le premier groupe non avancé."""
    best: dict[tuple[str, str, str], tuple[int, float, str]] = {}
    for match_id, player_id, group_key, stat_key, value, aggregation, order_key in rows:
        source = _SOURCES.get(stat_key)
        if source:
            if group_key != source:
                continue
        elif group_key.startswith("advanced_") or group_key == "match_events":
            continue
        k = (match_id, player_id, stat_key)
        rank = order_key or 0
        if k not in best or rank < best[k][0]:
            best[k] = (rank, value, aggregation)
    out: dict[tuple[str, str], dict[str, tuple[float, str]]] = defaultdict(dict)
    for (match_id, player_id, stat_key), (_, value, aggregation) in best.items():
        out[(match_id, player_id)][stat_key] = (value, aggregation)
    return out


def compute(session, season: str, main_groups: dict[str, str | None]) -> dict[tuple[str, str], dict]:
    """(match_id, player_id) -> {"rating", "group", "position"} : note de chaque match de
    championnat d'au moins 30 minutes (sinon None) et poste tenu d'après la composition.
    `main_groups` : poste habituel de chaque joueur."""
    from app.positions import get_lineup_positions

    started = time.time()
    leagues = list(DOMESTIC_LEAGUES)
    roles: dict[tuple[str, str], tuple[str, bool, str]] = {}
    get_lineup_positions(session, leagues, season, roles)

    appearances = session.execute(text(
        "select match_id, league_key, player_id, team_id, appearance_minutes "
        "from analytics.stg_player_match_rows where season = :season and has_activity "
        "and league_key = any(:leagues) and appearance_minutes >= :min"),
        {"season": season, "leagues": leagues, "min": MIN_MINUTES}).all()
    values = _pick(session.execute(text(
        "select match_id, player_id, group_key, stat_key, value, aggregation, order_key "
        "from analytics.stg_player_stat_values where season = :season "
        "and league_key = any(:leagues) and stat_key = any(:keys) and value is not null"),
        {"season": season, "leagues": leagues, "keys": KEYS}).all())
    possession = {(m, t): v for m, t, v in session.execute(text(
        "select match_id, team_id, value from analytics.stg_team_stat_values "
        "where season = :season and stat_key = 'possession_pct' "
        "and group_key = 'team_advanced_territory'"), {"season": season}).all()}

    # Une stat absente vaut 0 (aucun but : 0) si le match la fournit pour quelqu'un ;
    # un pourcentage absent ne vaut rien.
    offered: dict[str, set[str]] = defaultdict(set)
    for (match_id, _), stats in values.items():
        offered[match_id].update(stats)

    perfs = []  # (clé, niveau, groupe, minutes, {stat: valeur}, bonus)
    for match_id, league_key, player_id, team_id, minutes in appearances:
        group = match_group(roles.get((match_id, player_id)), main_groups.get(player_id))
        weights = KEY_STATS.get(group or "")
        if not weights:
            continue
        stats = values.get((match_id, player_id), {})
        own = possession.get((match_id, team_id))
        factor = 50 / (100 - own) if own and 20 <= own <= 80 else 1.0
        row = {}
        for key, _ in weights:
            value, aggregation = stats.get(key, (None, None))
            if value is None:
                if key not in offered[match_id] or key in ("pass_accuracy", "distribution_accuracy"):
                    continue
                value, aggregation = 0.0, "sum"
            if aggregation != "average":
                value = value * 90 / minutes
            if key in POSSESSION_ADJUSTED:
                value *= factor
            row[key] = value
        if row:
            tier = DOMESTIC_LEAGUES[league_key]["tier"]
            goals = stats.get("goals", (0.0, None))[0] or 0.0
            assists = stats.get("assists", (0.0, None))[0] or 0.0
            bonus = GOAL_BONUS * goals + ASSIST_BONUS * assists
            perfs.append(((match_id, player_id), tier, group, minutes, row, bonus))

    # centiles au sein du poste du jour et du niveau
    pools: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, (_, tier, group, _, _, _) in enumerate(perfs):
        pools[(tier, group)].append(i)
    out: dict[tuple[str, str], dict] = {}
    for (tier, group), members in pools.items():
        weights = KEY_STATS[group]
        ordered = {key: sorted(perfs[i][4][key] for i in members if key in perfs[i][4])
                   for key, _ in weights}
        scores = {}
        for i in members:
            total = weight = 0.0
            for key, w in weights:
                v = perfs[i][4].get(key)
                ref = ordered[key]
                if v is None or not ref:
                    continue
                below = bisect.bisect_left(ref, v)
                pct = (below + (bisect.bisect_right(ref, v) - below) / 2) / len(ref) * 100
                total += (100 - pct if key in LOWER_IS_BETTER else pct) * w
                weight += w
            if weight:
                scores[i] = total / weight
        if len(scores) < 20:  # trop peu de matchs à ce poste pour situer une performance
            continue
        mean = sum(scores.values()) / len(scores)
        sd = math.sqrt(sum((s - mean) ** 2 for s in scores.values()) / len(scores)) or 1.0
        for i, score in scores.items():
            key, _, _, minutes, _, bonus = perfs[i]
            z = (score - mean) / sd * math.sqrt(min(1.0, minutes / 90))
            rating = _soft_top(AVERAGE + SPREAD * z + bonus)
            out[key] = {"rating": round(min(CEILING, max(FLOOR, rating)), 1), "group": group}
    # poste tenu à chaque match, noté ou non (entrées de moins de 30 minutes comprises)
    for key, role in roles.items():
        entry = out.setdefault(key, {"rating": None, "group": None})
        entry["position"] = role[2] if role[1] else f"Entré ({SUB_LABELS.get(role[0], role[0].lower())})"
    logger.info("Match ratings: %s performances in %.1f s", len(out), time.time() - started)
    return out


_cache: dict[str, tuple[tuple, dict]] = {}


def ratings_for(session, season: str, main_groups: dict[str, str | None]) -> dict:
    """Comme compute, mais recalculé seulement si les données ont changé."""
    signature = tuple(session.execute(text(
        "select (select count(*) from analytics.stg_player_match_rows where season = :season), "
        "(select max(match_seq) from analytics.stg_player_match_rows where season = :season), "
        "(select count(*) from match_payloads where endpoint = 'lineups')"),
        {"season": season}).one()) + (hash(frozenset(main_groups.items())),)
    cached = _cache.get(season)
    if cached and cached[0] == signature:
        return cached[1]
    ratings = compute(session, season, main_groups)
    _cache[season] = (signature, ratings)
    return ratings
