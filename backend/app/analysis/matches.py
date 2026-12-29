"""Matchs : liste par championnat et fiche d'un match (récap, compos, stats des équipes et
de chaque joueur, note FootIQ). Tout vient des réponses PitchAPI stockées (match_payloads)."""

from functools import lru_cache

from sqlalchemy import select

from app.analysis.catalog import GROUP_PLURAL, PLAYER_THEMES
from app.analysis.data import get_dataset
from app.appearances import has_player_activity
from app.config import DOMESTIC_LEAGUES
from app.models import Match, MatchPayload, Team

ENDPOINTS = ("summary", "lineups", "events", "team_stats", "player_stats",
             "advanced_player_stats")

# Stats d'équipe affichées dans le récap : (clé PitchAPI, libellé, plus haut = mieux)
TEAM_MATCH_STATS = [
    ("BallPossesion", "Possession", "percent"),
    ("expected_goals", "xG", "decimal"),
    ("total_shots", "Tirs", None),
    ("ShotsOnTarget", "Tirs cadrés", None),
    ("big_chance", "Grosses occasions", None),
    ("touches_opp_box", "Touches dans la surface adverse", None),
    ("corners", "Corners", None),
    ("passes", "Passes", None),
    ("accurate_passes", "Passes réussies", None),
    ("long_balls_accurate", "Longs ballons réussis", None),
    ("accurate_crosses", "Centres réussis", None),
    ("dribbles_succeeded", "Dribbles réussis", None),
    ("duel_won", "Duels gagnés", None),
    ("aerials_won", "Duels aériens gagnés", None),
    ("matchstats.headers.tackles", "Tacles", None),
    ("interceptions", "Interceptions", None),
    ("clearances", "Dégagements", None),
    ("keeper_saves", "Arrêts", None),
    ("fouls", "Fautes", None),
    ("Offsides", "Hors-jeu", None),
    ("yellow_cards", "Cartons jaunes", None),
    ("red_cards", "Cartons rouges", None),
    ("physical_metrics_distance_covered", "Distance parcourue", "km"),
]

ADVANCED_FAMILIES = ("possession_value", "passing", "carrying", "creation", "defending",
                     "goalkeeping")


def _read(fn):
    from app.db import get_database_url, get_session_factory

    with get_session_factory(get_database_url())() as session:
        return fn(session)


def _team(t: Team | None) -> dict | None:
    return {"id": t.id, "name": t.name, "image_url": t.image_url} if t else None


# ------------------------------------------------------------------ liste


def match_list(league: str) -> dict:
    ds = get_dataset()
    return _match_list(league, ds.season, ds.loaded_at)


@lru_cache(maxsize=64)
def _match_list(league: str, season: str, _stamp: float) -> dict:
    def build(session):
        matches = session.scalars(select(Match).where(
            Match.league_key == league, Match.season == season, Match.status == "finished",
        ).order_by(Match.match_date.desc(), Match.time_utc.desc(), Match.id)).all()
        ids = {m.home_team_id for m in matches} | {m.away_team_id for m in matches}
        teams = {t.id: t for t in session.scalars(select(Team).where(Team.id.in_(ids)))} if ids else {}
        # la journée n'est souvent que dans le résumé du match
        rounds = {mid: ((payload or {}).get("data") or {}).get("round_name")
                  for mid, payload in session.execute(
                      select(MatchPayload.match_id, MatchPayload.payload).where(
                          MatchPayload.match_id.in_([m.id for m in matches]),
                          MatchPayload.endpoint == "summary"))} if matches else {}
        return {
            "league": league,
            "league_name": DOMESTIC_LEAGUES[league]["name"],
            "matches": [{
                "id": m.id, "date": m.match_date, "time_utc": m.time_utc,
                "round": m.round_name or rounds.get(m.id),
                "home": _team(teams.get(m.home_team_id)), "away": _team(teams.get(m.away_team_id)),
                "score_home": m.score_home, "score_away": m.score_away,
            } for m in matches],
        }

    return _read(build)


# ------------------------------------------------------------------ fiche d'un match


def _number(text) -> float | None:
    """« 652 (91%) » -> 652 ; « 1.44 » -> 1.44."""
    if isinstance(text, (int, float)):
        return float(text)
    if not isinstance(text, str) or not text.strip():
        return None
    try:
        return float(text.split()[0].replace(",", "."))
    except ValueError:
        return None


def _team_stats(payload) -> list[dict]:
    periods = ((payload or {}).get("data") or {}).get("periods") or []
    full = next((p for p in periods if p.get("period") == "All"), None)
    items = {}
    for group in (full or {}).get("groups") or []:
        for item in group.get("items") or []:
            items.setdefault(item.get("key"), item)
    rows = []
    for key, label, unit in TEAM_MATCH_STATS:
        item = items.get(key)
        if not item:
            continue
        home, away = _number(item.get("home")), _number(item.get("away"))
        if home is None and away is None:
            continue
        if unit == "km":
            home = None if home is None else round(home / 1000, 1)
            away = None if away is None else round(away / 1000, 1)
        rows.append({"key": key, "label": label, "unit": unit, "home": home, "away": away,
                     "home_text": item.get("home"), "away_text": item.get("away")})
    return rows


def _player_rows(player_payload, advanced_payload) -> dict[str, dict]:
    """Stats brutes de chaque joueur : groupe -> clé -> (valeur, total)."""
    out: dict[str, dict] = {}
    for row in ((player_payload or {}).get("data") or []):
        if not isinstance(row, dict):
            continue
        pid = (row.get("player") or {}).get("id")
        if not pid or not has_player_activity(row.get("stats")):
            continue
        groups: dict[str, dict] = {}
        for group in row.get("stats") or []:
            if not isinstance(group, dict) or not isinstance(group.get("stats"), dict):
                continue
            g = groups.setdefault(group.get("key") or "", {})
            for item in group["stats"].values():
                stat = (item or {}).get("stat") or {}
                key, value = (item or {}).get("key"), stat.get("value")
                if (isinstance(key, str) and key and key != "rating_title"
                        and isinstance(value, (int, float)) and not isinstance(value, bool)):
                    total = stat.get("total")
                    g.setdefault(key, (float(value), total if isinstance(total, (int, float)) else None))
        out[pid] = {"player": row.get("player") or {}, "team_id": row.get("team_id"), "groups": groups}
    advanced = ((advanced_payload or {}).get("data") or {}).get("players") or []
    for row in advanced:
        pid = ((row or {}).get("player") or {}).get("id")
        if pid not in out:
            continue
        for family in ADVANCED_FAMILIES:
            values = row.get(family)
            if not isinstance(values, dict):
                continue
            g = out[pid]["groups"].setdefault(f"advanced_{family}", {})
            for key, value in values.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    g.setdefault(key, (float(value), None))
    return out


def _curated(groups: dict[str, dict]) -> list[dict]:
    """Stats du catalogue, prises dans le même groupe que sur le reste du site."""
    themes = []
    for _, (label, defs) in PLAYER_THEMES.items():
        stats = []
        for d in defs:
            if d.key == "minutes_played":
                continue
            found = None
            for gk, g in groups.items():
                ok = gk == d.source if d.source else ("advanced_" not in gk and gk != "match_events")
                if ok and d.key in g:
                    found = g[d.key]
                    break
            if found is None:
                continue
            value, total = found
            stats.append({"key": d.key, "label": d.label, "value": round(value, 2),
                          "total": total, "unit": d.unit if d.unit == "percent" else None})
        # un thème tout à zéro (le jeu au pied d'un gardien, les tirs d'un défenseur)
        # n'apprend rien sur le match : on ne l'affiche pas
        if any(st["value"] or st["total"] for st in stats):
            themes.append({"label": label, "stats": stats})
    return themes


def _flat(groups: dict[str, dict], key: str) -> float:
    for gk, g in groups.items():
        if not gk.startswith("advanced_") and key in g:
            return g[key][0]
    return 0.0


def _scores_before(events: list[dict], home_team_id, final_home, final_away) -> list[dict]:
    """Ramène le score des buts à la convention « score d'avant le but ».

    Jusqu'au 22/12/2026, PitchAPI donnait le score d'avant chaque but ; depuis la synchro du
    29/12, il donne le score d'après. On reconnaît la seconde convention à deux signes : chaque
    but a déjà au moins un but au compteur de l'équipe qui en profite, et le dernier porte le
    score final. Dans ce cas, on retire ce but du score de l'équipe qui en profite (team_id,
    même pour un but contre son camp)."""
    goals = [e for e in events if e.get("event_type") == "goal"
             and isinstance(e.get("score_home"), int) and isinstance(e.get("score_away"), int)]
    if not goals or final_home is None:
        return events

    def side(e):
        return "score_home" if e.get("team_id") == home_team_id else "score_away"

    after = (all(e[side(e)] >= 1 for e in goals)
             and (goals[-1]["score_home"], goals[-1]["score_away"]) == (final_home, final_away))
    if not after:
        return events
    out = []
    for e in events:
        if e in goals:
            e = {**e, side(e): e[side(e)] - 1}
        out.append(e)
    return out


def _cancelled_goals(events: list[dict], final_home, final_away) -> set[int]:
    """Buts qui n'ont pas changé le score (doublons, buts annulés) : PitchAPI donne le score
    d'avant chaque but, le score d'après est celui d'avant le but suivant (ou le score final)."""
    goals = [i for i, e in enumerate(events) if e.get("event_type") == "goal"]
    out = set()
    for n, i in enumerate(goals):
        before = (events[i].get("score_home"), events[i].get("score_away"))
        if None in before:
            continue
        after = ((events[goals[n + 1]].get("score_home"), events[goals[n + 1]].get("score_away"))
                 if n + 1 < len(goals) else (final_home, final_away))
        if after == before:
            out.add(i)
    return out


def match_detail(match_id: str) -> dict | None:
    ds = get_dataset()
    return _match_detail(match_id, ds.loaded_at)


@lru_cache(maxsize=128)
def _match_detail(match_id: str, _stamp: float) -> dict | None:
    ds = get_dataset()

    def build(session):
        match = session.get(Match, match_id)
        if match is None or match.league_key not in DOMESTIC_LEAGUES:
            return None
        payloads = dict(session.execute(select(MatchPayload.endpoint, MatchPayload.payload).where(
            MatchPayload.match_id == match_id, MatchPayload.endpoint.in_(ENDPOINTS),
            MatchPayload.availability == "available")).all())
        teams = {t.id: t for t in session.scalars(select(Team).where(
            Team.id.in_([match.home_team_id, match.away_team_id])))}
        summary = (payloads.get("summary") or {}).get("data") or {}
        lineups = (payloads.get("lineups") or {}).get("data") or {}
        events = ((payloads.get("events") or {}).get("data") or {}).get("events") or []
        players = _player_rows(payloads.get("player_stats"), payloads.get("advanced_player_stats"))

        # événements : buts, cartons, remplacements
        timeline, goals, assists, cards, sub_in, sub_out = [], {}, {}, {}, {}, {}
        # score après chaque but (celui de PitchAPI est le score d'avant). Pour un but contre
        # son camp, team_id est déjà l'équipe qui en profite.
        running = {"home": 0, "away": 0}
        ordered = sorted(events, key=lambda e: ((e.get("minute") or 0), e.get("minute_added") or 0))
        ordered = _scores_before(ordered, match.home_team_id, match.score_home, match.score_away)
        cancelled = _cancelled_goals(ordered, match.score_home, match.score_away)
        for index, e in enumerate(ordered):
            if index in cancelled:
                continue
            kind = e.get("event_type")
            who = e.get("player") or {}
            side = "home" if e.get("team_id") == match.home_team_id else "away"
            minute = e.get("minute")
            item = {"type": kind, "minute": minute, "added": e.get("minute_added") or 0,
                    "side": side, "player": who.get("name"), "player_id": who.get("id")}
            if kind == "goal":
                own_goal = bool(e.get("is_own_goal"))
                # repart du score d'avant fourni : un but absent des événements ne décale pas
                # la suite
                if isinstance(e.get("score_home"), int) and isinstance(e.get("score_away"), int):
                    running = {"home": e["score_home"], "away": e["score_away"]}
                running[side] += 1
                item.update(penalty=bool(e.get("is_penalty")), own_goal=own_goal,
                            score=f"{running['home']}-{running['away']}")
                assist = e.get("assist_player") or e.get("assist") or {}
                if isinstance(assist, dict) and assist.get("name"):
                    item["assist"] = assist.get("name")
            elif kind in ("yellowcard", "redcard"):
                if who.get("id"):
                    cards[who["id"]] = "red" if kind == "redcard" else cards.get(who["id"], "yellow")
            elif kind == "substitution":
                incoming = e.get("sub_in_player") or {}
                item.update(player_in=incoming.get("name"), player_in_id=incoming.get("id"))
                if who.get("id"):
                    sub_out[who["id"]] = minute
                if incoming.get("id"):
                    sub_in[incoming["id"]] = minute
            else:
                continue
            timeline.append(item)
        # buts et passes de chaque joueur : ses stats du match, plus sûres que les événements
        for pid, p in players.items():
            g, a = int(_flat(p["groups"], "goals")), int(_flat(p["groups"], "assists"))
            if g:
                goals[pid] = g
            if a:
                assists[pid] = a

        def person(entry: dict, started: bool) -> dict:
            pid = entry.get("player_id")
            stats = players.get(pid)
            rating = ds.match_ratings.get((match_id, pid))
            known = ds.players.get(pid)
            return {
                "id": pid, "name": entry.get("name"), "shirt": entry.get("shirt_number"),
                "captain": bool(entry.get("is_captain")),
                "x": entry.get("pitch_x"), "y": entry.get("pitch_y"),
                "started": started,
                "played": stats is not None,
                "minutes": _flat(stats["groups"], "minutes_played") if stats else 0,
                "rating": rating.get("rating") if rating else None,
                "goals": goals.get(pid, 0), "assists": assists.get(pid, 0),
                "card": cards.get(pid), "sub_in": sub_in.get(pid), "sub_out": sub_out.get(pid),
                "image_url": known.image_url if known else None,
                "in_app": known is not None,
            }

        sides = {}
        for side, team_id in (("home", match.home_team_id), ("away", match.away_team_id)):
            lineup = lineups.get(side) or {}
            sides[side] = {
                "team": _team(teams.get(team_id)),
                "formation": lineup.get("formation"),
                "coach": (lineup.get("coach") or {}).get("name"),
                "confirmed": lineup.get("confirmed") is True,
                "starters": [person(s, True) for s in lineup.get("starters") or [] if isinstance(s, dict)],
                "subs": [person(s, False) for s in lineup.get("subs") or [] if isinstance(s, dict)],
            }

        # détail de chaque joueur ayant joué
        details = {}
        for pid, p in players.items():
            rating = ds.match_ratings.get((match_id, pid))
            known = ds.players.get(pid)
            group = rating.get("group") if rating else None
            details[pid] = {
                "id": pid, "name": p["player"].get("name"),
                "side": "home" if p["team_id"] == match.home_team_id else "away",
                "image_url": known.image_url if known else None,
                "position": known.position_detail or known.position if known else None,
                "in_app": known is not None,
                "minutes": _flat(p["groups"], "minutes_played"),
                "rating": rating.get("rating") if rating else None,
                "match_position": rating.get("position") if rating else None,
                "rating_role": GROUP_PLURAL.get(group, (group or "").lower() + "s") if group else None,
                "themes": _curated(p["groups"]),
            }

        return {
            "id": match.id, "date": match.match_date, "time_utc": match.time_utc,
            "round": match.round_name or summary.get("round_name"), "league": match.league_key,
            "league_name": DOMESTIC_LEAGUES[match.league_key]["name"],
            "tier": DOMESTIC_LEAGUES[match.league_key]["tier"],
            "stadium": summary.get("stadium"), "referee": summary.get("referee"),
            "score_home": match.score_home, "score_away": match.score_away,
            "home": sides["home"], "away": sides["away"],
            "events": timeline,
            # des buts manquent dans les événements du fournisseur
            "events_incomplete": (running["home"], running["away"]) != (match.score_home, match.score_away)
            and match.score_home is not None,
            "team_stats": _team_stats(payloads.get("team_stats")),
            "players": details,
        }

    return _read(build)
