"""Writes and checkpoints used by the PitchAPI synchronisation."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    LeagueSeason,
    LeagueTeam,
    Match,
    MatchPayload,
    Player,
    PlayerLeagueSync,
    PlayerMatchSync,
    PlayerProfileSync,
    Team,
    TeamPlayer,
)


def save_league_matches(
    session: Session, league: dict, season: str, matches: list[dict]
) -> None:
    session.merge(
        LeagueSeason(
            league_key=league["key"],
            season=season,
            provider_id=league["id"],
            name=league["name"],
            country_code=league["country_code"],
            matches_checked=len(matches),
        )
    )
    session.flush()

    for match in matches:
        if not isinstance(match, dict) or not match.get("id"):
            continue
        home_team = match.get("home_team")
        away_team = match.get("away_team")
        if (
            not isinstance(home_team, dict)
            or not home_team.get("id")
            or not isinstance(away_team, dict)
            or not away_team.get("id")
        ):
            raise ValueError(f"Match {match['id']} is missing a home or away team ID.")
        if not match.get("date"):
            raise ValueError(f"Match {match['id']} is missing its date.")

        teams: dict[str, dict] = {}
        for field in ("home_team", "away_team"):
            team = match[field]
            teams[team["id"]] = {
                "id": team["id"],
                "name": team.get("name") or "",
                "image_url": team.get("image_url"),
            }
        for team in teams.values():
            session.merge(Team(**team))
        session.merge(
            Match(
                id=match["id"],
                league_key=league["key"],
                season=season,
                match_date=match.get("date") or "",
                time_utc=match.get("time_utc"),
                status=match.get("status") or "unknown",
                home_team_id=home_team["id"],
                away_team_id=away_team["id"],
                score_home=match.get("score_home"),
                score_away=match.get("score_away"),
                round_name=match.get("round_name"),
            )
        )
        session.merge(
            MatchPayload(
                match_id=match["id"],
                endpoint="fixture",
                availability="available",
                payload=match,
                error_code=None,
            )
        )
    session.commit()


def get_saved_match_endpoints(session: Session, match_id: str) -> set[str]:
    return set(
        session.scalars(
            select(MatchPayload.endpoint).where(MatchPayload.match_id == match_id)
        ).all()
    )


def save_match_payload(
    session: Session,
    match_id: str,
    endpoint: str,
    availability: str,
    payload: dict | None,
    error_code: str | None = None,
) -> None:
    session.merge(
        MatchPayload(
            match_id=match_id,
            endpoint=endpoint,
            availability=availability,
            payload=payload,
            error_code=error_code,
        )
    )
    session.commit()


def load_teams_collection(
    session: Session, league_configs: list[dict], season: str
) -> dict | None:
    league_keys = [league["key"] for league in league_configs]
    saved_leagues = session.scalars(
        select(LeagueSeason).where(
            LeagueSeason.season == season,
            LeagueSeason.league_key.in_(league_keys),
        )
    ).all()
    leagues_by_key = {league.league_key: league for league in saved_leagues}
    if len(leagues_by_key) != len(league_configs):
        return None

    team_links = session.scalars(
        select(LeagueTeam).where(
            LeagueTeam.season == season,
            LeagueTeam.league_key.in_(league_keys),
        )
    ).all()
    team_ids_by_league: dict[str, set[str]] = {
        league_key: set() for league_key in league_keys
    }
    for link in team_links:
        team_ids_by_league[link.league_key].add(link.team_id)
    if any(not team_ids for team_ids in team_ids_by_league.values()):
        return None

    team_ids = {team_id for ids in team_ids_by_league.values() for team_id in ids}
    teams_by_id = {
        team.id: team
        for team in session.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    }
    if len(teams_by_id) != len(team_ids):
        return None

    leagues = []
    for config in league_configs:
        league_key = config["key"]
        league = leagues_by_key[league_key]
        teams = [
            {
                "id": teams_by_id[team_id].id,
                "name": teams_by_id[team_id].name,
                "image_url": teams_by_id[team_id].image_url,
            }
            for team_id in team_ids_by_league[league_key]
        ]
        leagues.append(
            {
                "id": league.provider_id,
                "name": league.name,
                "country_code": league.country_code,
                "key": league_key,
                "matches_checked": league.matches_checked,
                "team_count": len(teams),
                "teams": sorted(teams, key=lambda item: (item["name"] or "").lower()),
            }
        )

    teams_output = [
        {
            "id": teams_by_id[team_id].id,
            "name": teams_by_id[team_id].name,
            "image_url": teams_by_id[team_id].image_url,
        }
        for team_id in team_ids
    ]
    return {
        "season": season,
        "storage": "postgresql",
        "league_count": len(leagues),
        "team_count": len(teams_output),
        "teams": sorted(teams_output, key=lambda item: (item["name"] or "").lower()),
        "leagues": leagues,
    }


def save_teams_collection(session: Session, leagues: list[dict], season: str) -> None:
    for league in leagues:
        session.merge(
            LeagueSeason(
                league_key=league["key"],
                season=season,
                provider_id=league["id"],
                name=league["name"],
                country_code=league["country_code"],
                matches_checked=league["matches_checked"],
            )
        )
        for team in league["teams"]:
            session.merge(Team(**team))
    session.flush()

    for league in leagues:
        league_key = league["key"]
        expected_team_ids = {team["id"] for team in league["teams"]}
        current_links = session.scalars(
            select(LeagueTeam).where(
                LeagueTeam.league_key == league_key,
                LeagueTeam.season == season,
            )
        ).all()
        current_team_ids = {link.team_id for link in current_links}
        for link in current_links:
            if link.team_id not in expected_team_ids:
                session.delete(link)
        for team_id in expected_team_ids - current_team_ids:
            session.add(
                LeagueTeam(
                    league_key=league_key,
                    season=season,
                    team_id=team_id,
                )
            )
    session.commit()


def get_synced_player_match_ids(
    session: Session, league_key: str, season: str
) -> set[str]:
    return set(
        session.scalars(
            select(PlayerMatchSync.match_id).where(
                PlayerMatchSync.league_key == league_key,
                PlayerMatchSync.season == season,
            )
        ).all()
    )


def get_unsynced_player_profile_ids(
    session: Session, league_keys: list[str], season: str
) -> list[str]:
    return list(
        session.scalars(
            select(Player.id)
            .join(TeamPlayer, TeamPlayer.player_id == Player.id)
            .outerjoin(
                PlayerProfileSync,
                PlayerProfileSync.player_id == Player.id,
            )
            .where(
                TeamPlayer.league_key.in_(league_keys),
                TeamPlayer.season == season,
                PlayerProfileSync.player_id.is_(None),
            )
            .distinct()
            .order_by(Player.id)
        ).all()
    )


def save_player_match(
    session: Session,
    league: dict,
    season: str,
    matches_checked: int,
    match_id: str,
    teams: list[dict],
    players: list[dict],
) -> None:
    if session.get(LeagueSeason, (league["key"], season)) is None:
        session.add(
            LeagueSeason(
                league_key=league["key"],
                season=season,
                provider_id=league["id"],
                name=league["name"],
                country_code=league["country_code"],
                matches_checked=matches_checked,
            )
        )
    for team in teams:
        session.merge(Team(**team))
    for player in players:
        session.merge(
            Player(
                id=player["id"],
                name=player["name"] or "",
                position_id=player.get("position_id"),
                image_url=player.get("image_url"),
            )
        )
    session.flush()

    known_team_ids = set(
        session.scalars(
            select(LeagueTeam.team_id).where(
                LeagueTeam.league_key == league["key"],
                LeagueTeam.season == season,
            )
        ).all()
    )
    for team in teams:
        if team["id"] not in known_team_ids:
            session.add(
                LeagueTeam(
                    league_key=league["key"],
                    season=season,
                    team_id=team["id"],
                )
            )
    session.flush()

    for player in players:
        team_ids = set(player.get("team_ids") or [player.get("team_id")])
        for team_id in team_ids:
            if team_id:
                session.merge(
                    TeamPlayer(
                        league_key=league["key"],
                        season=season,
                        team_id=team_id,
                        player_id=player["id"],
                    )
                )
    session.merge(
        PlayerMatchSync(
            league_key=league["key"],
            season=season,
            match_id=match_id,
        )
    )
    session.commit()


def save_player_profile(
    session: Session,
    player_id: str,
    profile: dict | None,
    error_code: str | None = None,
) -> None:
    player = session.get(Player, player_id)
    if player is None:
        raise ValueError(f"Player {player_id} is missing from the database.")

    if profile is not None:
        if profile.get("id") != player_id:
            raise ValueError(f"PitchAPI returned an unexpected profile for {player_id}.")
        player.name = profile.get("name") or player.name
        player.position_id = profile.get("position_id")
        player.image_url = profile.get("image_url") or player.image_url
        status = "available"
    else:
        status = "unavailable"

    session.merge(
        PlayerProfileSync(
            player_id=player_id,
            status=status,
            error_code=error_code,
            synced_at=datetime.now(timezone.utc),
        )
    )
    session.commit()


def mark_player_league_synced(
    session: Session, league_key: str, season: str, matches_checked: int
) -> None:
    session.merge(
        PlayerLeagueSync(
            league_key=league_key,
            season=season,
            matches_checked=matches_checked,
            synced_at=datetime.now(timezone.utc),
        )
    )
    session.commit()
