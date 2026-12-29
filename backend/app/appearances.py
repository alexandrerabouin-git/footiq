from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.cache import cached_by_session
from app.config import CUP_LEAGUES
from app.models import Match, MatchPayload


def has_player_activity(stats: object) -> bool:
    if not isinstance(stats, list):
        return False

    for group in stats:
        if not isinstance(group, dict):
            continue
        group_stats = group.get("stats")
        if not isinstance(group_stats, dict):
            continue
        for stat in group_stats.values():
            if not isinstance(stat, dict):
                continue
            details = stat.get("stat")
            if not isinstance(details, dict):
                continue
            for value in (details.get("value"), details.get("total")):
                if isinstance(value, bool) and value:
                    return True
                if isinstance(value, (int, float)) and value != 0:
                    return True
    return False


def get_match_minutes(stats: object) -> float:
    if not isinstance(stats, list):
        return 0.0
    for group in stats:
        group_stats = group.get("stats") if isinstance(group, dict) else None
        if not isinstance(group_stats, dict):
            continue
        for label, item in group_stats.items():
            if not isinstance(item, dict):
                continue
            if item.get("key") != "minutes_played" and label != "Minutes played":
                continue
            details = item.get("stat")
            value = details.get("value") if isinstance(details, dict) else None
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return max(float(value), 0.0)
    return 0.0


def get_available_minutes(
    appearances: list[tuple[tuple[str, str, str], str]],
    team_matches: dict[str, set[tuple[str, str, str]]],
) -> int:
    """Minutes played by the player's clubs while the player was there.

    Each run of appearances for one club is a spell. The first spell starts with
    the club's season and the last one is still running; after a transfer, a
    spell starts at the first appearance and ends at the last one.
    """
    spells: list[dict] = []
    for appearance_key, team_id in sorted(appearances):
        if spells and spells[-1]["team_id"] == team_id:
            spells[-1]["end"] = appearance_key
        else:
            spells.append(
                {"team_id": team_id, "start": appearance_key, "end": appearance_key}
            )
    matches = 0
    for index, spell in enumerate(spells):
        matches += sum(
            (index == 0 or key >= spell["start"])
            and (index == len(spells) - 1 or key <= spell["end"])
            for key in team_matches.get(spell["team_id"], ())
        )
    return matches * 90


def _summarize(
    latest_by_player: dict,
    minutes_by_player: dict[str, float],
    appearances_by_player: dict[str, list],
    team_matches: dict[str, set],
) -> dict[str, dict]:
    result = {}
    for player_id, (_, appearance) in latest_by_player.items():
        minutes = minutes_by_player[player_id]
        available = get_available_minutes(
            appearances_by_player[player_id], team_matches
        )
        result[player_id] = {
            **appearance,
            "team_ids": sorted(
                {team_id for _, team_id in appearances_by_player[player_id]}
            ),
            "minutes_played": round(minutes),
            "available_minutes": available,
            "playing_time_pct": round(min(100 * minutes / available, 100), 1)
            if available
            else None,
        }
    return result


def _appearances_from_marts(session: Session, season: str) -> dict[str, dict] | None:
    """Same result from the dbt tables (schema « analytics »); None if dbt never ran.
    The appearance key is the chronological rank of the match (match_seq)."""
    try:
        with session.begin_nested():
            rows = session.execute(
                text(
                    "select match_seq, match_date, league_key, player_id, team_id, minutes "
                    "from analytics.player_appearances where season = :season "
                    "order by match_seq"
                ),
                {"season": season},
            ).all()
            matches = session.execute(
                text(
                    "select match_seq, home_team_id, away_team_id "
                    "from analytics.stg_player_stats_matches where season = :season"
                ),
                {"season": season},
            ).all()
    except (ProgrammingError, OperationalError):
        return None
    team_matches: dict[str, set] = {}
    for key, home, away in matches:
        for team_id in (home, away):
            team_matches.setdefault(team_id, set()).add(key)
    latest_by_player: dict[str, tuple] = {}
    minutes_by_player: dict[str, float] = {}
    appearances_by_player: dict[str, list] = {}
    for key, match_date, league_key, player_id, team_id, minutes in rows:
        minutes_by_player[player_id] = minutes_by_player.get(player_id, 0.0) + minutes
        appearances_by_player.setdefault(player_id, []).append((key, team_id))
        previous = latest_by_player.get(player_id)
        if previous is None or key > previous[0]:
            latest_by_player[player_id] = (
                key,
                {"team_id": team_id, "match_date": match_date or None,
                 "league_key": league_key},
            )
    return _summarize(latest_by_player, minutes_by_player, appearances_by_player, team_matches)


@cached_by_session
def get_latest_player_appearances(
    session: Session, season: str
) -> dict[str, dict]:
    from_marts = _appearances_from_marts(session, season)
    if from_marts is not None:
        return from_marts
    appearance_rows = session.execute(
        select(
            Match.match_date,
            Match.time_utc,
            Match.id,
            Match.league_key,
            Match.home_team_id,
            Match.away_team_id,
            MatchPayload.payload,
        )
        .join(Match, Match.id == MatchPayload.match_id)
        .where(
            Match.season == season,
            Match.status == "finished",
            # championnats seulement : les coupes d'Europe ne comptent ni dans les minutes ni
            # pour le club actuel
            Match.league_key.not_in(CUP_LEAGUES),
            MatchPayload.endpoint == "player_stats",
            MatchPayload.availability == "available",
        )
    ).all()
    latest_by_player: dict[
        str, tuple[tuple[str, str, str], dict]
    ] = {}
    minutes_by_player: dict[str, float] = {}
    appearances_by_player: dict[str, list[tuple[tuple[str, str, str], str]]] = {}
    team_matches: dict[str, set[tuple[str, str, str]]] = {}

    for (
        match_date,
        time_utc,
        match_id,
        league_key,
        home_team_id,
        away_team_id,
        payload,
    ) in appearance_rows:
        data = payload.get("data") if isinstance(payload, dict) else None
        if isinstance(data, dict):
            data = data.get("players")
        if not isinstance(data, list):
            continue

        appearance_key = (match_date or "", time_utc or "", match_id)
        for match_team_id in (home_team_id, away_team_id):
            team_matches.setdefault(match_team_id, set()).add(appearance_key)
        for row in data:
            if not isinstance(row, dict):
                continue
            player = row.get("player")
            team_id = row.get("team_id")
            if (
                not isinstance(player, dict)
                or not player.get("id")
                or not team_id
                or not has_player_activity(row.get("stats"))
            ):
                continue

            player_id = player["id"]
            minutes_by_player[player_id] = minutes_by_player.get(
                player_id, 0.0
            ) + get_match_minutes(row.get("stats"))
            appearances_by_player.setdefault(player_id, []).append(
                (appearance_key, team_id)
            )
            previous = latest_by_player.get(player_id)
            if previous is None or appearance_key > previous[0]:
                latest_by_player[player_id] = (
                    appearance_key,
                    {
                        "team_id": team_id,
                        "match_date": match_date,
                        "league_key": league_key,
                    },
                )

    return _summarize(latest_by_player, minutes_by_player, appearances_by_player, team_matches)
