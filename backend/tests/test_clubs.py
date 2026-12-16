import unittest
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.clubs import get_current_clubs, is_reserve_of
from app.models import Base, LeagueTeam, Player, PlayerProfile, Team, TeamProfile

SEASON = "2026/2027"
IMPORTED = datetime(2026, 11, 25, tzinfo=timezone.utc)


class CurrentClubTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        self.session = Session(engine)
        self.addCleanup(self.session.close)
        self.session.add_all(
            [
                Team(id="a", name="Celta Vigo"),
                Team(id="b", name="Genoa"),
                LeagueTeam(league_key="laliga", season=SEASON, team_id="a"),
                LeagueTeam(league_key="serie-a", season=SEASON, team_id="b"),
                TeamProfile(team_id="a", bsd_id=1, updated_at=IMPORTED),
                TeamProfile(team_id="b", bsd_id=2, updated_at=IMPORTED),
                Player(id="p", name="Player"),
            ]
        )

    def club(self, bsd_id: int, name: str, played: str = "2026-08-29") -> dict:
        self.session.add(
            PlayerProfile(
                player_id="p",
                bsd_id=9,
                club_bsd_id=bsd_id,
                club_name=name,
                updated_at=IMPORTED,
            )
        )
        self.session.flush()
        appearances = {
            "p": {"team_id": "a", "match_date": played, "league_key": "laliga"}
        }
        return get_current_clubs(self.session, SEASON, appearances)["p"]

    def test_transfer_to_a_tracked_club(self):
        club = self.club(2, "Genoa")
        self.assertEqual((club["team_id"], club["league_key"]), ("b", "serie-a"))

    def test_departure_to_an_untracked_club(self):
        club = self.club(77, "Wrexham")
        self.assertIsNone(club["team_id"])
        self.assertEqual(club["club_name"], "Wrexham")

    def test_reserve_team_keeps_the_first_team(self):
        self.assertEqual(self.club(78, "Celta Fortuna")["team_id"], "a")

    def test_later_match_wins(self):
        self.assertEqual(self.club(2, "Genoa", "2026-11-28")["team_id"], "a")

    def test_reserve_names(self):
        self.assertTrue(is_reserve_of("TSG Hoffenheim II U23", "Hoffenheim"))
        self.assertTrue(is_reserve_of("Juventus Next Gen U23", "Juventus"))
        self.assertFalse(is_reserve_of("Inter Miami", "Inter"))
        self.assertFalse(is_reserve_of("Sevilla Atlético", "Atlético Madrid"))


if __name__ == "__main__":
    unittest.main()
