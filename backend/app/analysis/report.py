"""Portrait d'un joueur ou d'un club : type de profil, style de jeu, niveau par domaine,
forces, faiblesses, zones occupées et profils proches.

Tout est déduit des centiles par des règles fixes : chaque phrase s'appuie sur un chiffre affiché.
"""

import math
from functools import lru_cache
from statistics import mean

from sqlalchemy import or_, select

from app.analysis.catalog import (
    LOWER_IS_BETTER,
    MIN_PLAYING_TIME,
    PLAYER_THEMES,
    TEAM_PIZZA,
    TEAM_SUMMARY,
    TEAM_THEMES,
    GROUP_PLURAL,
    POSSESSION_ADJUSTED,
    key_stats,
)
from app.analysis.data import Club, Dataset, Player, club_value, get_dataset
from app.analysis.similarity import similar_players
from app.analysis.snapshots import index_with_change, player_index
from app.analysis.meanings import CLUB_MEANING, MEANING
from app.analysis.reading import club_reading, level
from app.analysis.roles import role_of, roles_of
from app.config import TIERS

PLAYER_LABELS = {d.key: d.label for _, defs in PLAYER_THEMES.values() for d in defs}
PLAYER_UNITS = {d.key: d.unit for _, defs in PLAYER_THEMES.values() for d in defs}
TEAM_LABELS = {**TEAM_SUMMARY, **{d.key: d.label for _, defs in TEAM_THEMES.values() for d in defs}}

ZONE_LABELS = {"zone_def": "présence dans son camp", "zone_mid": "présence au milieu",
               "zone_off": "présence dans le dernier tiers", "zone_box": "présence dans la surface",
               "zone_axis": "jeu dans l'axe", "zone_wide": "jeu sur le côté", "zone_spread": "mobilité",
               "height": "taille", "same_side": "côté de son pied", "inverted": "côté opposé à son pied"}

# Domaines montrés pour chaque poste, du plus au moins caractéristique
POSITION_THEMES = {
    "Attaquant": ["finishing", "creation", "carrying", "impact", "passing", "defence"],
    "Milieu": ["creation", "passing", "carrying", "impact", "defence", "finishing"],
    "Défenseur": ["defence", "passing", "carrying", "creation", "impact"],
    "Gardien": ["goalkeeping", "passing"],
}
# Stats de volume ou de contexte : affichées, mais ni « force » ni « faiblesse »
PLAYER_NEUTRAL = {"take_ons", "was_fouled", "big_chance_missed_title", "minutes_played",
                  "expected_goals_on_target_faced", "rating_title"}
TEAM_NEUTRAL = {"direct_speed", "direct_attacks", "buildup_attacks", "passes_per_sequence",
                "matchstats.headers.tackles", "interceptions", "keeper_saves", "yellow_cards",
                "red_cards", "dispossessed"}

# Stats hors du cœur du poste : un bonus quand elles sont élevées, jamais une faiblesse
# (un attaquant n'est pas jugé sur ses dégagements, ni un défenseur central sur ses tirs).
DEFENSIVE = {"matchstats.headers.tackles", "interceptions", "recoveries", "clearances", "shot_blocks",
             "ground_duels_won", "dribbled_past"}
FINISHING = {"goals", "expected_goals", "expected_goals_non_penalty", "expected_goals_on_target_variant",
             "total_shots", "ShotsOnTarget", "touches_opp_box", "big_chance_missed_title"}
BONUS_ONLY = {
    "Attaquant": DEFENSIVE,
    "Milieu": {"clearances", "shot_blocks"},
    "Défenseur": FINISHING,
    "Gardien": {"saves", "expected_goals_on_target_faced"},
}
BONUS_THEMES = {"Attaquant": {"defence"}, "Défenseur": {"finishing"}}

# Axes de style d'un club : (libellé, côté bas, côté haut, stat, phrase basse, phrase haute)
CLUB_STYLE = [
    ("Possession", "Laisse le ballon", "Confisque le ballon", "possession_pct",
     "laisse volontiers le ballon à l'adversaire", "confisque le ballon"),
    ("Pressing", "Bloc bas", "Pressing haut", "ppda",
     "attend en bloc plutôt que de presser", "presse haut et intensément"),
    ("Territoire", "Dans son camp", "Dans le camp adverse", "field_tilt",
     "joue beaucoup dans son propre camp", "installe le jeu dans le camp adverse"),
    ("Rythme", "Construction patiente", "Jeu direct", "direct_speed",
     "construit patiemment", "attaque vite et verticalement"),
    ("Circulation", "Séquences courtes", "Longues séquences", "passes_per_sequence",
     "joue en séquences courtes", "enchaîne de longues séquences de passes"),
    ("Contre-pressing", "Récupère peu après la perte", "Récupère vite après la perte",
     "counterpress_regains_5s", "laisse souvent l'adversaire ressortir après la perte",
     "récupère très vite le ballon après l'avoir perdu"),
]


def _round(value):
    return None if value is None else round(value)


def fr(value, decimals: int = 2) -> str:
    if value is None:
        return "—"
    if isinstance(value, float) and not value.is_integer():
        text = f"{value:,.{decimals}f}"
        if decimals:
            text = text.rstrip("0").rstrip(".")
    else:
        text = f"{int(value):,}"
    return text.replace(",", " ").replace(".", ",")


def ordinal(n: int) -> str:
    return "1er" if n == 1 else f"{n}e"


def join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " et " + items[-1]


PLAYER_SUBJECTS = ("il ", "ses ", "sa ", "son ", "le jeu aérien")


def _meaning(key: str, pct: float, club: bool) -> str | None:
    pair = (CLUB_MEANING.get(key) if club else None) or MEANING.get(key)
    if not pair:
        return None
    text = pair[0] if pct >= 50 else pair[1]
    if club and key not in CLUB_MEANING and text.startswith(PLAYER_SUBJECTS):
        return None  # formulation pensée pour un joueur
    return text


# Stats presque redondantes : une seule par famille parmi les forces et faiblesses
FAMILY = {"expected_goals_non_penalty": "xg", "expected_goals": "xg", "expected_goals_open_play": "xg",
          "expected_goals_on_target": "xg", "expected_goals_on_target_variant": "xg",
          "take_ons": "dribble", "take_ons_won": "dribble", "dribbles_succeeded": "dribble",
          "goals_against": "conceded", "goals_conceded": "conceded",
          "xg_chain": "chain", "xg_buildup": "chain", "total_shots": "shots", "shots_inside_box": "shots"}


def _distinct(items: list[tuple[str, float]]) -> list[tuple[str, float]]:
    seen, out = set(), []
    for key, pct in items:
        family = FAMILY.get(key, key)
        if family not in seen:
            seen.add(family)
            out.append((key, pct))
    return out


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


# ---------------------------------------------------------------- heatmaps


def zones(heatmap: dict | None) -> dict | None:
    """Répartition des actions par tiers et par couloir (haut de la grille = couloir gauche)."""
    if not heatmap or not heatmap.get("cells"):
        return None
    L, W = heatmap["length"], heatmap["width"]
    cells = heatmap["cells"]
    total = sum(c["actions"] for c in cells) or 1

    def share(keep):
        return sum(c["actions"] for c in cells if keep(c["x"], c["y"])) / total

    thirds = {"tiers défensif": share(lambda x, _: x < L / 3),
              "tiers médian": share(lambda x, _: L / 3 <= x < 2 * L / 3),
              "tiers offensif": share(lambda x, _: x >= 2 * L / 3)}
    lanes = {"gauche": share(lambda _, y: y >= 2 * W / 3),
             "axe": share(lambda _, y: W / 3 <= y < 2 * W / 3),
             "droit": share(lambda _, y: y < W / 3)}
    return {"thirds": thirds, "lanes": lanes,
            "box": share(lambda x, y: x >= L * 0.84 and W * 0.2 <= y < W * 0.8)}


def zone_sentence(z: dict | None, subject: str) -> str | None:
    if not z:
        return None
    third, t_share = max(z["thirds"].items(), key=lambda kv: kv[1])
    lane, l_share = max(z["lanes"].items(), key=lambda kv: kv[1])
    pct = lambda v: f"{round(v * 100)} %"  # noqa: E731
    where = ("dans l'axe" if lane == "axe" else f"côté {lane}") if l_share >= 0.5 else "sur toute la largeur"
    if t_share >= 0.45:
        text = f"{subject} surtout dans le {third} ({pct(t_share)} des actions), {where}"
    else:
        text = f"{subject} sur toute la longueur du terrain, {where}"
    if l_share >= 0.5:
        text += f" ({pct(l_share)})"
    if z["box"] >= 0.08:
        text += f", avec {pct(z['box'])} des actions dans la surface adverse"
    return text + "."


def _read(fn):
    from app.db import get_database_url, get_session_factory

    with get_session_factory(get_database_url())() as session:
        return fn(session)


# ---------------------------------------------------------------- « Comment il joue »

# Phase de jeu de chaque stat : avec ou sans le ballon (gardiens : dans les buts)
WITHOUT_BALL = {
    "matchstats.headers.tackles", "interceptions", "recoveries", "clearances", "shot_blocks",
    "ground_duels_won", "aerials_won", "dribbled_past", "ppda", "high_turnovers",
    "counterpress_regains_5s", "goals_against", "goals_conceded",
}
GOALKEEPING = {"goals_prevented", "saves", "goals_conceded", "keeper_high_claim", "claims",
               "sweeper_actions", "expected_goals_on_target_faced"}


def in_words(pct: float | None, who: str) -> str:
    """Centile en mots : « parmi les 10 % meilleurs de son poste »."""
    if pct is None:
        return ""
    if pct >= 90:
        return f"parmi les 10 % meilleurs {who}"
    if pct >= 80:
        return f"parmi les 20 % meilleurs {who}"
    if pct >= 70:
        return f"dans le premier tiers {who}"
    if pct <= 10:
        return f"parmi les 10 % les plus faibles {who}"
    if pct <= 20:
        return f"parmi les 20 % les plus faibles {who}"
    if pct <= 30:
        return f"dans le dernier tiers {who}"
    return f"dans la moyenne {who}"


def _sentence(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:]


def _bullets(items: list[tuple[str, float]], meaning, who: str, limit: int) -> list[str]:
    out = []
    for key, pct in _distinct(items):
        text = meaning(key, pct)
        if text:
            out.append(f"{_sentence(text)} ({in_words(pct, who)}).")
        if len(out) == limit:
            break
    return out


def _zones_lines(z: dict | None, foot: str | None, subject: str) -> list[str]:
    if not z:
        return []
    third, t_share = max(z["thirds"].items(), key=lambda kv: kv[1])
    lane, l_share = max(z["lanes"].items(), key=lambda kv: kv[1])
    pct = lambda v: f"{round(v * 100)} %"  # noqa: E731
    where_third = {"tiers défensif": "dans son camp", "tiers médian": "au milieu du terrain",
                   "tiers offensif": "dans le dernier tiers"}[third]
    lines = []
    if t_share >= 0.45:
        line = f"{subject} surtout {where_third} ({pct(t_share)} de ses actions)"
    else:
        line = f"{subject} sur toute la longueur du terrain"
    if l_share >= 0.5:
        line += ", " + ("dans l'axe" if lane == "axe" else f"côté {lane}") + f" ({pct(l_share)})"
    else:
        line += ", sur toute la largeur"
    lines.append(line + ".")
    if z["box"] >= 0.08:
        lines.append(f"{pct(z['box'])} de ses actions ont lieu dans la surface adverse.")
    if foot in ("left", "right") and lane != "axe" and l_share >= 0.5:
        footed = "gaucher" if foot == "left" else "droitier"
        same = (foot == "left") == (lane == "gauche")
        if same:
            lines.append(f"{footed.capitalize()} qui joue côté {lane} : un profil qui déborde et centre "
                         "plutôt qu'il ne rentre dans l'axe.")
        else:
            lines.append(f"{footed.capitalize()} qui joue côté {lane} : il rentre vers l'axe sur son bon pied "
                         "pour frapper ou faire la passe.")
    return lines


def player_play(p: Player, position: str | None, role, alternatives, themes, ranked, weaknesses, z) -> list[dict]:
    who = "de son poste"
    bonus = BONUS_ONLY.get(position or "", set())
    sections = []

    # En résumé : rôle, et ce qui le distingue le plus
    intro = []
    poste = (p.position_detail or position or "joueur").lower()
    if role:
        line = f"{_sentence(poste)} au profil « {role.name} » : {role.why}"
        close = [r for r in alternatives[1:3] if r.score >= role.score - 5]
        if close:
            line += ", avec aussi des traits " + join(
                [("d'" if r.name[:1].lower() in "aeiouyéèh" else "de ") + f"« {r.name.lower()} »" for r in close])
        intro.append(line + ".")
    rated = sorted((t for t in themes if t["percentile"] is not None), key=lambda t: -t["percentile"])
    if rated and rated[0]["percentile"] >= 60:
        top = rated[0]
        intro.append(f"Son point fort : {THEME_PHRASE.get(top['label'], top['label'].lower())}, "
                     f"{in_words(top['percentile'], who)}.")
    if intro:
        sections.append({"title": "En résumé", "kind": "text", "lines": intro})

    def player_meaning(key, pct):
        return _meaning(key, pct, False)

    if position == "Gardien":
        keeping = [(k, v) for k, v in ranked if k in GOALKEEPING and v >= 70]
        feet = [(k, v) for k, v in ranked if k not in GOALKEEPING and v >= 70]
        if keeping:
            sections.append({"title": "Dans les buts", "kind": "list",
                             "lines": _bullets(keeping, player_meaning, who, 3)})
        if feet:
            sections.append({"title": "Avec le ballon", "kind": "list",
                             "lines": _bullets(feet, player_meaning, who, 3)})
    else:
        with_ball = [(k, v) for k, v in ranked if k not in WITHOUT_BALL and v >= 70]
        without = [(k, v) for k, v in ranked if k in WITHOUT_BALL and v >= 70]
        lines = _bullets(with_ball, player_meaning, who, 3)
        if lines:
            sections.append({"title": "Avec le ballon", "kind": "list", "lines": lines})
        lines = _bullets(without, player_meaning, who, 2)
        if lines:
            title = "Sans le ballon" + (" (un plus)" if any(k in bonus for k, _ in without) else "")
            sections.append({"title": title, "kind": "list", "lines": lines})
        elif position == "Attaquant":
            sections.append({"title": "Sans le ballon", "kind": "text",
                             "lines": ["Participe peu au travail défensif, ce qui est courant à son poste."]})

    zones = _zones_lines(z, p.foot, "Il joue")
    if zones:
        sections.append({"title": "Sur le terrain", "kind": "text", "lines": zones})

    weak = [(s["key"], s["percentile"]) for s in weaknesses if s["percentile"] is not None]
    lines = _bullets(weak, player_meaning, who, 3)
    if lines:
        sections.append({"title": "À travailler", "kind": "list", "lines": lines})
    return sections or [{"title": "En résumé", "kind": "text",
                         "lines": ["Pas assez de données pour décrire son jeu."]}]


def club_play(style, archetypes, ranked, weaknesses, tier: str = "top5") -> list[dict]:
    who = f"des clubs {TIERS[tier]['of']}"
    sections = []
    traits = [x["text"] for x in style if x["text"]]
    intro = ["C'est une équipe qui " + join(traits) + "." if traits else
             "Style équilibré : aucun trait marqué en possession, pressing ou rythme par rapport "
             f"aux autres clubs {TIERS[tier]['of']}."]
    sections.append({"title": "En résumé", "kind": "text", "lines": intro})

    def club_meaning(key, pct):
        return _meaning(key, pct, True)

    with_ball = [(k, v) for k, v in ranked if k not in WITHOUT_BALL and v >= 70]
    without = [(k, v) for k, v in ranked if k in WITHOUT_BALL and v >= 70]
    lines = _bullets(with_ball, club_meaning, who, 3)
    if lines:
        sections.append({"title": "Avec le ballon", "kind": "list", "lines": lines})
    lines = _bullets(without, club_meaning, who, 3)
    if lines:
        sections.append({"title": "Sans le ballon", "kind": "list", "lines": lines})
    weak = [(s["key"], s["percentile"]) for s in weaknesses if s["percentile"] is not None]
    lines = _bullets(weak, club_meaning, who, 3)
    if lines:
        sections.append({"title": "À surveiller", "kind": "list", "lines": lines})
    return sections


# ---------------------------------------------------------------- joueurs


def _player_stat(p: Player, key: str) -> dict:
    s = p.stats.get(key) or {}
    return {"key": key, "label": PLAYER_LABELS.get(key, key), "unit": s.get("unit"),
            "value": s.get("value"), "season_total": s.get("season_total"),
            "adjusted": s.get("adjusted"),
            "percentile": _round(p.percentiles.get(key)), "lower_is_better": key in LOWER_IS_BETTER}


def _themes(entity_pcts: dict, theme_keys: list[str], themes: dict, neutral: set, stat_row) -> list[dict]:
    out = []
    for theme_key in theme_keys:
        label, defs = themes[theme_key]
        rows = [stat_row(d.key) for d in defs]
        rows = [r for r in rows if r["value"] is not None]
        scored = [entity_pcts[r["key"]] for r in rows if r["key"] in entity_pcts and r["key"] not in neutral]
        if not rows:
            continue
        avg = mean(scored) if scored else None
        out.append({"key": theme_key, "label": label, "percentile": _round(avg), "level": level(avg),
                    "stats": rows})
    return out


def _usage(pct: float) -> tuple[str, str]:
    if pct >= 85:
        return "Pilier", "Il joue quasiment toutes les minutes"
    if pct >= 65:
        return "Titulaire", "C'est un titulaire régulier"
    if pct >= 45:
        return "Titulaire en alternance", "Il alterne titularisations et entrées en jeu"
    if pct >= MIN_PLAYING_TIME:
        return "Joueur de rotation", "Il est surtout utilisé en rotation"
    return "Peu utilisé", "Il joue peu"


# Domaine de jeu dans une phrase (« son jeu repose sur la création »)
THEME_PHRASE = {"Finition": "la finition", "Création": "la création", "Passes": "la passe",
                "Balle au pied": "le jeu balle au pied", "Impact": "la menace qu'il crée",
                "Défense": "le travail défensif", "Gardien": "le jeu de gardien"}


def _rank(values: list[float], mine: float | None, lower_is_better: bool = False) -> int | None:
    """Rang de `mine` dans `values` (1 = meilleur, ex aequo au même rang)."""
    if mine is None:
        return None
    return 1 + sum(1 for v in values if (v < mine if lower_is_better else v > mine))


def _months_left(iso: str | None) -> int | None:
    from datetime import date

    if not iso:
        return None
    end = date.fromisoformat(iso[:10])
    today = date.today()
    months = (end.year - today.year) * 12 + end.month - today.month
    return months if months >= 0 else None


def _player_highlights(ds: Dataset, p: Player, season: dict) -> dict:
    """Repères chiffrés pour rendre la fiche parlante : rangs dans le club, le poste et le niveau
    de ligue (les clés `top5_rank` désignent le rang dans ce niveau)."""
    everyone = [o for o in ds.players.values() if o.tier == p.tier]
    teammates = [o for o in everyone if o.team_id and o.team_id == p.team_id]
    peers = [o for o in everyone if o.in_cohort and o.group == p.group]

    def total(o: Player, key: str):
        return (o.stats.get(key) or {}).get("season_total")

    out: dict = {}
    for key in ("goals", "assists"):
        mine = total(p, key)
        if mine is None:
            continue
        out[key] = {
            "per_90": (p.stats.get(key) or {}).get("value"),
            "team_rank": _rank([total(o, key) or 0 for o in teammates], mine),
            "top5_rank": _rank([total(o, key) or 0 for o in everyone], mine),
        }
    club = ds.clubs.get(p.team_id or "")
    goals = total(p, "goals")
    if club and club.summary.get("goals_for") and goals is not None:
        out["goal_share"] = round(goals / club.summary["goals_for"] * 100)
    rating = (p.stats.get("rating_title") or {}).get("value")
    ratings = [r for o in peers if (r := (o.stats.get("rating_title") or {}).get("value")) is not None]
    if rating is not None and ratings:
        out["rating"] = {"group_rank": _rank(ratings, rating), "group_size": len(ratings)}
    if p.market_value_eur:
        values = [o.market_value_eur for o in everyone if o.market_value_eur]  # même niveau
        group_values = [o.market_value_eur for o in everyone if o.market_value_eur and o.group == p.group]
        out["value"] = {"top5_rank": _rank(values, p.market_value_eur),
                        "group_rank": _rank(group_values, p.market_value_eur)}
    out["contract_months"] = _months_left(p.contract_until)
    out["team_matches"] = club.matches if club else None
    return out


def player_card(player_id: str) -> dict | None:
    """Carte compacte d'un joueur : identité, rôle, indice de niveau et trois points forts."""
    p = get_dataset().players.get(player_id)
    if p is None:
        return None
    role = role_of(p.id)
    top = sorted(((k, v) for k, v in p.percentiles.items() if k in PLAYER_LABELS
                  and k not in PLAYER_NEUTRAL and k in dict(key_stats(p.group))),
                 key=lambda kv: -kv[1])[:3]
    index = player_index(p)
    return {"id": p.id, "name": p.name, "image_url": p.image_url, "team": p.team,
            "team_id": p.team_id, "team_image_url": p.team_image_url, "league": p.league,
            "tier": p.tier, "position_detail": p.position_detail or p.position, "age": p.age,
            "market_value_eur": p.market_value_eur, "contract_until": p.contract_until,
            "playing_time_pct": p.playing_time_pct, "minutes": p.minutes,
            "role": role.name if role else None, "index": round(index) if index is not None else None,
            "top": [{"key": k, "label": PLAYER_LABELS.get(k, k), "percentile": round(v)} for k, v in top]}


def player_season(player_id: str, season: str) -> dict | None:
    from app.player_stats import get_player_season_stats

    return _read(lambda session: get_player_season_stats(session, player_id, season))


def player_report(player_id: str) -> dict | None:
    ds = get_dataset()
    return _player_report(player_id, ds.loaded_at)


@lru_cache(maxsize=512)
def _player_report(player_id: str, _stamp: float) -> dict | None:
    ds: Dataset = get_dataset()
    p = ds.players.get(player_id)
    if p is None:
        return None
    season = player_season(player_id, ds.season) or {}
    position = p.position
    group = p.group
    reference = ("position", position) if group == position and position != "Gardien" else ("group", group)
    cohort_size = sum(1 for o in ds.players.values() if o.in_cohort and o.tier == p.tier and (
        o.position == position if reference[0] == "position" else o.group == group))
    cohort_label = GROUP_PLURAL.get(group or "", "joueurs")
    role = role_of(p.id)
    # Pas de note globale : elle dépendrait de poids subjectifs sur la façon de jouer.
    key_rows = [_player_stat(p, k) for k, _ in key_stats(group)]
    adjusted = bool(p.team_possession) and any("adjusted" in (p.stats.get(k) or {}) for k in POSSESSION_ADJUSTED)

    themes = _themes(p.percentiles, POSITION_THEMES.get(position or "", []), PLAYER_THEMES,
                     PLAYER_NEUTRAL, lambda k: _player_stat(p, k))
    scored = {k: v for k, v in p.percentiles.items()
              if k not in PLAYER_NEUTRAL and any(k in [s["key"] for s in t["stats"]] for t in themes)}
    ranked = sorted(scored.items(), key=lambda kv: -kv[1])

    def detail(key: str, pct: float) -> dict:
        return {**_player_stat(p, key), "meaning": _meaning(key, pct, False)}

    strengths = [detail(k, v) for k, v in _distinct(ranked) if v >= 75][:6]
    bonus = BONUS_ONLY.get(position or "", set())
    weaknesses = [detail(k, v) for k, v in _distinct(list(reversed(ranked)))
                  if v <= 30 and k not in bonus][:4]

    z = zones(season.get("heatmap"))
    usage_label, usage_text = _usage(p.playing_time_pct)

    # --- résumé
    poste = (p.position_detail or position or "joueur").lower()
    summary = []
    who = f"{p.name}" + (f", {p.age} ans," if p.age else "")
    where = f" à {p.team}" if p.team else ""
    league = f" ({p.league})" if p.league else ""
    line = f"{who} joue {poste}{where}{league}"
    if p.secondary_detail and p.secondary_detail != p.position_detail:
        line += f" et peut aussi évoluer {p.secondary_detail.lower()}"
    summary.append(line + ".")
    alternatives = roles_of(p.id)
    if role:
        line = f"Son profil correspond d'abord au rôle « {role.name} » ({role.why}, correspondance {role.score}/100)"
        close = [r for r in alternatives[1:3] if r.score >= role.score - 5]
        if close:
            line += ", avec aussi des traits de " + join([f"« {r.name.lower()} »" for r in close])
        summary.append(line + ".")
    starts = season.get("starts")
    summary.append(f"{usage_text} : {fr(p.playing_time_pct, 0)} % des minutes de son club"
                   f" ({fr(p.minutes)} min" + (f", {plural(starts, 'titularisation')}" if starts is not None else "")
                   + f" en {p.matches} matchs).")
    if adjusted and position != "Gardien":
        summary.append(f"Contexte : son équipe a {fr(p.team_possession, 0)} % de possession en moyenne. "
                       "Ses stats défensives sont ajustées en conséquence : une équipe qui a souvent le "
                       "ballon laisse moins d'occasions de défendre.")
    if not p.in_cohort:
        summary.append(f"Attention : sous les {fr(MIN_PLAYING_TIME, 0)} % de temps de jeu, ses chiffres reposent "
                       "sur peu de minutes ; ils sont situés par rapport aux joueurs réguliers du poste.")

    play = player_play(p, position, role, alternatives, themes, ranked, weaknesses, z)

    similar = similar_players(p, 6)
    similar_by_tier = {tier: similar_players(p, 6, tier) for tier in ("top5", "tremplin", "d2")}

    return {
        "kind": "player",
        "tier": p.tier, "tier_label": TIERS[p.tier]["label"], "tier_of": TIERS[p.tier]["of"],
        "similar_by_tier": similar_by_tier,
        "id": p.id, "name": p.name, "image_url": p.image_url,
        "team": p.team, "team_id": p.team_id, "team_image_url": p.team_image_url, "league": p.league,
        "position": position, "position_detail": p.position_detail, "secondary_detail": p.secondary_detail,
        "age": p.age, "nationality": p.nationality, "foot": p.foot, "height_cm": p.height_cm,
        "market_value_eur": p.market_value_eur, "contract_until": p.contract_until,
        "minutes": p.minutes, "matches": p.matches, "starts": starts,
        "playing_time_pct": p.playing_time_pct, "in_cohort": p.in_cohort,
        "cohort_size": cohort_size, "cohort_label": cohort_label,
        **index_with_change(p),
        "goals": season.get("goals_total"), "assists": season.get("assists_total"),
        "highlights": _player_highlights(ds, p, season),
        "average_rating": season.get("average_rating"),
        "level": None,
        "key_stats": key_rows,
        "context": {"team_possession": round(p.team_possession, 1) if p.team_possession else None,
                    "adjusted": adjusted},
        "usage": usage_label,
        "role": {"name": role.name, "why": role.why, "score": role.score, "size": role.size,
                 "traits": [ZONE_LABELS.get(k) or PLAYER_LABELS.get(k, k) for k in role.traits]}
        if role else None,
        "archetypes": [{"name": r.name, "why": r.why, "score": r.score} for r in alternatives[:4]],
        "summary": summary,
        "play": play,
        "themes": themes,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "similar": similar,
        "heatmap": season.get("heatmap"),
    }


# ---------------------------------------------------------------- clubs


def _club_stat(c: Club, key: str) -> dict:
    s = c.stats.get(key) or {}
    unit = "total" if key in TEAM_SUMMARY else s.get("unit")
    value = c.summary.get(key) if key in TEAM_SUMMARY else s.get("value")
    return {"key": key, "label": TEAM_LABELS.get(key, key), "unit": unit, "value": value,
            "per_match": club_value(c, key), "percentile": _round(c.percentiles.get(key)),
            "lower_is_better": key in LOWER_IS_BETTER}


def _similar_clubs(ds: Dataset, club: Club, limit: int = 5) -> list[tuple[Club, float]]:
    keys = [k for k in TEAM_PIZZA if k in club.percentiles]
    t = [club.percentiles[k] - 50 for k in keys]
    tn = math.sqrt(sum(x * x for x in t)) or 1
    out = []
    for o in ds.clubs.values():
        if o.tier != club.tier or o.id == club.id or not all(k in o.percentiles for k in keys):
            continue
        v = [o.percentiles[k] - 50 for k in keys]
        vn = math.sqrt(sum(x * x for x in v)) or 1
        out.append((o, sum(a * b for a, b in zip(t, v)) / (tn * vn)))
    out.sort(key=lambda x: -x[1])
    return out[:limit]


def key_stats_table(tier: str = "top5") -> dict:
    """Stats clés de chaque poste et centiles de chaque joueur, pour l'onglet Profil (pizza)."""
    return _key_stats_table(get_dataset().loaded_at, tier)


@lru_cache(maxsize=8)
def _key_stats_table(_stamp: float, tier: str) -> dict:
    from app.analysis.catalog import KEY_STATS

    ds = get_dataset()
    sizes: dict[str, int] = {}
    players = {}
    # toutes les stats clés de tous les postes : comparer un ailier et un avant-centre reste possible
    every_key = list(dict.fromkeys(k for weights in KEY_STATS.values() for k, _ in weights))
    for p in ds.players.values():
        group = p.group
        if not group or group not in KEY_STATS or p.tier != tier:
            continue
        if p.in_cohort:
            sizes[group] = sizes.get(group, 0) + 1
        players[p.id] = {
            "group": group,
            "index": None if (score := player_index(p)) is None else round(score),
            "stats": {k: [None if p.stats[k]["value"] is None else round(p.stats[k]["value"], 3),
                          _round(p.percentiles.get(k))]
                      for k in every_key if k in p.stats},
        }
    groups = {}
    for group, weights in KEY_STATS.items():
        total = sum(w for _, w in weights)
        reference = sizes.get(group, 0)
        if group in ("Défenseur", "Milieu", "Attaquant"):  # comparés à tout le grand poste
            reference = sum(1 for p in ds.players.values()
                            if p.in_cohort and p.position == group and p.tier == tier)
        groups[group] = {
            "plural": GROUP_PLURAL.get(group, group),
            "size": reference,
            "stats": [{"key": k, "label": PLAYER_LABELS.get(k, k), "weight": w,
                       "share": round(w / total * 100), "unit": PLAYER_UNITS.get(k),
                       "lower_is_better": k in LOWER_IS_BETTER, "adjusted": k in POSSESSION_ADJUSTED}
                      for k, w in weights],
        }
    return {"groups": groups, "players": players}


def club_report(team_id: str) -> dict | None:
    ds = get_dataset()
    return _club_report(team_id, ds.loaded_at)


@lru_cache(maxsize=128)
def _club_report(team_id: str, _stamp: float) -> dict | None:
    ds: Dataset = get_dataset()
    c = ds.clubs.get(team_id)
    if c is None:
        return None
    s = c.summary
    league_clubs = sorted((o for o in ds.clubs.values() if o.league == c.league),
                          key=lambda o: (-o.summary["points"], -(o.summary["goals_for"] - o.summary["goals_against"]),
                                         -o.summary["goals_for"]))
    rank = next(i for i, o in enumerate(league_clubs, 1) if o.id == c.id)
    lecture = club_reading(c.percentiles, TEAM_LABELS, TEAM_PIZZA)
    overall = lecture.get("niveau_global_profil_cle") or {}

    theme_order = ["attack", "creation", "possession", "territory", "defence"]
    themes = _themes(c.percentiles, theme_order, TEAM_THEMES, TEAM_NEUTRAL, lambda k: _club_stat(c, k))
    results = [_club_stat(c, k) for k in ("points", "goals_for", "goals_against")]
    res_scores = [r["percentile"] for r in results if r["percentile"] is not None]
    themes.insert(0, {"key": "results", "label": "Résultats",
                      "percentile": _round(mean(res_scores)) if res_scores else None,
                      "level": level(mean(res_scores)) if res_scores else None,
                      "stats": results + [_club_stat(c, k) for k in ("wins", "draws", "losses")]})

    style = []
    for label, low_label, high_label, key, low_text, high_text in CLUB_STYLE:
        pct = c.percentiles.get(key)
        if pct is None:
            continue
        stat = _club_stat(c, key)
        style.append({"label": label, "low": low_label, "high": high_label, "key": key,
                      "percentile": round(pct), "value": stat["value"], "unit": stat["unit"],
                      "text": high_text if pct >= 65 else low_text if pct <= 35 else None})

    scored = {k: v for k, v in c.percentiles.items() if k not in TEAM_NEUTRAL and k in TEAM_LABELS
              and k not in ("wins", "draws", "losses")}
    ranked = sorted(scored.items(), key=lambda kv: -kv[1])

    def detail(key: str, pct: float) -> dict:
        return {**_club_stat(c, key), "meaning": _meaning(key, pct, True)}

    strengths = [detail(k, v) for k, v in _distinct(ranked) if v >= 75][:6]
    weaknesses = [detail(k, v) for k, v in _distinct(list(reversed(ranked))) if v <= 30][:4]

    # effectif : joueurs les plus utilisés, avec leur rôle
    squad = [p for p in ds.players.values() if p.team_id == c.id]
    key_players = []
    for p in sorted((p for p in squad if p.in_cohort), key=lambda p: -p.minutes):
        role = role_of(p.id)
        key_players.append({"id": p.id, "name": p.name, "image_url": p.image_url,
                            "position": p.position, "position_detail": p.position_detail, "age": p.age,
                            "role": role.name if role else None,
                            "playing_time_pct": round(p.playing_time_pct)})
    key_players = key_players[:11]

    def leader(key: str, label: str):
        best = max(squad, key=lambda p: (p.stats.get(key) or {}).get("season_total") or 0, default=None)
        value = (best.stats.get(key) or {}).get("season_total") if best else None
        return {"label": label, "id": best.id, "name": best.name, "image_url": best.image_url,
                "value": value} if value else None

    leaders = [x for x in (leader("goals", "Meilleur buteur"), leader("assists", "Meilleur passeur"))
               if x]
    most_used = max(squad, key=lambda p: p.minutes, default=None)
    if most_used:
        leaders.append({"label": "Le plus utilisé", "id": most_used.id, "name": most_used.name,
                        "image_url": most_used.image_url, "value": most_used.minutes, "unit": "min"})


    # --- résumé
    summary = [f"{c.name} est {ordinal(rank)} de {c.league} avec {s['points']} points en {c.matches} matchs "
               f"({plural(s['wins'], 'victoire')}, {plural(s['draws'], 'nul')}, {plural(s['losses'], 'défaite')}), "
               f"{s['goals_for']} buts marqués et {s['goals_against']} encaissés."]

    play = club_play(style, lecture.get("profils_de_jeu", []), ranked, weaknesses, c.tier)

    return {
        "kind": "club",
        "tier": c.tier, "tier_label": TIERS[c.tier]["label"], "tier_of": TIERS[c.tier]["of"],
        "id": c.id, "name": c.name, "image_url": c.image_url, "league": c.league,
        "rank": rank, "league_size": len(league_clubs), "matches": c.matches, **s,
        "level": None,
        "cohort_size": sum(1 for o in ds.clubs.values() if o.tier == c.tier),
        "highlights": {
            "points_per_match": round(s["points"] / c.matches, 2) if c.matches else None,
            "goal_difference": s["goals_for"] - s["goals_against"],
            "goals_for_per_match": round(s["goals_for"] / c.matches, 2) if c.matches else None,
            "goals_against_per_match": round(s["goals_against"] / c.matches, 2) if c.matches else None,
            "attack_league_rank": _rank([o.summary["goals_for"] for o in league_clubs], s["goals_for"]),
            "attack_top5_rank": _rank([o.summary["goals_for"] for o in ds.clubs.values()
                                       if o.tier == c.tier], s["goals_for"]),
            "defence_league_rank": _rank([o.summary["goals_against"] for o in league_clubs],
                                         s["goals_against"], lower_is_better=True),
            "defence_top5_rank": _rank([o.summary["goals_against"] for o in ds.clubs.values()
                                        if o.tier == c.tier],
                                       s["goals_against"], lower_is_better=True),
        },
        "archetypes": [{"name": a["profil"], "why": a["explication"]} for a in lecture.get("profils_de_jeu", [])],
        "style": style,
        "summary": summary,
        "play": play,
        "themes": themes,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "key_players": key_players,
        "leaders": leaders,
        "similar": [{"id": o.id, "name": o.name, "league": o.league, "image_url": o.image_url,
                     "score": max(0, round(score * 100))} for o, score in _similar_clubs(ds, c)],
        "heatmap": None,
    }
