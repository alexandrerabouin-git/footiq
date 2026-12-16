"""Lecture des stats : niveaux, forces, faiblesses et profils de jeu.

Tout est déduit des centiles par des règles fixes, pour interpréter à partir de faits calculés plutôt que d'impressions.
"""

from statistics import mean

LEVELS = [
    (90, "élite"),
    (75, "très bon"),
    (60, "au-dessus de la moyenne"),
    (40, "dans la moyenne"),
    (25, "en dessous de la moyenne"),
    (0, "faible"),
]


def level(pct: float | None) -> str | None:
    if pct is None:
        return None
    return next(label for floor, label in LEVELS if pct >= floor)


def _avg(pcts: dict[str, float], keys: list[str]) -> float | None:
    vals = [pcts[k] for k in keys if k in pcts]
    return mean(vals) if vals and len(vals) == len(keys) else None


# (étiquette, explication, clés, seuil sur la moyenne des centiles ; "<" = profil bas)
PLAYER_ARCHETYPES: dict[str, list[tuple]] = {
    "Attaquant": [
        ("Finisseur", "marque et se crée beaucoup d'occasions de qualité",
         ["goals", "expected_goals_non_penalty"], 80),
        ("Présence dans la surface", "touche beaucoup de ballons dans la surface adverse",
         ["touches_opp_box", "total_shots"], 80),
        ("Créateur", "fait jouer les autres : passes clés, xA, actions menant à un tir",
         ["expected_assists", "key_passes", "sca"], 75),
        ("Dribbleur", "élimine souvent en un-contre-un", ["take_ons_won"], 80),
        ("Porteur de balle", "fait progresser le ballon en conduite", ["progressive_carries"], 80),
        ("Point d'appui aérien", "gagne beaucoup de duels aériens", ["aerials_won"], 80),
    ],
    "Milieu": [
        ("Créateur", "dernière passe et actions menant à un tir",
         ["key_passes", "sca", "xg_and_xa"], 75),
        ("Organisateur", "relance propre et passes vers l'avant",
         ["pass_accuracy", "progressive_passes", "passes_into_final_third"], 75),
        ("Récupérateur", "gros volume défensif : tacles, interceptions, récupérations",
         ["matchstats.headers.tackles", "interceptions", "recoveries"], 75),
        ("Box-to-box", "contribue à la fois offensivement et défensivement",
         ["xg_and_xa", "recoveries", "progressive_carries"], 65),
        ("Porteur de balle", "fait progresser le ballon en conduite et dribble",
         ["progressive_carries", "take_ons_won"], 75),
        ("Créateur de menace", "ses actions augmentent fortement la menace (xT)", ["xt_total"], 85),
    ],
    "Défenseur": [
        ("Défenseur relanceur", "fait progresser le jeu par la passe",
         ["progressive_passes", "pass_accuracy"], 75),
        ("Latéral offensif", "apporte offensivement : xA et conduites progressives",
         ["expected_assists", "progressive_carries"], 75),
        ("Stoppeur", "dégage et gagne les duels aériens", ["clearances", "aerials_won"], 75),
        ("Anticipateur", "coupe beaucoup de trajectoires", ["interceptions", "recoveries"], 75),
        ("Solide en un-contre-un", "se fait rarement dribbler", ["dribbled_past", "ground_duels_won"], 75),
    ],
    "Gardien": [
        ("Gardien décisif", "évite plus de buts que la qualité des tirs ne le laisse prévoir",
         ["goals_prevented"], 80),
        ("Bon au pied", "relances précises", ["distribution_accuracy", "pass_accuracy"], 75),
        ("Dominant dans les airs", "sort beaucoup sur les ballons aériens", ["keeper_high_claim"], 75),
        ("Très sollicité", "fait beaucoup d'arrêts", ["saves"], 80),
    ],
}

CLUB_ARCHETYPES = [
    ("Pressing haut", "presse haut et récupère vite (PPDA bas, récupérations hautes)",
     ["ppda", "high_turnovers"], 75, ">"),
    ("Jeu de possession", "garde le ballon et construit par la passe",
     ["possession_pct", "pass_accuracy", "passes_per_sequence"], 75, ">"),
    ("Domination territoriale", "joue dans le camp adverse (field tilt, entrées dans la surface)",
     ["field_tilt", "box_entries"], 75, ">"),
    ("Jeu direct", "attaque vite et verticalement", ["direct_attacks", "direct_speed"], 75, ">"),
    ("Attaque prolifique", "crée beaucoup d'occasions (xG, tirs)",
     ["expected_goals", "total_shots"], 80, ">"),
    ("Défense solide", "encaisse peu", ["goals_against"], 80, ">"),
    ("Bloc bas", "laisse le ballon et presse peu", ["possession_pct", "ppda"], 25, "<"),
    ("Contre-pressing", "récupère très vite après la perte", ["counterpress_regains_5s"], 80, ">"),
]


def _strengths(pcts: dict[str, float], labels: dict[str, str], keys: list[str]):
    ranked = sorted((pcts[k], k) for k in keys if k in pcts)
    forts = [{"stat": labels[k], "centile": p, "niveau": level(p)}
             for p, k in reversed(ranked) if p >= 75][:5]
    faibles = [{"stat": labels[k], "centile": p, "niveau": level(p)}
               for p, k in ranked if p <= 30][:4]
    return forts, faibles


def player_reading(position: str | None, pcts: dict[str, float], labels: dict[str, str],
                   key_stats: list[str]) -> dict:
    if not position or not pcts:
        return {}
    forts, faibles = _strengths(pcts, labels, [k for k in key_stats if k in pcts])
    profils = [{"profil": name, "explication": why}
               for name, why, keys, floor in PLAYER_ARCHETYPES.get(position, [])
               if (a := _avg(pcts, keys)) is not None and a >= floor]
    overall = _avg(pcts, [k for k in key_stats if k in pcts])
    return {
        "niveau_global_profil_cle": {"centile_moyen": round(overall), "niveau": level(overall)}
        if overall is not None else None,
        "profils_de_jeu": profils,
        "points_forts": forts,
        "points_faibles": faibles,
    }


def club_reading(pcts: dict[str, float], labels: dict[str, str], key_stats: list[str]) -> dict:
    forts, faibles = _strengths(pcts, labels, [k for k in key_stats if k in pcts])
    profils = []
    for name, why, keys, floor, op in CLUB_ARCHETYPES:
        a = _avg(pcts, keys)
        if a is not None and (a >= floor if op == ">" else a <= floor):
            profils.append({"profil": name, "explication": why})
    overall = _avg(pcts, [k for k in key_stats if k in pcts])
    return {
        "niveau_global_profil_cle": {"centile_moyen": round(overall), "niveau": level(overall)}
        if overall is not None else None,
        "profils_de_jeu": profils,
        "points_forts": forts,
        "points_faibles": faibles,
    }


def leaders(entities: list[tuple[str, dict[str, float]]], labels: dict[str, str],
            keys: list[str]) -> dict[str, str]:
    """Pour chaque stat, qui a le meilleur centile (comparaisons)."""
    out = {}
    for k in keys:
        scored = [(pcts[k], name) for name, pcts in entities if k in pcts]
        if len(scored) >= 2:
            best = max(scored)
            out[labels[k]] = best[1]
    return out
