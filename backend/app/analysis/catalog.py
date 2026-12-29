"""Catalogue des stats utilisées par les analyses.

Miroir de frontend/src/stats.ts : mêmes clés, mêmes libellés, mêmes groupes
d'origine, pour que l'analyse affiche les mêmes chiffres que le site.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class StatDef:
    key: str
    label: str
    source: str | None = None  # groupe d'origine exact ; sinon un groupe non avancé
    unit: str | None = None


def _s(key: str, label: str, source: str | None = None, unit: str | None = None):
    return StatDef(key, label, source, unit)


PLAYER_THEMES: dict[str, tuple[str, list[StatDef]]] = {
    "general": ("Général", [_s("minutes_played", "Minutes jouées", unit="total")]),
    "finishing": ("Finition", [
        _s("goals", "Buts"),
        _s("expected_goals", "xG"),
        _s("expected_goals_non_penalty", "xG hors penalty"),
        _s("expected_goals_on_target_variant", "xG cadrés"),
        _s("total_shots", "Tirs"),
        _s("ShotsOnTarget", "Tirs cadrés"),
        _s("touches_opp_box", "Touches dans la surface adverse"),
        _s("big_chance_missed_title", "Grosses occasions manquées"),
    ]),
    "creation": ("Création", [
        _s("assists", "Passes décisives"),
        _s("expected_assists", "Passes décisives attendues (xA)"),
        _s("xg_and_xa", "xG + xA"),
        _s("key_passes", "Passes clés", "advanced_passing"),
        _s("sca", "Actions précédant un tir (SCA)", "advanced_creation"),
        _s("gca", "Actions précédant un but (GCA)", "advanced_creation"),
        _s("big_chance_created_team_title", "Grosses occasions créées"),
        _s("accurate_crosses", "Centres réussis"),
    ]),
    "passing": ("Passes", [
        _s("pass_accuracy", "Précision des passes", "advanced_passing", "percent"),
        _s("progressive_passes", "Passes progressives", "advanced_passing"),
        _s("passes_into_final_third", "Passes dans le dernier tiers"),
        _s("passes_into_box", "Passes dans la surface", "advanced_passing"),
        _s("long_balls_accurate", "Longs ballons réussis"),
    ]),
    "carrying": ("Balle au pied", [
        _s("progressive_carries", "Conduites progressives", "advanced_carrying"),
        _s("carries_into_box", "Conduites dans la surface", "advanced_carrying"),
        _s("take_ons", "Dribbles tentés", "advanced_carrying"),
        _s("take_ons_won", "Dribbles réussis", "advanced_carrying"),
        _s("dispossessed", "Ballons perdus sous pression", "advanced_carrying"),
        _s("was_fouled", "Fautes obtenues"),
    ]),
    "impact": ("Impact", [
        _s("xt_total", "Menace créée (xT)", "advanced_possession_value"),
        _s("xg_chain", "xG impliqué", "advanced_creation"),
        _s("xg_buildup", "xG de construction", "advanced_creation"),
    ]),
    "defence": ("Défense", [
        _s("matchstats.headers.tackles", "Tacles"),
        _s("interceptions", "Interceptions"),
        _s("recoveries", "Ballons récupérés"),
        _s("clearances", "Dégagements"),
        _s("shot_blocks", "Tirs bloqués"),
        _s("ground_duels_won", "Duels au sol gagnés"),
        _s("aerials_won", "Duels aériens gagnés"),
        _s("dribbled_past", "Fois dribblé"),
    ]),
    "goalkeeping": ("Gardien", [
        _s("goals_conceded", "Buts encaissés"),
        _s("goals_prevented", "Buts évités"),
        _s("expected_goals_on_target_faced", "xG cadrés subis"),
        _s("saves", "Arrêts"),
        _s("keeper_high_claim", "Sorties aériennes"),
        _s("distribution_accuracy", "Précision des relances", "advanced_goalkeeping", "percent"),
        _s("sweeper_actions", "Sorties hors de la surface", "advanced_goalkeeping"),
        _s("claims", "Prises de balle aériennes", "advanced_goalkeeping"),
        _s("avg_pass_length", "Longueur moyenne des relances", "advanced_goalkeeping", "average"),
    ]),
}

TEAM_THEMES: dict[str, tuple[str, list[StatDef]]] = {
    "attack": ("Attaque", [
        _s("expected_goals", "xG"),
        _s("expected_goals_non_penalty", "xG hors penalty"),
        _s("expected_goals_open_play", "xG dans le jeu"),
        _s("expected_goals_set_play", "xG sur coups de pied arrêtés"),
        _s("expected_goals_on_target", "xG cadrés"),
        _s("total_shots", "Tirs"),
        _s("ShotsOnTarget", "Tirs cadrés"),
        _s("shots_inside_box", "Tirs dans la surface"),
        _s("touches_opp_box", "Touches dans la surface adverse"),
    ]),
    "creation": ("Création", [
        _s("key_passes", "Passes clés", "team_advanced_passing"),
        _s("sca", "Actions précédant un tir (SCA)", "team_advanced_creation"),
        _s("xag", "Passes décisives attendues (xA)", "team_advanced_creation"),
        _s("passes_into_box", "Passes dans la surface", "team_advanced_passing"),
        _s("accurate_crosses", "Centres réussis"),
    ]),
    "possession": ("Possession", [
        _s("possession_pct", "Possession", "team_advanced_territory", "percent"),
        _s("pass_accuracy", "Précision des passes", "team_advanced_passing", "percent"),
        _s("passes_per_sequence", "Passes par séquence", "team_advanced_tempo", "average"),
        _s("progressive_passes", "Passes progressives", "team_advanced_passing"),
        _s("progressive_carries", "Conduites progressives", "team_advanced_carrying"),
        _s("dribbles_succeeded", "Dribbles réussis"),
        _s("dispossessed", "Ballons perdus sous pression", "team_advanced_carrying"),
    ]),
    "territory": ("Territoire et style", [
        _s("field_tilt", "Domination territoriale (field tilt)", "team_advanced_territory", "percent"),
        _s("final_third_entries", "Entrées dans le dernier tiers", "team_advanced_territory"),
        _s("box_entries", "Entrées dans la surface", "team_advanced_territory"),
        _s("direct_speed", "Vitesse directe", "team_advanced_tempo", "average"),
        _s("direct_attacks", "Attaques directes", "team_advanced_tempo"),
        _s("buildup_attacks", "Attaques construites", "team_advanced_tempo"),
    ]),
    "defence": ("Défense et pressing", [
        _s("ppda", "Passes adverses par action défensive (PPDA)", "team_advanced_defending", "average"),
        _s("high_turnovers", "Récupérations hautes", "team_advanced_defending"),
        _s("counterpress_regains_5s", "Récupérations en contre-pressing (5 s)", "team_advanced_defending"),
        _s("matchstats.headers.tackles", "Tacles"),
        _s("interceptions", "Interceptions"),
        _s("aerials_won", "Duels aériens gagnés"),
        _s("keeper_saves", "Arrêts"),
    ]),
    "discipline": ("Discipline", [
        _s("yellow_cards", "Cartons jaunes"),
        _s("red_cards", "Cartons rouges"),
    ]),
}

TEAM_SUMMARY = {
    "points": "Points",
    "wins": "Victoires",
    "draws": "Matchs nuls",
    "losses": "Défaites",
    "goals_for": "Buts marqués",
    "goals_against": "Buts encaissés",
}

LOWER_IS_BETTER = {
    "ppda", "dispossessed", "yellow_cards", "red_cards", "big_chance_missed_title",
    "dribbled_past", "goals_conceded", "expected_goals_on_target_faced",
    "losses", "goals_against",
}

PLAYER_PIZZA: dict[str, list[str]] = {
    "Gardien": ["goals_prevented", "saves", "goals_conceded", "keeper_high_claim",
                "distribution_accuracy", "pass_accuracy", "long_balls_accurate",
                "progressive_passes", "recoveries"],
    "Défenseur": ["matchstats.headers.tackles", "interceptions", "recoveries", "clearances",
                  "shot_blocks", "ground_duels_won", "aerials_won", "dribbled_past",
                  "pass_accuracy", "progressive_passes", "progressive_carries",
                  "expected_assists"],
    "Milieu": ["xg_and_xa", "key_passes", "sca", "pass_accuracy", "progressive_passes",
               "passes_into_final_third", "progressive_carries", "take_ons_won", "xt_total",
               "matchstats.headers.tackles", "interceptions", "recoveries"],
    "Attaquant": ["goals", "expected_goals_non_penalty", "total_shots", "ShotsOnTarget",
                  "touches_opp_box", "expected_assists", "key_passes", "sca", "take_ons_won",
                  "progressive_carries", "xt_total", "aerials_won"],
}

TEAM_PIZZA = ["points", "goals_for", "goals_against", "expected_goals", "total_shots",
              "touches_opp_box", "key_passes", "possession_pct", "pass_accuracy",
              "progressive_passes", "field_tilt", "ppda", "high_turnovers", "interceptions"]

POSITIONS = ["Gardien", "Défenseur", "Milieu", "Attaquant"]

# Groupes de comparaison des notes : chaque joueur est noté face aux joueurs du même poste précis.
# Côtés droit et gauche réunis ; milieux excentrés avec les ailiers (trop peu nombreux seuls).
POSITION_GROUPS = {
    "Gardien": "Gardien",
    "Défenseur central": "Défenseur central",
    "Latéral droit": "Latéral", "Latéral gauche": "Latéral",
    "Piston droit": "Latéral", "Piston gauche": "Latéral",
    "Milieu central": "Milieu central",
    "Milieu offensif": "Milieu offensif",
    "Milieu droit": "Ailier", "Milieu gauche": "Ailier",
    "Ailier droit": "Ailier", "Ailier gauche": "Ailier",
    "Avant-centre": "Avant-centre",
}
GROUP_PLURAL = {
    "Gardien": "gardiens", "Défenseur central": "défenseurs centraux", "Latéral": "latéraux et pistons",
    "Milieu central": "milieux centraux", "Milieu offensif": "milieux offensifs", "Ailier": "ailiers",
    "Avant-centre": "avant-centres",
    # poste précis inconnu : comparaison avec tout le grand poste
    "Défenseur": "défenseurs", "Milieu": "milieux", "Attaquant": "attaquants",
}


# Stats clés de chaque groupe de poste, avec leur poids (comparaisons et note de match).
# (La note de match du fournisseur n'est plus utilisée : PitchAPI l'a retirée le 21/12/2026.)
KEY_STATS: dict[str, list[tuple[str, float]]] = {
    "Gardien": [
        ("goals_prevented", 3), ("saves", 1), ("keeper_high_claim", 1),
        ("sweeper_actions", 0.5), ("distribution_accuracy", 1), ("pass_accuracy", 0.5),
        ("long_balls_accurate", 0.5),
    ],
    "Défenseur central": [
        ("interceptions", 1.5), ("matchstats.headers.tackles", 1),
        ("ground_duels_won", 1.5), ("aerials_won", 1.5), ("clearances", 1), ("shot_blocks", 0.5),
        ("dribbled_past", 1), ("pass_accuracy", 1), ("progressive_passes", 1),
        ("long_balls_accurate", 0.5),
    ],
    "Latéral": [
        ("matchstats.headers.tackles", 1), ("interceptions", 1),
        ("dribbled_past", 1), ("ground_duels_won", 1), ("recoveries", 0.5),
        ("progressive_carries", 1), ("progressive_passes", 1), ("accurate_crosses", 1),
        ("expected_assists", 1.5), ("key_passes", 1), ("passes_into_final_third", 0.5),
    ],
    "Milieu central": [
        ("progressive_passes", 1.5), ("passes_into_final_third", 1),
        ("pass_accuracy", 1), ("xg_buildup", 1), ("key_passes", 1), ("progressive_carries", 1),
        ("xt_total", 1), ("recoveries", 1), ("interceptions", 1),
        ("matchstats.headers.tackles", 1), ("ground_duels_won", 1),
    ],
    "Milieu offensif": [
        ("xg_and_xa", 1.5), ("expected_assists", 1.5), ("key_passes", 1.5),
        ("sca", 1), ("gca", 1), ("goals", 1), ("passes_into_box", 1), ("take_ons_won", 1),
        ("progressive_carries", 1), ("xt_total", 1),
    ],
    "Ailier": [
        ("goals", 1.5), ("expected_goals_non_penalty", 1.5),
        ("expected_assists", 1.5), ("key_passes", 1), ("sca", 1), ("take_ons_won", 1.5),
        ("progressive_carries", 1), ("carries_into_box", 1), ("xt_total", 1),
        ("accurate_crosses", 0.5),
    ],
    "Avant-centre": [
        ("goals", 2), ("expected_goals_non_penalty", 2), ("ShotsOnTarget", 1),
        ("touches_opp_box", 1), ("expected_assists", 1), ("key_passes", 0.5), ("sca", 0.5),
        ("aerials_won", 1), ("take_ons_won", 0.5), ("xt_total", 1),
    ],
}
# Poste précis inconnu : stats clés du grand poste, poids égaux
for _category in ("Défenseur", "Milieu", "Attaquant"):
    KEY_STATS[_category] = [(k, 1.0) for k in PLAYER_PIZZA[_category]]

# Stats défensives ajustées à la possession : une équipe qui a souvent le ballon laisse peu
# d'occasions de défendre. Valeur ramenée à ce qu'elle serait avec 50 % de possession adverse.
POSSESSION_ADJUSTED = {
    "matchstats.headers.tackles", "interceptions", "recoveries", "clearances", "shot_blocks",
    "ground_duels_won", "aerials_won",
}


def key_stats(group: str | None) -> list[tuple[str, float]]:
    return KEY_STATS.get(group or "", [])


def position_group(category: str | None, detail: str | None) -> str | None:
    return POSITION_GROUPS.get(detail or "") or category
MIN_PLAYING_TIME = 20.0


def curate(themes, groups: list[dict]) -> dict[str, dict]:
    """Choisit les stats du catalogue dans les groupes bruts de l'API."""
    out: dict[str, dict] = {}
    for theme_key, (theme_label, defs) in themes.items():
        for d in defs:
            for group in groups:
                gk = group["key"]
                ok = gk == d.source if d.source else ("advanced_" not in gk and gk != "match_events")
                stat = ok and next((s for s in group["stats"] if s["key"] == d.key), None)
                if stat:
                    out[d.key] = {
                        "label": d.label,
                        "theme": theme_label,
                        "unit": d.unit or stat.get("unit") or "per_90",
                        "value": stat.get("value"),
                        "season_total": stat.get("season_total"),
                    }
                    break
    return out


def stat_catalog() -> dict:
    def flat(themes):
        return {label: {d.key: d.label for d in defs} for _, (label, defs) in themes.items()}

    return {
        "joueurs": flat(PLAYER_THEMES),
        "clubs": {"Bilan de saison": TEAM_SUMMARY, **flat(TEAM_THEMES)},
    }


# Stats de club qui décrivent un style plutôt qu'un niveau : ni forces ni faiblesses.
TEAM_NEUTRAL = {"direct_speed", "direct_attacks", "buildup_attacks", "passes_per_sequence",
                "matchstats.headers.tackles", "interceptions", "keeper_saves", "yellow_cards",
                "red_cards", "dispossessed"}
