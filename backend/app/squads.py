from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.appearances import get_latest_player_appearances
from app.clubs import get_current_clubs
from app.models import (
    LeagueSeason,
    LeagueTeam,
    Player,
    PlayerLeagueSync,
    PlayerProfile,
    Team,
    TeamPlayer,
)
from app.positions import get_lineup_positions


PLAYER_PROFILE_FIELDS = (
    "date_of_birth",
    "height_cm",
    "preferred_foot",
    "nationality",
    "national_team",
    "shirt_number",
    "club_bsd_id",
    "club_name",
    "contract_until",
    "market_value_eur",
    "updated_at",
)


def profile_output(row: object, fields: tuple[str, ...]) -> dict:
    return {
        field: value.isoformat() if isinstance(value, date) else value
        for field in fields
        for value in (getattr(row, field),)
    }


def synced_configs(session: Session, league_configs: list[dict], season: str) -> list[dict]:
    """Ligues dont les effectifs sont déjà synchronisés (une ligue en cours d'import est ignorée)."""
    keys = [league["key"] for league in league_configs]
    done = set(
        session.scalars(
            select(PlayerLeagueSync.league_key).where(
                PlayerLeagueSync.season == season, PlayerLeagueSync.league_key.in_(keys)
            )
        )
    ) & set(
        session.scalars(
            select(LeagueSeason.league_key).where(
                LeagueSeason.season == season, LeagueSeason.league_key.in_(keys)
            )
        )
    )
    return [league for league in league_configs if league["key"] in done]


def load_collection(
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

    sync_records = session.scalars(
        select(PlayerLeagueSync).where(
            PlayerLeagueSync.season == season,
            PlayerLeagueSync.league_key.in_(league_keys),
        )
    ).all()
    if len(sync_records) != len(league_configs):
        return None
    sync_by_key = {record.league_key: record for record in sync_records}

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

    team_ids = {team_id for ids in team_ids_by_league.values() for team_id in ids}
    teams_by_id = {
        team.id: team
        for team in session.scalars(select(Team).where(Team.id.in_(team_ids))).all()
    } if team_ids else {}

    player_links = session.scalars(
        select(TeamPlayer).where(
            TeamPlayer.season == season,
            TeamPlayer.league_key.in_(league_keys),
        )
    ).all()
    players_by_league: dict[str, dict[str, dict]] = {
        league_key: {} for league_key in league_keys
    }
    player_ids = {link.player_id for link in player_links}
    players_by_id = {
        player.id: player
        for player in session.scalars(
            select(Player).where(Player.id.in_(player_ids))
        ).all()
    } if player_ids else {}
    position_info_by_player = get_lineup_positions(session, league_keys, season)
    latest_appearances = get_latest_player_appearances(session, season)
    current_clubs = get_current_clubs(session, season, latest_appearances)
    player_profiles = {
        row.player_id: profile_output(row, PLAYER_PROFILE_FIELDS)
        for row in session.scalars(select(PlayerProfile))
    }
    for link in player_links:
        player = players_by_id.get(link.player_id)
        if player is None:
            continue
        league_players = players_by_league[link.league_key]
        position_info = position_info_by_player.get(player.id, {})
        saved_player = league_players.setdefault(
            player.id,
            {
                "id": player.id,
                "name": player.name,
                "position_id": player.position_id,
                "position_label": position_info.get("position_label"),
                "position_category": position_info.get("position_category"),
                "secondary_label": position_info.get("secondary_label"),
                "secondary_category": position_info.get("secondary_category"),
                "image_url": player.image_url,
                "team_id": None,
                "current_team_id": None,
                "last_appearance_date": None,
                "minutes_played": 0,
                "playing_time_pct": None,
                "team_ids": [],
                "profile": player_profiles.get(player.id),
            },
        )
        saved_player["team_ids"].append(link.team_id)

    for league_players in players_by_league.values():
        for player in league_players.values():
            player["team_ids"] = sorted(set(player["team_ids"]))
            appearance = latest_appearances.get(player["id"])
            if appearance is not None:
                player["last_appearance_date"] = appearance["match_date"]
                player["minutes_played"] = appearance["minutes_played"]
                player["playing_time_pct"] = appearance["playing_time_pct"]
            club = current_clubs.get(player["id"])
            if club is not None:
                current_team_id = club["team_id"]
            elif len(player["team_ids"]) == 1:
                current_team_id = player["team_ids"][0]
            else:
                current_team_id = None
            player["team_id"] = current_team_id
            player["current_team_id"] = current_team_id

    # A player may have moved to a league where they have not played yet.
    for source in list(players_by_league.values()):
        for player in list(source.values()):
            club = current_clubs.get(player["id"])
            if club and club["team_id"] and club["league_key"] in players_by_league:
                players_by_league[club["league_key"]].setdefault(player["id"], player)

    all_teams = {team.id: team for team in teams_by_id.values()}
    all_players: dict[str, dict] = {}
    leagues_output = []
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
            if team_id in teams_by_id
        ]
        players = list(players_by_league[league_key].values())
        for player in players:
            all_players.setdefault(player["id"], player)
        leagues_output.append(
            {
                "id": league.provider_id,
                "name": league.name,
                "country_code": league.country_code,
                "key": league_key,
                "matches_checked": sync_by_key[league_key].matches_checked,
                "team_count": len(teams),
                "player_count": len(players),
                "teams": sorted(teams, key=lambda item: (item["name"] or "").lower()),
                "players": sorted(
                    players, key=lambda item: (item["name"] or "").lower()
                ),
            }
        )

    teams_output = [
        {"id": team.id, "name": team.name, "image_url": team.image_url}
        for team in all_teams.values()
    ]
    return {
        "season": season,
        "storage": "postgresql",
        "league_count": len(leagues_output),
        "team_count": len(teams_output),
        "player_count": len(all_players),
        "teams": sorted(teams_output, key=lambda item: (item["name"] or "").lower()),
        "players": sorted(
            all_players.values(), key=lambda item: (item["name"] or "").lower()
        ),
        "leagues": leagues_output,
    }
