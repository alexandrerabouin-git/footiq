"""Scouting : trouver des joueurs à partir d'un joueur de référence, d'un rôle ou de qualités.

Trois façons de chercher, combinables :
- un joueur de référence : profils qui jouent de la même façon (rôles et zones, voir similarity) ;
- un profil de jeu du poste (Ailier dribbleur…) : rôle principal, ou secondaire si demandé ;
- des qualités : centile minimal sur des stats ou des traits de style (zones, taille, pied).

Les centiles sont calculés dans le niveau du joueur (top 5, tremplins, D2) : un 80e centile en
Eredivisie signifie « parmi les meilleurs des ligues tremplins », pas du top 5.
"""

from functools import lru_cache

from app.analysis.catalog import GROUP_PLURAL, KEY_STATS, PLAYER_THEMES
from app.analysis.data import Player, get_dataset
from app.analysis.snapshots import player_index as level_index
from app.analysis.roles import definitions_for, features_of, roles_of
from app.analysis.similarity import comparable_ids, compare
from app.config import DOMESTIC_LEAGUES, TIERS

# Groupes proposés dans le filtre de poste, dans l'ordre du terrain
GROUPS = ["Gardien", "Défenseur central", "Latéral", "Milieu central", "Milieu offensif", "Ailier",
          "Avant-centre"]

STAT_LABELS = {d.key: d.label for _, defs in PLAYER_THEMES.values() for d in defs}
# Traits de style : centiles calculés face aux joueurs du même poste et du même niveau
STYLE_LABELS = {
    "height": "Grande taille",
    "zone_off": "Joue haut",
    "zone_def": "Joue bas",
    "zone_box": "Présent dans la surface adverse",
    "zone_axis": "Joue dans l'axe",
    "zone_wide": "Joue sur un côté",
    "inverted": "Joue côté opposé à son pied",
}
STYLE_BY_GROUP = {
    "Gardien": ["height"],
    "Défenseur central": ["height", "zone_off"],
    "Latéral": ["zone_off", "zone_axis", "inverted"],
    "Milieu central": ["zone_off", "zone_def", "zone_box"],
    "Milieu offensif": ["zone_box", "zone_wide"],
    "Ailier": ["zone_box", "zone_axis", "inverted"],
    "Avant-centre": ["height", "zone_box", "zone_wide"],
}
SORTS = ("match", "value_asc", "value_desc", "age_asc", "minutes_desc")


def _qualities(group: str) -> list[dict]:
    stats = [k for k, _ in KEY_STATS.get(group, []) if k != "rating_title" and k in STAT_LABELS]
    return ([{"key": k, "label": STAT_LABELS[k], "kind": "stat"} for k in stats]
            + [{"key": k, "label": STYLE_LABELS[k], "kind": "style"} for k in STYLE_BY_GROUP.get(group, [])])


def options() -> dict:
    """Choix proposés par les filtres : postes, rôles, qualités, ligues, nationalités."""
    return _options(get_dataset().loaded_at)


@lru_cache(maxsize=2)
def _options(_stamp: float) -> dict:
    ds = get_dataset()
    players = list(ds.players.values())
    nationalities: dict[str, int] = {}
    for p in players:
        if p.nationality:
            nationalities[p.nationality] = nationalities.get(p.nationality, 0) + 1
    present = {p.league_key for p in players}
    return {
        "groups": [{
            "key": g,
            "label": GROUP_PLURAL[g][0].upper() + GROUP_PLURAL[g][1:],
            "roles": [{"name": name, "why": why} for name, why, _ in definitions_for(g)],
            "qualities": _qualities(g),
        } for g in GROUPS],
        "tiers": [{
            "key": t, "label": cfg["label"], "short": cfg["short"],
            "leagues": [{"key": k, "name": c["name"]} for k, c in DOMESTIC_LEAGUES.items()
                        if c["tier"] == t and k in present],
        } for t, cfg in TIERS.items()],
        "nationalities": sorted(nationalities, key=lambda n: -nationalities[n]),
        "max_age": max((p.age for p in players if p.age), default=40),
    }


def _card(p: Player) -> dict:
    return {"id": p.id, "name": p.name, "team": p.team, "league": p.league, "tier": p.tier,
            "position_detail": p.position_detail or p.position, "group": p.group,
            "age": p.age, "image_url": p.image_url}


def _reference(p: Player | None) -> dict | None:
    if p is None:
        return None
    found = roles_of(p.id)
    return {**_card(p), "role": found[0].name if found else None}


def player_index() -> list[dict]:
    """Tous les joueurs classables, tous niveaux, pour choisir la référence (réguliers d'abord)."""
    return _player_index(get_dataset().loaded_at)


@lru_cache(maxsize=2)
def _player_index(_stamp: float) -> list[dict]:
    ds = get_dataset()
    comparable = comparable_ids()
    players = sorted((p for p in ds.players.values() if p.group and p.id in comparable),
                     key=lambda p: (not p.in_cohort, -p.minutes))
    return [{"id": p.id, "name": p.name, "team": p.team, "tier": p.tier, "group": p.group,
             "position_detail": p.position_detail or p.position, "image_url": p.image_url,
             "in_cohort": p.in_cohort} for p in players]


def directory() -> dict:
    """Tous les joueurs et clubs, tous niveaux : recherche globale et niveau de chaque fiche."""
    return _directory(get_dataset().loaded_at)


@lru_cache(maxsize=2)
def _directory(_stamp: float) -> dict:
    ds = get_dataset()
    players = sorted((p for p in ds.players.values() if p.position),
                     key=lambda p: (not p.in_cohort, -p.minutes))
    clubs = sorted(ds.clubs.values(), key=lambda c: (c.tier != "top5", c.league, c.name))
    return {
        # Sans les photos : leurs adresses (empreintes de 64 caractères) triplent le poids.
        # L'interface reprend celles du niveau affiché, déjà chargées.
        "players": [{"id": p.id, "name": p.name, "team": p.team, "league": p.league, "tier": p.tier,
                     "position": p.position_detail or p.position} for p in players],
        "clubs": [{"id": c.id, "name": c.name, "league": c.league, "tier": c.tier,
                   "image_url": c.image_url} for c in clubs],
    }


def _passes(p: Player, f: dict) -> bool:
    if p.playing_time_pct < f["min_playing"]:
        return False
    if f["tiers"] and p.tier not in f["tiers"]:
        return False
    if f["leagues"] and p.league_key not in f["leagues"]:
        return False
    if f["age_min"] is not None and (p.age is None or p.age < f["age_min"]):
        return False
    if f["age_max"] is not None and (p.age is None or p.age > f["age_max"]):
        return False
    value = p.market_value_eur
    if f["value_min"] is not None and (value is None or value < f["value_min"]):
        return False
    if f["value_max"] is not None and (value is None or value > f["value_max"]):
        return False
    if f["contract_max"] is not None:
        year = (p.contract_until or "")[:4]
        if not year.isdigit() or int(year) > f["contract_max"]:
            return False
    if f["foot"] and p.foot != f["foot"]:
        return False
    if f["nationality"] and p.nationality != f["nationality"]:
        return False
    if f["height_min"] is not None and (not p.height_cm or p.height_cm < f["height_min"]):
        return False
    return True


def scout(*, ref: str | None = None, group: str | None = None, role: str | None = None,
          role_secondary: bool = False,
          qualities: dict[str, float] | None = None, tiers: list[str] | None = None,
          leagues: list[str] | None = None, age_min: int | None = None, age_max: int | None = None,
          value_min: int | None = None, value_max: int | None = None,
          contract_max: int | None = None, foot: str | None = None, nationality: str | None = None,
          height_min: int | None = None, min_playing: float = 20.0, sort: str = "match",
          limit: int = 30) -> dict | None:
    """Joueurs correspondant à la recherche, du plus au moins proche. None si la référence
    est inconnue."""
    ds = get_dataset()
    reference = ds.players.get(ref) if ref else None
    if ref and reference is None:
        return None
    group = group or (reference.group if reference else None)
    qualities = dict(qualities or {})
    role_names = {name for name, _, _ in definitions_for(group)}
    if role not in role_names:
        role = None
    allowed = {q["key"] for q in _qualities(group or "")}
    qualities = {k: v for k, v in qualities.items() if k in allowed}
    labels = {**STAT_LABELS, **STYLE_LABELS}
    f = {"tiers": set(tiers or []), "leagues": set(leagues or []), "age_min": age_min,
         "age_max": age_max, "value_min": value_min, "value_max": value_max,
         "contract_max": contract_max, "foot": foot, "nationality": nationality,
         "height_min": height_min, "min_playing": min_playing}

    rows = []
    for p in ds.players.values():
        if p.id == ref or not p.group or (group and p.group != group):
            continue
        if reference and p.position != reference.position:  # même grand poste que la référence
            continue
        if not _passes(p, f):
            continue
        features = features_of(p.id)
        player_roles = roles_of(p.id)
        role_score = None
        if role:
            # profil principal ; le secondaire seulement si demandé
            mine = next((r for r in player_roles[:2 if role_secondary else 1] if r.name == role),
                        None)
            if mine is None:
                continue
            role_score = mine.score
        checks = []
        ok = True
        for key, minimum in qualities.items():
            pct = features.get(key)
            if pct is None or pct < minimum:
                ok = False
                break
            checks.append({"key": key, "label": labels.get(key, key), "pct": round(pct)})
        if not ok:
            continue
        similarity = parts = None
        if reference:
            found = compare(reference.id, p.id)
            if found is None:
                continue
            similarity, parts = found
        fit_parts = [role_score] if role_score is not None else []
        fit_parts += [c["pct"] for c in checks]
        fit = sum(fit_parts) / len(fit_parts) if fit_parts else None
        if similarity is not None and fit is not None:
            match = 0.6 * max(similarity, 0) * 100 + 0.4 * fit
        elif similarity is not None:
            match = max(similarity, 0) * 100
        elif fit is not None:
            match = fit
        else:  # aucun critère : simple liste filtrée, triée par temps de jeu
            match = None
        rows.append((match, p, similarity, parts, fit, role_score, checks, player_roles))

    keys = {
        "match": lambda r: -(r[0] or 0),
        "value_asc": lambda r: (r[1].market_value_eur is None, r[1].market_value_eur or 0, -(r[0] or 0)),
        "value_desc": lambda r: (r[1].market_value_eur is None, -(r[1].market_value_eur or 0), -(r[0] or 0)),
        "age_asc": lambda r: (r[1].age is None, r[1].age or 0, -(r[0] or 0)),
        "minutes_desc": lambda r: -r[1].minutes,
    }
    if sort == "match" and not (reference or role or qualities):
        sort = "minutes_desc"
    rows.sort(key=keys.get(sort, keys["match"]))

    results = []
    for match, p, similarity, parts, fit, role_score, checks, player_roles in rows[:limit]:
        main = player_roles[0] if player_roles else None
        second = player_roles[1] if len(player_roles) > 1 else None
        if not checks:  # aucune qualité demandée : on montre les points forts du joueur
            feats = features_of(p.id)
            best = sorted(((feats[q["key"]], q) for q in _qualities(p.group or "")
                           if q["kind"] == "stat" and q["key"] in feats), key=lambda x: -x[0])[:3]
            checks = [{"key": q["key"], "label": q["label"], "pct": round(v)} for v, q in best]
        results.append({
            **_card(p),
            "team_id": p.team_id,
            "market_value_eur": p.market_value_eur, "contract_until": p.contract_until,
            "foot": p.foot, "nationality": p.nationality, "height_cm": p.height_cm,
            "minutes": p.minutes, "matches": p.matches,
            "playing_time_pct": round(p.playing_time_pct),
            "index": None if (score := level_index(p)) is None else round(score),
            "role": main.name if main else None, "role_score": main.score if main else None,
            "second_role": second.name if second else None,
            "match": None if match is None else round(match),
            "similarity": None if similarity is None else max(0, round(similarity * 100)),
            "similarity_parts": {b: max(0, round(s * 100)) for b, s in (parts or {}).items()},
            "fit": None if fit is None else round(fit),
            "searched_role_score": role_score,
            "qualities": checks,
        })
    return {
        "reference": _reference(reference),
        "group": group,
        "role": role,
        "qualities": [{"key": k, "label": labels.get(k, k), "min": v} for k, v in qualities.items()],
        "total": len(rows),
        "results": results,
    }
