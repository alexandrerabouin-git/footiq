"""Données match par match : forme d'un joueur, carte de ses tirs, réseau de passes d'un club.

Repères du terrain (fournisseur) : 105 × 68 m, l'équipe attaque vers x croissant (le but adverse
est en x = 105) ; y va de 0 à 68 d'un couloir à l'autre.
"""

from functools import lru_cache

from sqlalchemy import or_, select

from app.analysis.catalog import GROUP_PLURAL
from app.analysis.data import get_dataset
from app.appearances import get_latest_player_appearances, has_player_activity
from app.config import DOMESTIC_LEAGUES
from app.models import Match, MatchPayload, Team, TeamPlayer

FORM_KEYS = {
    "minutes_played": "minutes",
    "expected_goals": "xg",
    "expected_assists": "xa",
    "goals": "goals",
    "assists": "assists",
}


def _read(fn):
    from app.db import get_database_url, get_session_factory

    with get_session_factory(get_database_url())() as session:
        return fn(session)


def _flat_stats(groups) -> dict[str, float]:
    """Stats d'une ligne de feuille de match, à plat : clé -> valeur."""
    out: dict[str, float] = {}
    for group in groups if isinstance(groups, list) else ():
        stats = group.get("stats") if isinstance(group, dict) else None
        for item in (stats or {}).values() if isinstance(stats, dict) else ():
            if not isinstance(item, dict):
                continue
            key, value = item.get("key"), (item.get("stat") or {}).get("value")
            if isinstance(key, str) and isinstance(value, (int, float)) and not isinstance(value, bool):
                out.setdefault(key, float(value))
    return out


def _player_matches(session, player_id: str, season: str, endpoints: tuple[str, ...]):
    """Matchs de championnat des clubs du joueur, avec les données demandées."""
    team_ids = set(session.scalars(select(TeamPlayer.team_id).where(
        TeamPlayer.player_id == player_id, TeamPlayer.season == season)))
    team_ids.update(get_latest_player_appearances(session, season).get(player_id, {}).get("team_ids", ()))
    if not team_ids:
        return []
    return session.execute(
        select(Match, MatchPayload.endpoint, MatchPayload.payload)
        .join(MatchPayload, Match.id == MatchPayload.match_id)
        .where(Match.season == season, Match.status == "finished",
               Match.league_key.in_(list(DOMESTIC_LEAGUES)),
               or_(Match.home_team_id.in_(team_ids), Match.away_team_id.in_(team_ids)),
               MatchPayload.endpoint.in_(endpoints), MatchPayload.availability == "available")
        .order_by(Match.match_date, Match.id)
    ).all()


def _shot_outcome(shot: dict) -> str:
    event = shot.get("event_type")
    if event == "Goal":
        return "goal"
    if event == "Post":
        return "post"
    if shot.get("is_blocked") and not shot.get("is_on_target"):
        return "blocked"
    return "on_target" if shot.get("is_on_target") else "off_target"


def _rating(match_id: str, player_id: str) -> dict:
    """Note FootIQ du match (None sous 30 minutes), joueurs de référence et poste tenu."""
    r = get_dataset().match_ratings.get((match_id, player_id)) or {}
    group = r.get("group")
    plural = {**GROUP_PLURAL, "Défenseur": "défenseurs", "Milieu": "milieux", "Attaquant": "attaquants"}
    return {"rating": r.get("rating"),
            "rating_role": plural.get(group, group.lower()) if group else None,
            "position": r.get("position")}


def player_season_detail(player_id: str) -> dict | None:
    """Forme match par match et carte des tirs du joueur."""
    ds = get_dataset()
    if player_id not in ds.players:
        return None
    return _player_season_detail(player_id, ds.loaded_at)


@lru_cache(maxsize=256)
def _player_season_detail(player_id: str, _stamp: float) -> dict:
    season = get_dataset().season

    def build(session):
        rows = _player_matches(session, player_id, season, ("player_stats", "shots"))
        teams = {t.id: t for t in session.scalars(select(Team).where(Team.id.in_(
            {r[0].home_team_id for r in rows} | {r[0].away_team_id for r in rows})))} if rows else {}
        form, shots = [], []
        for match, endpoint, payload in rows:
            data = payload.get("data") if isinstance(payload, dict) else None
            if endpoint == "player_stats" and isinstance(data, list):
                row = next((r for r in data if isinstance(r, dict)
                            and (r.get("player") or {}).get("id") == player_id), None)
                if row is None or not has_player_activity(row.get("stats")):
                    continue
                stats = _flat_stats(row.get("stats"))
                home = row.get("team_id") == match.home_team_id
                opponent = teams.get(match.away_team_id if home else match.home_team_id)
                scored, conceded = ((match.score_home, match.score_away) if home
                                    else (match.score_away, match.score_home))
                form.append({
                    "match_id": match.id, "date": match.match_date, "home": home,
                    "opponent": opponent.name if opponent else None,
                    "opponent_image_url": opponent.image_url if opponent else None,
                    "score": f"{scored}-{conceded}" if scored is not None else None,
                    "result": None if scored is None or conceded is None
                    else "W" if scored > conceded else "D" if scored == conceded else "L",
                    # une stat absente un jour de match vaut 0 (aucun tir : 0 xG)
                    **{name: stats.get(key, 0.0) for key, name in FORM_KEYS.items()},
                    # note FootIQ du match (None sous 30 minutes) et poste tenu ce jour-là
                    **_rating(match.id, player_id),
                })
            elif endpoint == "shots" and isinstance(data, dict):
                for period in data.get("periods") or []:
                    for shot in (period or {}).get("shots") or []:
                        if (shot.get("player") or {}).get("id") != player_id:
                            continue
                        if not isinstance(shot.get("x"), (int, float)):
                            continue
                        shots.append({
                            "x": shot["x"], "y": shot.get("y"),
                            "xg": shot.get("expected_goals") or 0,
                            "outcome": _shot_outcome(shot),
                            "minute": shot.get("minute"),
                            "situation": shot.get("situation"),
                            "body": shot.get("shot_type"),
                            "date": match.match_date,
                        })
        form = [f for f in form if (f.get("minutes") or 0) > 0]
        return {"form": form, "shots": shots}

    return _read(build)


def club_network(team_id: str) -> dict | None:
    ds = get_dataset()
    if team_id not in ds.clubs:
        return None
    return _club_network(team_id, ds.loaded_at)


@lru_cache(maxsize=128)
def _club_network(team_id: str, _stamp: float) -> dict:
    """Réseau de passes moyen de la saison : les onze joueurs les plus présents dans les réseaux
    de match (titulaires jusqu'au premier changement), leur position moyenne et les passes
    échangées par match entre eux."""
    season = get_dataset().season

    def build(session):
        payloads = session.scalars(
            select(MatchPayload.payload).join(Match, Match.id == MatchPayload.match_id)
            .where(Match.season == season, Match.status == "finished",
                   Match.league_key.in_(list(DOMESTIC_LEAGUES)),
                   or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
                   MatchPayload.endpoint == "advanced_network",
                   MatchPayload.availability == "available"))
        nodes: dict[str, dict] = {}
        edges: dict[tuple[str, str], float] = {}
        matches = 0
        for payload in payloads:
            data = payload.get("data") if isinstance(payload, dict) else None
            network = next((n for n in (data or {}).get("networks") or []
                            if (n.get("team") or {}).get("id") == team_id), None)
            if not network:
                continue
            matches += 1
            for node in network.get("nodes") or []:
                player = node.get("player") or {}
                if not player.get("id") or node.get("avg_x") is None:
                    continue
                acc = nodes.setdefault(player["id"], {"id": player["id"], "name": player.get("name"),
                                                      "shirt": player.get("shirt_number"),
                                                      "x": 0.0, "y": 0.0, "passes": 0, "matches": 0})
                acc["x"] += node["avg_x"]
                acc["y"] += node["avg_y"]
                acc["passes"] += node.get("passes") or 0
                acc["matches"] += 1
            for edge in network.get("edges") or []:
                a, b = (edge.get("from") or {}).get("id"), (edge.get("to") or {}).get("id")
                if a and b:
                    key = tuple(sorted((a, b)))
                    edges[key] = edges.get(key, 0) + (edge.get("passes") or 0)
        if not matches:
            return {"matches": 0, "nodes": [], "edges": []}
        chosen = sorted(nodes.values(), key=lambda n: (-n["matches"], -n["passes"]))[:11]
        ids = {n["id"] for n in chosen}
        out_nodes = [{"id": n["id"], "name": n["name"], "shirt": n["shirt"],
                      "x": round(n["x"] / n["matches"], 1), "y": round(n["y"] / n["matches"], 1),
                      "passes": round(n["passes"] / n["matches"], 1), "matches": n["matches"]}
                     for n in chosen]
        out_edges = [{"a": a, "b": b, "passes": round(total / matches, 1)}
                     for (a, b), total in edges.items() if a in ids and b in ids]
        out_edges.sort(key=lambda e: -e["passes"])
        return {"matches": matches, "nodes": out_nodes, "edges": out_edges[:30]}

    return _read(build)


def club_season_form(team_id: str) -> dict | None:
    """Matchs de championnat du club, du premier au dernier : score, résultat, xG."""
    ds = get_dataset()
    if team_id not in ds.clubs:
        return None
    return _club_season_form(team_id, ds.loaded_at)


@lru_cache(maxsize=128)
def _club_season_form(team_id: str, _stamp: float) -> dict:
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError, ProgrammingError

    ds = get_dataset()
    club = ds.clubs[team_id]

    def build(session):
        matches = session.scalars(
            select(Match)
            .where(Match.season == ds.season, Match.status == "finished",
                   Match.league_key == club.league_key,
                   or_(Match.home_team_id == team_id, Match.away_team_id == team_id))
            .order_by(Match.match_date, Match.time_utc, Match.id)
        ).all()
        if not matches:
            return {"form": []}
        teams = {t.id: t for t in session.scalars(select(Team).where(Team.id.in_(
            {m.home_team_id for m in matches} | {m.away_team_id for m in matches})))}
        xg: dict[tuple[str, str], float] = {}
        try:
            with session.begin_nested():
                for match_id, side_team, value in session.execute(
                    text("select match_id, team_id, value from analytics.stg_team_stat_values "
                         "where group_key = 'team_match_expected_goals' "
                         "and stat_key = 'expected_goals' and match_id = any(:ids)"),
                    {"ids": [m.id for m in matches]},
                ):
                    xg[(match_id, side_team)] = value
        except (ProgrammingError, OperationalError):
            pass  # sans tables dbt : la forme reste lisible, sans xG
        form = []
        for m in matches:
            home = m.home_team_id == team_id
            opponent_id = m.away_team_id if home else m.home_team_id
            opponent = teams.get(opponent_id)
            scored, conceded = (m.score_home, m.score_away) if home else (m.score_away, m.score_home)
            result = (None if scored is None or conceded is None
                      else "W" if scored > conceded else "D" if scored == conceded else "L")
            form.append({
                "match_id": m.id, "date": m.match_date, "home": home,
                "opponent": opponent.name if opponent else None,
                "opponent_image_url": opponent.image_url if opponent else None,
                "scored": scored, "conceded": conceded, "result": result,
                "xg_for": xg.get((m.id, team_id)), "xg_against": xg.get((m.id, opponent_id)),
            })
        return {"form": form}

    return _read(build)
