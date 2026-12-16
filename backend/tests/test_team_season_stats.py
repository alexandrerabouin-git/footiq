import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, LeagueSeason, LeagueTeam, Match, MatchPayload, Team
from app.team_stats import get_top_5_team_season_stats, get_team_season_stats


SEASON = "2026/2027"
LEAGUE_KEY = "serie-a"
HOME_TEAM_ID = "team-home"
AWAY_TEAM_ID = "team-away"


def match_stats_payload(home: dict[str, str], away: dict[str, str]) -> dict:
    items = [
        {
            "key": stat_key,
            "title": title,
            "format_type": format_type,
            "home": home[stat_key],
            "away": away[stat_key],
        }
        for stat_key, title, format_type in (
            ("passes", "Passes", "integer"),
            ("accurate_passes", "Accurate passes", "integerWithPercentage"),
            ("BallPossesion", "Ball possession", "integer"),
            ("total_shots", "Total shots", "integer"),
            ("expected_goals", "Expected goals (xG)", "double"),
        )
    ]
    return {
        "data": {
            "periods": [
                {
                    "period": "All",
                    "groups": [
                        {"group_name": "Passes", "items": items[:3]},
                        {"group_name": "Shots", "items": items[3:4]},
                        {
                            "group_name": "Expected goals (xG)",
                            "items": items[4:],
                        },
                        {"group_name": "Top stats", "items": items},
                    ],
                },
                {
                    "period": "FirstHalf",
                    "groups": [
                        {
                            "group_name": "Shots",
                            "items": [
                                {
                                    "key": "total_shots",
                                    "title": "Total shots",
                                    "format_type": "integer",
                                    "home": "999",
                                    "away": "999",
                                }
                            ],
                        }
                    ],
                },
            ]
        }
    }


def advanced_team_stats_payload(
    home_values: dict,
    away_values: dict,
    home_team_id: str = HOME_TEAM_ID,
    away_team_id: str = AWAY_TEAM_ID,
) -> dict:
    return {
        "data": {
            "teams": [
                {"team": {"id": home_team_id}, **home_values},
                {"team": {"id": away_team_id}, **away_values},
            ]
        }
    }


def advanced_values(
    actions: int,
    passes: int,
    pass_accuracy: float,
    possession: float,
    field_tilt: float,
    pass_live_sca: int,
) -> dict:
    return {
        "actions": actions,
        "passing": {"passes": passes, "pass_accuracy": pass_accuracy},
        "creation": {
            "sca": 8,
            "sca_breakdown": {"pass_live": pass_live_sca},
        },
        "territory": {
            "possession_pct": possession,
            "field_tilt": field_tilt,
        },
    }


class TeamSeasonStatsTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.session = Session(self.engine)
        self.session.add_all(
            [
                LeagueSeason(
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    provider_id="provider-league",
                    name="Serie A",
                    country_code="ITA",
                    matches_checked=2,
                ),
                Team(
                    id=HOME_TEAM_ID,
                    name="Home Team",
                    image_url="home-team.png",
                ),
                Team(
                    id=AWAY_TEAM_ID,
                    name="Away Team",
                    image_url="away-team.png",
                ),
                Match(
                    id="match-1",
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    match_date="2026-08-15",
                    status="finished",
                    home_team_id=HOME_TEAM_ID,
                    away_team_id=AWAY_TEAM_ID,
                    score_home=2,
                    score_away=1,
                ),
                Match(
                    id="match-2",
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    match_date="2026-08-22",
                    status="finished",
                    home_team_id=AWAY_TEAM_ID,
                    away_team_id=HOME_TEAM_ID,
                    score_home=1,
                    score_away=1,
                ),
                MatchPayload(
                    match_id="match-1",
                    endpoint="team_stats",
                    availability="available",
                    payload=match_stats_payload(
                        {
                            "passes": "100",
                            "accurate_passes": "90 (90%)",
                            "BallPossesion": "60",
                            "total_shots": "12",
                            "expected_goals": "2.0",
                        },
                        {
                            "passes": "50",
                            "accurate_passes": "40 (80%)",
                            "BallPossesion": "40",
                            "total_shots": "5",
                            "expected_goals": "0.8",
                        },
                    ),
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="team_stats",
                    availability="available",
                    payload=match_stats_payload(
                        {
                            "passes": "80",
                            "accurate_passes": "72 (90%)",
                            "BallPossesion": "60",
                            "total_shots": "8",
                            "expected_goals": "1.5",
                        },
                        {
                            "passes": "75",
                            "accurate_passes": "60 (80%)",
                            "BallPossesion": "40",
                            "total_shots": "10",
                            "expected_goals": "1.4",
                        },
                    ),
                ),
                MatchPayload(
                    match_id="match-1",
                    endpoint="advanced_team_stats",
                    availability="available",
                    payload=advanced_team_stats_payload(
                        advanced_values(100, 100, 90, 60, 65, 6),
                        advanced_values(50, 50, 80, 40, 35, 2),
                    ),
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="advanced_team_stats",
                    availability="available",
                    payload=advanced_team_stats_payload(
                        advanced_values(70, 80, 90, 60, 55, 4),
                        advanced_values(60, 75, 80, 40, 45, 3),
                        home_team_id=AWAY_TEAM_ID,
                        away_team_id=HOME_TEAM_ID,
                    ),
                ),
            ]
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_aggregates_club_record_and_match_averages_for_both_sides(self):
        stats = get_team_season_stats(
            self.session, AWAY_TEAM_ID, LEAGUE_KEY, SEASON
        )
        groups = {group["key"]: group for group in stats["groups"]}
        passing_stats = {
            stat["key"]: stat for stat in groups["team_match_passing"]["stats"]
        }
        shooting_stats = {
            stat["key"]: stat for stat in groups["team_match_shooting"]["stats"]
        }
        advanced_passing = {
            stat["key"]: stat
            for stat in groups["team_advanced_passing"]["stats"]
        }

        self.assertEqual(stats["matches_played"], 2)
        self.assertEqual(stats["image_url"], "away-team.png")
        self.assertEqual(stats["matches_with_scores"], 2)
        self.assertEqual(stats["wins"], 0)
        self.assertEqual(stats["draws"], 1)
        self.assertEqual(stats["losses"], 1)
        self.assertEqual(stats["points"], 1)
        self.assertEqual(stats["goals_for"], 2)
        self.assertEqual(stats["goals_against"], 3)
        self.assertEqual(passing_stats["passes"]["value"], 65)
        self.assertEqual(passing_stats["accurate_passes"]["value"], 56)
        self.assertEqual(passing_stats["accurate_passes"]["percentage"], 85)
        self.assertEqual(passing_stats["BallPossesion"]["value"], 50)
        self.assertEqual(passing_stats["BallPossesion"]["percentage"], 50)
        self.assertEqual(shooting_stats["total_shots"]["value"], 6.5)
        self.assertEqual(shooting_stats["total_shots"]["season_total"], 13)
        self.assertEqual(groups["team_match_expected_goals"]["stats"][0]["value"], 1.15)
        self.assertEqual(advanced_passing["passes"]["value"], 65)
        self.assertEqual(advanced_passing["pass_accuracy"]["value"], 85)
        self.assertEqual(
            groups["team_advanced_creation_breakdown"]["stats"][0]["value"], 3
        )
        self.assertFalse(any(group["key"].startswith("half_") for group in stats["groups"]))

    def test_unknown_team_has_no_season_stats(self):
        self.assertIsNone(
            get_team_season_stats(
                self.session, "missing-team", LEAGUE_KEY, SEASON
            )
        )

    def test_loads_rankable_stats_for_all_saved_league_teams(self):
        self.session.add_all(
            [
                LeagueTeam(
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    team_id=HOME_TEAM_ID,
                ),
                LeagueTeam(
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    team_id=AWAY_TEAM_ID,
                ),
            ]
        )
        self.session.commit()

        result = get_top_5_team_season_stats(
            self.session, [LEAGUE_KEY], SEASON
        )

        self.assertEqual(result["season"], SEASON)
        self.assertEqual(
            {team["team_id"] for team in result["teams"]},
            {HOME_TEAM_ID, AWAY_TEAM_ID},
        )


if __name__ == "__main__":
    unittest.main()
