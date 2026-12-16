from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, mapped_column


class Base(DeclarativeBase):
    pass


class LeagueSeason(Base):
    __tablename__ = "league_seasons"

    league_key = mapped_column(String(32), primary_key=True)
    season = mapped_column(String(9), primary_key=True)
    provider_id = mapped_column(String(32), nullable=False)
    name = mapped_column(String(128), nullable=False)
    country_code = mapped_column(String(3), nullable=False)
    matches_checked = mapped_column(Integer, nullable=False)


class Team(Base):
    __tablename__ = "teams"

    id = mapped_column(String(32), primary_key=True)
    name = mapped_column(String(128), nullable=False)
    image_url = mapped_column(String(2048))


class Player(Base):
    __tablename__ = "players"

    id = mapped_column(String(32), primary_key=True)
    name = mapped_column(String(128), nullable=False)
    position_id = mapped_column(JSON)
    image_url = mapped_column(String(2048))


class PlayerProfileSync(Base):
    __tablename__ = "player_profile_syncs"

    player_id = mapped_column(
        String(32), ForeignKey("players.id", ondelete="CASCADE"), primary_key=True
    )
    status = mapped_column(String(16), nullable=False)
    error_code = mapped_column(String(64))
    synced_at = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class LeagueTeam(Base):
    __tablename__ = "league_teams"

    league_key = mapped_column(String(32), primary_key=True)
    season = mapped_column(String(9), primary_key=True)
    team_id = mapped_column(
        String(32), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["league_key", "season"],
            ["league_seasons.league_key", "league_seasons.season"],
            ondelete="CASCADE",
        ),
    )


class TeamPlayer(Base):
    __tablename__ = "team_players"

    league_key = mapped_column(String(32), primary_key=True)
    season = mapped_column(String(9), primary_key=True)
    team_id = mapped_column(String(32), primary_key=True)
    player_id = mapped_column(
        String(32), ForeignKey("players.id", ondelete="CASCADE"), primary_key=True
    )
    __table_args__ = (
        ForeignKeyConstraint(
            ["league_key", "season", "team_id"],
            [
                "league_teams.league_key",
                "league_teams.season",
                "league_teams.team_id",
            ],
            ondelete="CASCADE",
        ),
    )


class PlayerMatchSync(Base):
    __tablename__ = "player_match_syncs"

    league_key = mapped_column(String(32), primary_key=True)
    season = mapped_column(String(9), primary_key=True)
    match_id = mapped_column(String(32), primary_key=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["league_key", "season"],
            ["league_seasons.league_key", "league_seasons.season"],
            ondelete="CASCADE",
        ),
    )


class PlayerLeagueSync(Base):
    __tablename__ = "player_league_syncs"

    league_key = mapped_column(String(32), primary_key=True)
    season = mapped_column(String(9), primary_key=True)
    matches_checked = mapped_column(Integer, nullable=False)
    synced_at = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(
            ["league_key", "season"],
            ["league_seasons.league_key", "league_seasons.season"],
            ondelete="CASCADE",
        ),
    )


class Match(Base):
    __tablename__ = "matches"

    id = mapped_column(String(32), primary_key=True)
    league_key = mapped_column(String(32), nullable=False)
    season = mapped_column(String(9), nullable=False)
    match_date = mapped_column(String(10), nullable=False)
    time_utc = mapped_column(String(32))
    status = mapped_column(String(24), nullable=False)
    home_team_id = mapped_column(String(32), ForeignKey("teams.id"), nullable=False)
    away_team_id = mapped_column(String(32), ForeignKey("teams.id"), nullable=False)
    score_home = mapped_column(Integer)
    score_away = mapped_column(Integer)
    round_name = mapped_column(String(64))
    __table_args__ = (
        ForeignKeyConstraint(
            ["league_key", "season"],
            ["league_seasons.league_key", "league_seasons.season"],
            ondelete="CASCADE",
        ),
    )


class MatchPayload(Base):
    __tablename__ = "match_payloads"

    match_id = mapped_column(
        String(32), ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    endpoint = mapped_column(String(32), primary_key=True)
    availability = mapped_column(String(16), nullable=False)
    payload = mapped_column(JSON().with_variant(JSONB, "postgresql"))
    error_code = mapped_column(String(64))
    updated_at = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class PlayerSnapshot(Base):
    """Indice de niveau de chaque joueur à une date de données (« Qui monte »)."""

    __tablename__ = "player_snapshots"

    season = mapped_column(String(9), primary_key=True)
    data_date = mapped_column(String(10), primary_key=True)  # dernier match pris en compte
    player_id = mapped_column(String(32), primary_key=True)
    tier = mapped_column(String(16), nullable=False)
    score = mapped_column(Float, nullable=False)


class ScheduledSync(Base):
    __tablename__ = "scheduled_syncs"

    slot = mapped_column(String(10), primary_key=True)
    status = mapped_column(String(16), nullable=False)
    attempts = mapped_column(Integer, nullable=False)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False)
    error = mapped_column(String(500))


class PlayerProfile(Base):
    """Personal details from BSD, kept apart from the PitchAPI data."""

    __tablename__ = "player_profiles"

    player_id = mapped_column(
        String(32), ForeignKey("players.id", ondelete="CASCADE"), primary_key=True
    )
    bsd_id = mapped_column(Integer, nullable=False)
    date_of_birth = mapped_column(Date)
    height_cm = mapped_column(Integer)
    preferred_foot = mapped_column(String(8))
    nationality = mapped_column(String(64))
    national_team = mapped_column(String(128))
    shirt_number = mapped_column(Integer)
    club_bsd_id = mapped_column(Integer)
    club_name = mapped_column(String(128))
    contract_until = mapped_column(Date)
    market_value_eur = mapped_column(Integer)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False)


class TeamProfile(Base):
    """Link between a club and its BSD identifier."""

    __tablename__ = "team_profiles"

    team_id = mapped_column(
        String(32), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    bsd_id = mapped_column(Integer, nullable=False)
    updated_at = mapped_column(DateTime(timezone=True), nullable=False)
