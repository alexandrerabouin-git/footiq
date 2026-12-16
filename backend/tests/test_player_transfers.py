import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.appearances import get_available_minutes
from app.models import (
    Base,
    LeagueSeason,
    LeagueTeam,
    Match,
    MatchPayload,
    Player,
    PlayerLeagueSync,
    Team,
    TeamPlayer,
)
from app.squads import load_collection


SEASON = "2026/2027"
LEAGUE = {
    "key": "league-1",
    "id": "provider-league-1",
    "name": "League One",
    "country_code": "FRA",
}


def player_stats_payload(team_id: str, minutes: int) -> dict:
    return {
        "data": [
            {
                "player": {"id": "player-1", "name": "Player One"},
                "team_id": team_id,
                "stats": [
                    {
                        "stats": {
                            "Minutes played": {
                                "stat": {"type": "integer", "value": minutes}
                            }
                        }
                    }
                ],
            }
        ]
    }


class PlayerTransferTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)

        self.session.add_all(
            [
                LeagueSeason(
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    provider_id=LEAGUE["id"],
                    name=LEAGUE["name"],
                    country_code=LEAGUE["country_code"],
                    matches_checked=2,
                ),
                PlayerLeagueSync(
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    matches_checked=2,
                    synced_at=datetime.now(timezone.utc),
                ),
                Team(id="team-a", name="Team A"),
                Team(id="team-b", name="Team B"),
                Player(id="player-1", name="Player One"),
                LeagueTeam(
                    league_key=LEAGUE["key"], season=SEASON, team_id="team-a"
                ),
                LeagueTeam(
                    league_key=LEAGUE["key"], season=SEASON, team_id="team-b"
                ),
                TeamPlayer(
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    team_id="team-a",
                    player_id="player-1",
                ),
                TeamPlayer(
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    team_id="team-b",
                    player_id="player-1",
                ),
                Match(
                    id="match-a",
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    match_date="2026-08-15",
                    time_utc="2026-08-15T12:00:00Z",
                    status="finished",
                    home_team_id="team-a",
                    away_team_id="team-b",
                ),
                Match(
                    id="match-b",
                    league_key=LEAGUE["key"],
                    season=SEASON,
                    match_date="2026-08-22",
                    time_utc="2026-08-22T12:00:00Z",
                    status="finished",
                    home_team_id="team-a",
                    away_team_id="team-b",
                ),
                MatchPayload(
                    match_id="match-a",
                    endpoint="player_stats",
                    availability="available",
                    payload=player_stats_payload("team-a", 90),
                ),
                MatchPayload(
                    match_id="match-b",
                    endpoint="player_stats",
                    availability="available",
                    payload=player_stats_payload("team-b", 0),
                ),
            ]
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def _player(self) -> dict:
        collection = load_collection(self.session, [LEAGUE], SEASON)
        self.assertIsNotNone(collection)
        return collection["leagues"][0]["players"][0]

    def test_playing_time_counts_matches_the_player_missed(self):
        player = self._player()
        self.assertEqual(player["minutes_played"], 90)
        self.assertEqual(player["playing_time_pct"], 50.0)

    def test_available_minutes_follow_club_spells(self):
        def key(day: int) -> tuple[str, str, str]:
            return (f"2026-09-{day:02}", "", f"m{day}")

        team_matches = {
            "a": {key(day) for day in (1, 2, 3, 4, 5, 6)},
            "b": {key(day) for day in (11, 12, 13, 14)},
        }
        # Club A from the season start to the last appearance (3 matches),
        # then club B from the first appearance onwards (3 matches).
        self.assertEqual(
            get_available_minutes(
                [(key(12), "b"), (key(2), "a"), (key(3), "a")], team_matches
            ),
            6 * 90,
        )
        # A late debut without a transfer is measured on the whole season.
        self.assertEqual(get_available_minutes([(key(6), "a")], team_matches), 540)

    def test_inactive_later_match_does_not_change_current_team(self):
        player = self._player()

        self.assertEqual(player["current_team_id"], "team-a")
        self.assertEqual(player["last_appearance_date"], "2026-08-15")
        self.assertEqual(player["team_ids"], ["team-a", "team-b"])

    def test_first_active_match_for_new_club_changes_current_team(self):
        self.session.merge(
            MatchPayload(
                match_id="match-b",
                endpoint="player_stats",
                availability="available",
                payload=player_stats_payload("team-b", 45),
            )
        )
        self.session.commit()

        player = self._player()

        self.assertEqual(player["current_team_id"], "team-b")
        self.assertEqual(player["team_id"], "team-b")
        self.assertEqual(player["last_appearance_date"], "2026-08-22")
        self.assertEqual(player["team_ids"], ["team-a", "team-b"])


if __name__ == "__main__":
    unittest.main()
