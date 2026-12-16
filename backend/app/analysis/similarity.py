"""Profils similaires : même façon de jouer, quel que soit le niveau.

Deux comparaisons, combinées :
- scores de rôles (Ailier inversé, Renard des surfaces…) : façon de jouer ;
- zones occupées et côté joué par rapport au pied : position réelle sur le terrain.

Le niveau est retiré : les scores de rôles sont centrés sur la moyenne du poste puis sur la
moyenne du joueur lui-même. Un joueur moyen et un très bon joueur qui jouent de la même façon
ressortent donc proches. Similarité cosinus ; candidats : joueurs réguliers du même grand poste.
"""

import math
from functools import lru_cache
from statistics import mean

from app.analysis.data import Player, get_dataset
from app.analysis.roles import ZONE_KEYS, ROLES, features_of, role_of, score_roles

WEIGHTS = {"roles": 0.65, "zones": 0.35}

# Rôles comparés pour chaque grand poste (ailiers et avant-centres sur les mêmes rôles)
CATEGORY_FAMILIES = {"Gardien": ["GB"], "Défenseur": ["DC", "LAT"], "Milieu": ["MDC", "MC", "MOC"],
                     "Attaquant": ["AIL", "BU"]}
ZONE_FEATURES = [k for k in ZONE_KEYS if k != "zone_spread"] + ["zone_left", "zone_right"]


def _cosine(a: list[float], b: list[float]) -> float | None:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return None
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


@lru_cache(maxsize=2)
def _vectors(_stamp: float) -> dict[str, dict[str, dict[str, float]]]:
    """Pour chaque joueur : scores de rôles et zones, centrés sur la moyenne du poste."""
    ds = get_dataset()
    out: dict[str, dict[str, dict[str, float]]] = {}
    tiers = {p.tier for p in ds.players.values()}
    for (category, families), tier in ((c, t) for c in CATEGORY_FAMILIES.items() for t in tiers):
        definitions = [r for f in families for r in ROLES[f]]
        # centrage par poste ET par niveau de ligue : on compare des façons de jouer, pas des niveaux
        players = [p for p in ds.players.values() if p.position == category and p.tier == tier]
        regular = {p.id for p in players if p.in_cohort}
        raw: dict[str, dict[str, dict[str, float]]] = {}
        for p in players:
            roles = {r.name: float(r.score) for r in score_roles(features_of(p.id), definitions)}
            zones = {k: p.zones[k] * 100 for k in ZONE_FEATURES if k in p.zones}
            raw[p.id] = {"roles": roles, "zones": zones}
        # centrage par la moyenne du poste, dimension par dimension
        for block in WEIGHTS:
            keys = {k for v in raw.values() for k in v[block]}
            means = {k: mean([v[block][k] for pid, v in raw.items() if pid in regular and k in v[block]]
                             or [0]) for k in keys}
            for v in raw.values():
                v[block] = {k: x - means[k] for k, x in v[block].items()}
        # forme du profil, pas niveau : on retire la moyenne de chaque joueur sur ses rôles
        for v in raw.values():
            if v["roles"]:
                own = mean(v["roles"].values())
                v["roles"] = {k: x - own for k, x in v["roles"].items()}
        out.update(raw)
    return out


def _block_similarity(a: dict[str, float], b: dict[str, float]) -> float | None:
    keys = sorted(set(a) & set(b))
    if len(keys) < 3:
        return None
    return _cosine([a[k] for k in keys], [b[k] for k in keys])


def comparable_ids() -> set[str]:
    """Joueurs qui ont un profil comparable (rôles et zones)."""
    return set(_vectors(get_dataset().loaded_at))


def compare(target_id: str, other_id: str) -> tuple[float, dict[str, float]] | None:
    """Similarité de deux joueurs du même grand poste (-1 à 1) et détail par bloc."""
    vectors = _vectors(get_dataset().loaded_at)
    mine, other = vectors.get(target_id), vectors.get(other_id)
    if mine is None or other is None:
        return None
    parts = {}
    for block in WEIGHTS:
        sim = _block_similarity(mine[block], other[block])
        if sim is not None:
            parts[block] = sim
    if "roles" not in parts:
        return None
    weight = sum(WEIGHTS[b] for b in parts)
    return sum(WEIGHTS[b] * s for b, s in parts.items()) / weight, parts


def similar_players(target: Player, limit: int = 6, tier: str | None = None) -> list[dict]:
    """Profils les plus proches. `tier` limite les candidats à un niveau de ligue."""
    ds = get_dataset()
    vectors = _vectors(ds.loaded_at)
    if target.id not in vectors:
        return []
    my_role = role_of(target.id)
    results = []
    for pid in vectors:
        p = ds.players[pid]
        if pid == target.id or p.position != target.position or not p.in_cohort:
            continue
        if tier and p.tier != tier:
            continue
        found = compare(target.id, pid)
        if found:
            results.append((found[0], p, found[1]))
    results.sort(key=lambda x: -x[0])

    out = []
    for score, p, parts in results[:limit]:
        their_role = role_of(p.id)
        reasons = []
        if my_role and their_role and my_role.name == their_role.name:
            reasons.append(f"même rôle : {their_role.name}")
        elif parts.get("roles", 0) >= 0.8:
            reasons.append("façon de jouer très proche")
        if parts.get("zones", 0) >= 0.85:
            reasons.append("zones très proches")
        out.append({
            "id": p.id, "name": p.name, "team": p.team, "league": p.league, "image_url": p.image_url,
            "tier": p.tier,
            "position_detail": p.position_detail, "age": p.age,
            "score": max(0, round(score * 100)),
            "role": their_role.name if their_role else None,
            "reasons": reasons,
            "parts": {b: max(0, round(s * 100)) for b, s in parts.items()},
        })
    return out
