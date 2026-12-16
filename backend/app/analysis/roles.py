"""Rôles de jeu : chaque joueur reçoit le rôle de son poste qui correspond le mieux à ses stats.

Chaque rôle est défini par quelques critères (stats et zones occupées), avec un poids. Le score
d'un joueur pour un rôle est la moyenne pondérée de ses centiles sur ces critères, centiles
calculés face aux joueurs du même groupe de poste. Le rôle retenu est celui au meilleur score ;
les suivants sont proposés comme rôles secondaires.

Rôles non mesurables avec nos données (pas de vitesse ni de courses, hors Premier League) :
gardien spécialiste des penalties, défenseur / latéral / ailier rapides, attaquant de profondeur.
"""

import bisect
from dataclasses import dataclass
from functools import lru_cache

from app.analysis.data import Player, get_dataset

# Critère : (caractéristique, poids). Un poids négatif valorise une valeur basse.
# Caractéristiques : clés de stats, zones (zone_off, zone_box, zone_wide…), "height",
# "same_side" (joue du côté de son pied) et "inverted" (côté opposé à son pied).
ROLES: dict[str, list[tuple[str, str, list[tuple[str, float]]]]] = {
    "GB": [
        ("Gardien classique", "arrêts, réflexes et placement",
         [("saves", 1), ("goals_prevented", 2)]),
        ("Gardien-libéro", "joue haut et couvre la profondeur",
         [("sweeper_actions", 2), ("zone_mid", 1)]),
        ("Gardien relanceur", "excellent au pied, construit le jeu",
         [("distribution_accuracy", 1.5), ("pass_accuracy", 1), ("progressive_passes", 1),
          ("avg_pass_length", -1)]),
        ("Gardien aérien", "domine les sorties sur centres",
         [("keeper_high_claim", 2), ("claims", 1), ("height", 0.5)]),
    ],
    "DC": [
        ("Stoppeur", "agressif dans les duels, coupe les attaques",
         [("matchstats.headers.tackles", 1), ("ground_duels_won", 1.5), ("interceptions", 1)]),
        ("Libéro", "couvre les autres défenseurs et anticipe",
         [("interceptions", 1.5), ("recoveries", 1), ("dribbled_past", 1), ("zone_def", 0.5)]),
        ("Défenseur relanceur", "casse les lignes par ses passes",
         [("progressive_passes", 2), ("passes_into_final_third", 1), ("long_balls_accurate", 1),
          ("pass_accuracy", 1)]),
        ("Défenseur physique", "puissant, fort dans tous les duels",
         [("ground_duels_won", 1), ("aerials_won", 1), ("height", 0.5)]),
        ("Défenseur aérien", "domine les duels de la tête",
         [("aerials_won", 2), ("clearances", 1), ("height", 1)]),
        ("Défenseur agressif", "sort de sa ligne pour récupérer le ballon",
         [("matchstats.headers.tackles", 1.5), ("recoveries", 1), ("zone_mid", 1.5)]),
    ],
    "LAT": [
        ("Latéral offensif", "monte beaucoup et apporte des centres",
         [("accurate_crosses", 1.5), ("expected_assists", 1), ("zone_off", 1.5)]),
        ("Latéral défensif", "privilégie la solidité défensive",
         [("matchstats.headers.tackles", 1), ("interceptions", 1), ("dribbled_past", 1),
          ("zone_def", 1)]),
        ("Latéral intérieur", "rentre au milieu pour participer à la construction",
         [("zone_axis", 2), ("pass_accuracy", 1), ("progressive_passes", 1)]),
        ("Latéral piston", "parcourt tout son couloir, attaque et défend",
         [("zone_off", 1), ("recoveries", 1), ("progressive_carries", 1), ("zone_wide", 1)]),
        ("Latéral technique", "combine, dribble et crée des occasions",
         [("take_ons_won", 1.5), ("key_passes", 1), ("expected_assists", 1)]),
    ],
    "MDC": [
        ("Sentinelle", "protège la défense et récupère les ballons",
         [("interceptions", 1.5), ("recoveries", 1), ("zone_off", -1), ("zone_axis", 0.5)]),
        ("Récupérateur", "agressif, gagne les duels et harcèle l'adversaire",
         [("matchstats.headers.tackles", 1.5), ("ground_duels_won", 1), ("recoveries", 1)]),
        ("Regista", "organise le jeu depuis une position basse",
         [("progressive_passes", 1.5), ("long_balls_accurate", 1), ("xg_buildup", 1),
          ("zone_off", -1)]),
        ("Milieu destructeur", "casse les actions adverses",
         [("matchstats.headers.tackles", 1), ("interceptions", 1), ("shot_blocks", 1),
          ("clearances", 0.5)]),
        ("Milieu défensif physique", "impose son impact dans les duels",
         [("ground_duels_won", 1), ("aerials_won", 1), ("height", 0.5)]),
    ],
    "MC": [
        ("Box-to-box", "court partout, attaque et défend",
         [("xg_and_xa", 1), ("recoveries", 1), ("progressive_carries", 1), ("zone_spread", 0.5)]),
        ("Meneur de jeu", "dicte le rythme et distribue les passes",
         [("progressive_passes", 1), ("key_passes", 1), ("passes_into_final_third", 1),
          ("pass_accuracy", 0.5)]),
        ("Mezzala", "se projette dans les demi-espaces",
         [("zone_off", 1), ("carries_into_box", 1), ("expected_assists", 1), ("zone_axis", -0.5)]),
        ("Relayeur", "fait le lien entre défense et attaque",
         [("progressive_passes", 1), ("progressive_carries", 1), ("pass_accuracy", 1),
          ("zone_mid", 1)]),
        ("Milieu créatif", "invente des occasions grâce à sa technique",
         [("key_passes", 1), ("expected_assists", 1), ("take_ons_won", 1), ("sca", 1)]),
        ("Milieu organisateur", "contrôle le tempo du match",
         [("pass_accuracy", 1.5), ("xg_buildup", 1), ("passes_into_final_third", 1)]),
    ],
    "MOC": [
        ("Meneur de jeu classique", "crée les occasions et distribue",
         [("key_passes", 1.5), ("expected_assists", 1), ("sca", 1)]),
        ("Meneur de jeu libre", "se déplace partout pour recevoir le ballon",
         [("zone_spread", 2), ("xt_total", 1), ("sca", 0.5)]),
        ("Numéro 10 dribbleur", "élimine les adversaires",
         [("take_ons_won", 2), ("progressive_carries", 1)]),
        ("Milieu offensif buteur", "se projette dans la surface pour marquer",
         [("expected_goals_non_penalty", 1.5), ("touches_opp_box", 1), ("zone_box", 1)]),
        ("Meneur de jeu excentré", "crée depuis un côté",
         [("zone_wide", 2), ("key_passes", 1), ("accurate_crosses", 0.5)]),
        ("Second attaquant", "joue entre le milieu et l'avant-centre",
         [("total_shots", 1), ("touches_opp_box", 1), ("zone_off", 1)]),
    ],
    "AIL": [
        ("Ailier classique", "déborde et centre",
         [("accurate_crosses", 2), ("zone_wide", 1), ("same_side", 1)]),
        ("Ailier inversé", "rentre sur son bon pied pour frapper",
         [("inverted", 1), ("total_shots", 1), ("expected_goals_non_penalty", 1)]),
        ("Ailier dribbleur", "élimine ses adversaires en un-contre-un",
         [("take_ons_won", 2), ("take_ons", 1), ("progressive_carries", 0.5)]),
        ("Ailier créateur", "cherche les passes décisives",
         [("expected_assists", 1.5), ("key_passes", 1), ("sca", 1)]),
        ("Ailier buteur", "se rapproche de la surface pour marquer",
         [("expected_goals_non_penalty", 1.5), ("goals", 1), ("touches_opp_box", 1)]),
        ("Attaquant intérieur", "rentre dans l'axe et attaque le but",
         [("zone_axis", 1.5), ("zone_box", 1), ("expected_goals_non_penalty", 1)]),
    ],
    "BU": [
        ("Renard des surfaces", "excellent placement et finition",
         [("expected_goals_non_penalty", 1.5), ("goals", 1), ("zone_box", 1.5)]),
        ("Buteur complet", "marque, passe et participe au jeu",
         [("goals", 1), ("expected_assists", 1), ("key_passes", 1), ("progressive_carries", 0.5),
          ("aerials_won", 0.5)]),
        ("Pivot", "protège le ballon et joue dos au but",
         [("aerials_won", 1), ("was_fouled", 1), ("dispossessed", 1), ("xg_buildup", 0.5)]),
        ("Faux 9", "décroche pour créer des espaces",
         [("zone_mid", 1.5), ("key_passes", 1), ("progressive_passes", 1), ("zone_box", -1)]),
        ("Attaquant pressing", "harcèle les défenseurs et le gardien",
         [("recoveries", 1), ("matchstats.headers.tackles", 1), ("interceptions", 0.5)]),
        ("Attaquant physique", "domine les duels",
         [("aerials_won", 1.5), ("ground_duels_won", 1), ("height", 0.5)]),
        ("Attaquant technique", "dribble, combine et crée des occasions",
         [("take_ons_won", 1), ("key_passes", 1), ("expected_assists", 1)]),
        ("Second attaquant", "joue autour de l'avant-centre",
         [("sca", 1), ("expected_assists", 1), ("zone_mid", 1), ("total_shots", 0.5)]),
    ],
}

# Familles de rôles proposées pour chaque groupe de poste
FAMILIES = {
    "Gardien": ["GB"],
    "Défenseur central": ["DC"],
    "Latéral": ["LAT"],
    "Milieu central": ["MDC", "MC"],
    "Milieu offensif": ["MOC"],
    "Ailier": ["AIL"],
    "Avant-centre": ["BU"],
    "Défenseur": ["DC", "LAT"],
    "Milieu": ["MDC", "MC", "MOC"],
    "Attaquant": ["AIL", "BU"],
}

ZONE_KEYS = ("zone_def", "zone_mid", "zone_off", "zone_box", "zone_axis", "zone_wide", "zone_spread")


@dataclass(frozen=True)
class Role:
    name: str
    why: str
    score: int          # correspondance, de 0 à 100
    size: int = 0       # joueurs du groupe ayant ce rôle principal
    traits: tuple[str, ...] = ()


def _side_features(p: Player) -> dict[str, float]:
    """Côté joué par rapport au pied fort : 100 = oui, 0 = non, 50 = inconnu ou ambidextre."""
    left, right = p.zones.get("zone_left"), p.zones.get("zone_right")
    if left is None or p.foot not in ("left", "right") or abs(left - right) < 0.1:
        return {"same_side": 50.0, "inverted": 50.0}
    plays_left = left > right
    same = (p.foot == "left") == plays_left
    return {"same_side": 100.0 if same else 0.0, "inverted": 0.0 if same else 100.0}


def _percentile(ordered: list[float], v: float) -> float:
    below = bisect.bisect_left(ordered, v)
    equal = bisect.bisect_right(ordered, v) - below
    return (below + equal / 2) / len(ordered) * 100


def roles_of(player_id: str) -> list[Role]:
    """Rôles du joueur, du plus au moins correspondant."""
    return _all_roles(get_dataset().loaded_at).get(player_id, [])


def role_of(player_id: str) -> Role | None:
    found = roles_of(player_id)
    return found[0] if found else None


def score_roles(features: dict[str, float], definitions) -> list[Role]:
    """Score de chaque rôle (moyenne pondérée des centiles sur ses critères), du meilleur au moins bon."""
    scored = []
    for name, why, criteria in definitions:
        total = weight = 0.0
        for key, w in criteria:
            if key not in features:
                continue
            v = features[key]
            total += abs(w) * (v if w > 0 else 100 - v)
            weight += abs(w)
        # au moins les deux tiers des critères doivent être mesurés
        if weight == 0 or weight < 2 / 3 * sum(abs(w) for _, w in criteria):
            continue
        traits = tuple(k for k, w in criteria if w > 0 and k in features and features[k] >= 70)
        scored.append(Role(name, why, round(total / weight), traits=traits))
    scored.sort(key=lambda r: -r.score)
    return scored


def definitions_for(group: str | None) -> list:
    return [r for family in FAMILIES.get(group or "", []) for r in ROLES[family]]


def features_of(player_id: str) -> dict[str, float]:
    """Centiles du joueur (stats, zones, taille) et côté joué par rapport au pied."""
    return _features(get_dataset().loaded_at).get(player_id, {})


@lru_cache(maxsize=2)
def _features(_stamp: float) -> dict[str, dict[str, float]]:
    ds = get_dataset()
    out: dict[str, dict[str, float]] = {}
    for group, tier in {(p.group, p.tier) for p in ds.players.values() if p.group}:
        everyone = [p for p in ds.players.values() if p.group == group and p.tier == tier]
        reference = [p for p in ds.players.values() if p.in_cohort and p.tier == tier and (
            p.position == group if group in ("Défenseur", "Milieu", "Attaquant") else p.group == group)]
        # centiles des zones et de la taille face au même groupe (les stats en ont déjà)
        extra: dict[str, list[float]] = {}
        for key in ZONE_KEYS:
            extra[key] = sorted(p.zones[key] for p in reference if key in p.zones)
        extra["height"] = sorted(p.height_cm for p in reference if p.height_cm)
        for p in everyone:
            features = dict(p.percentiles)
            for key, ordered in extra.items():
                value = p.height_cm if key == "height" else p.zones.get(key)
                if value is not None and ordered:
                    features[key] = _percentile(ordered, value)
            features.update(_side_features(p))
            out[p.id] = features
    return out


@lru_cache(maxsize=2)
def _all_roles(_stamp: float) -> dict[str, list[Role]]:
    ds = get_dataset()
    feats = _features(_stamp)
    out: dict[str, list[Role]] = {}
    for group, tier in {(p.group, p.tier) for p in ds.players.values() if p.group}:
        definitions = definitions_for(group)
        if not definitions:
            continue
        everyone = [p for p in ds.players.values() if p.group == group and p.tier == tier]
        for p in everyone:
            scored = score_roles(feats.get(p.id, {}), definitions)
            if scored:
                out[p.id] = scored
        # taille de chaque rôle principal dans le groupe (joueurs réguliers)
        counts: dict[str, int] = {}
        for p in everyone:
            if p.in_cohort and p.id in out:
                counts[out[p.id][0].name] = counts.get(out[p.id][0].name, 0) + 1
        for p in everyone:
            if p.id in out:
                out[p.id] = [Role(r.name, r.why, r.score, counts.get(r.name, 0), r.traits) for r in out[p.id]]
    return out


def roles() -> dict[str, list[Role]]:
    return _all_roles(get_dataset().loaded_at)

