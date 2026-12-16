"""Page d'accueil : joueurs à la une, meilleurs par catégorie, classements, nuage de points."""

from functools import lru_cache

from app.analysis.catalog import MIN_PLAYING_TIME
from app.analysis.data import Player, get_dataset
from app.analysis.report import CLUB_STYLE
from app.analysis.roles import FAMILIES, ROLES, roles_of

GROUP_ORDER = ["Avant-centre", "Ailier", "Milieu offensif", "Milieu central", "Latéral",
               "Défenseur central"]

# Tableaux de leaders, tous ramenés à 90 minutes : (titre, stat, sous-titre, lecture).
# « goals-xg » : buts moins xG, l'efficacité au-delà des occasions.
BOARDS = [
    ("Finisseurs", "goals", "Buts par 90 min", "Ceux qui marquent le plus souvent, à temps de jeu égal."),
    ("Au-dessus de leurs xG", "goals-xg", "Buts moins xG, par 90 min",
     "Ils marquent plus que la qualité de leurs occasions ne le laisse prévoir."),
    ("Créateurs", "expected_assists", "xA par 90 min",
     "La qualité des occasions qu'ils offrent, que leurs coéquipiers marquent ou non."),
    ("Porteurs de balle", "progressive_carries", "Conduites progressives par 90 min",
     "Ils font avancer l'équipe balle au pied."),
    ("Menace créée", "xt_total", "xT par 90 min",
     "Leurs actions rapprochent le plus le ballon d'un but."),
    ("Récupérateurs", "recoveries", "Ballons récupérés par 90 min",
     "Ils rendent le ballon à leur équipe le plus souvent."),
]
PER_90_MIN_PLAYING_TIME = 40.0


def _player_card(p: Player) -> dict:
    return {"id": p.id, "name": p.name, "team": p.team, "team_id": p.team_id, "league": p.league,
            "image_url": p.image_url, "team_image_url": p.team_image_url,
            "position_detail": p.position_detail, "nationality": p.nationality, "age": p.age}


def _pct(p: Player, key: str) -> int | None:
    value = p.percentiles.get("goals" if key == "goals-xg" else key)
    return None if value is None else round(value)


def home(tier: str = "top5") -> dict:
    return _home(get_dataset().loaded_at, tier)


@lru_cache(maxsize=8)
def _home(_stamp: float, tier: str) -> dict:
    ds = get_dataset()
    regulars = [p for p in ds.players.values() if p.in_cohort and p.tier == tier]
    clubs = [c for c in ds.clubs.values() if c.tier == tier]

    # joueurs à la une : par poste, le titulaire qui incarne le mieux un rôle
    featured = []
    for group in GROUP_ORDER:
        names = [r[0] for family in FAMILIES[group] for r in ROLES[family]]
        best = None
        for p in regulars:
            if p.group != group or p.playing_time_pct < 60:
                continue
            found = roles_of(p.id)
            if found and (best is None or found[0].score > best[1][0].score):
                best = (p, found)
        if best:
            p, found = best
            scores = {r.name: r.score for r in found}
            axes = names if len(names) <= 8 else [r.name for r in found[:8]]
            featured.append({**_player_card(p), "group": group, "role": found[0].name,
                             "role_score": found[0].score,
                             "radar": [{"label": n, "value": scores.get(n, 0)} for n in axes]})

    def per_90(p: Player, key: str) -> float | None:
        if key == "goals-xg":
            goals, xg = p.stats.get("goals"), p.stats.get("expected_goals")
            if not goals or not xg or goals.get("value") is None or xg.get("value") is None:
                return None
            return goals["value"] - xg["value"]
        return (p.stats.get(key) or {}).get("value")

    boards = []
    for title, key, subtitle, reading in BOARDS:
        rows = []
        for p in regulars:
            if p.position == "Gardien" or p.playing_time_pct < PER_90_MIN_PLAYING_TIME:
                continue
            value = per_90(p, key)
            if value and value > 0:
                rows.append((value, p))
        rows.sort(key=lambda x: -x[0])
        boards.append({"title": title, "subtitle": subtitle, "reading": reading, "key": key,
                       "rows": [{**_player_card(p), "value": round(v, 2),
                                 "percentile": _pct(p, key)} for v, p in rows[:5]]})

    # identités de jeu : pour chaque axe de style, les clubs qui l'incarnent le plus
    styles = []
    for label, _low, high, key, _low_text, high_text in CLUB_STYLE:
        ranked = sorted((c for c in clubs if c.percentiles.get(key) is not None),
                        key=lambda c: -c.percentiles[key])
        if not ranked:
            continue
        styles.append({"axis": label, "title": high, "text": high_text[0].upper() + high_text[1:],
                       "clubs": [{"id": c.id, "name": c.name, "image_url": c.image_url,
                                  "league": c.league, "percentile": round(c.percentiles[key])}
                                 for c in ranked[:3]]})

    # nuage de points de l'accueil : avant-centres, xG hors penalty et buts par 90 min
    scatter = []
    for p in regulars:
        if p.group != "Avant-centre" or p.playing_time_pct < PER_90_MIN_PLAYING_TIME:
            continue
        xg = (p.stats.get("expected_goals_non_penalty") or {}).get("value")
        goals = (p.stats.get("goals") or {}).get("value")
        if xg is not None and goals is not None:
            scatter.append({**_player_card(p), "x": round(xg, 3), "y": round(goals, 3)})

    return {
        "counts": {"players": sum(1 for p in ds.players.values() if p.tier == tier),
                   "regulars": len(regulars), "clubs": len(clubs),
                   "leagues": len({c.league for c in clubs})},
        "min_playing_time": MIN_PLAYING_TIME,
        "featured": featured,
        "boards": boards,
        "styles": styles,
        "scatter": scatter,
    }
