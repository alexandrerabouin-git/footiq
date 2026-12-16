"""Current club of each player: BSD first, last appearance otherwise."""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.matching import normalize
from app.config import CUP_LEAGUES
from app.models import LeagueTeam, PlayerProfile, Team, TeamProfile

GENERIC_WORDS = {
    "athletic",
    "atletico",
    "deportivo",
    "racing",
    "sporting",
    "stade",
    "united",
}
RESERVE_MARKER = re.compile(
    r"\b(?:b|ii|u\d\d|reserves?|castilla|fortuna|atletic|athletic|atletico"
    r"|next gen|promesas|mestalla)\b"
)


def is_reserve_of(reserve_name: str | None, club_name: str) -> bool:
    """The first name is a second team of the given club."""
    reserve = normalize(reserve_name or "")
    words = {
        word
        for word in normalize(club_name).split()
        if len(word) >= 5 and word not in GENERIC_WORDS
    }
    return bool(words & set(reserve.split())) and bool(RESERVE_MARKER.search(reserve))


def get_current_clubs(
    session: Session, season: str, appearances: dict[str, dict]
) -> dict[str, dict]:
    """Return team_id, club_name and league_key by player.

    ``team_id`` is None when the player left for a club that is not tracked.
    """
    team_by_bsd = {
        row.bsd_id: row.team_id for row in session.scalars(select(TeamProfile))
    }
    names = dict(session.execute(select(Team.id, Team.name)).all())
    leagues = dict(
        session.execute(
            select(LeagueTeam.team_id, LeagueTeam.league_key).where(
                LeagueTeam.season == season,
                LeagueTeam.league_key.not_in(CUP_LEAGUES),
            )
        ).all()
    )
    result = {
        player_id: {
            "team_id": item["team_id"],
            "club_name": names.get(item["team_id"]),
            "league_key": item["league_key"],
        }
        for player_id, item in appearances.items()
    }
    for profile in session.scalars(select(PlayerProfile)):
        if profile.club_bsd_id is None:
            continue
        played = appearances.get(profile.player_id)
        # A match played since the last BSD import is more recent evidence.
        if played and played["match_date"] > profile.updated_at.date().isoformat():
            continue
        team_id = team_by_bsd.get(profile.club_bsd_id)
        if team_id is None and played:
            if is_reserve_of(profile.club_name, names.get(played["team_id"]) or ""):
                continue
        result[profile.player_id] = {
            "team_id": team_id,
            "club_name": names.get(team_id) if team_id else profile.club_name,
            "league_key": leagues.get(team_id) if team_id else None,
        }
    return result
