import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, LeagueSeason, Match, MatchPayload, Player, Team
from app.player_stats import get_player_season_stats, get_top_5_player_season_stats


SEASON = "2026/2027"
LEAGUE_KEY = "league-1"


def player_stats_payload(
    minutes: int,
    goals: int,
    assists: int,
    rating: float,
    accurate_passes: int,
    passes: int,
) -> dict:
    return {
        "data": [
            {
                "player": {"id": "player-1", "name": "Player One"},
                "team_id": "team-1",
                "stats": [
                    {
                        "key": "top_stats",
                        "title": "Top stats",
                        "stats": {
                            "Minutes played": {
                                "key": "minutes_played",
                                "stat": {"type": "integer", "value": minutes},
                            },
                            "Goals": {
                                "key": "goals",
                                "stat": {"type": "integer", "value": goals},
                            },
                            "Big chances created per match": {
                                "key": "big_chances_created",
                                "stat": {"type": "integer", "value": goals},
                            },
                            "Assists": {
                                "key": "assists",
                                "stat": {"type": "integer", "value": assists},
                            },
                            "Rating": {
                                "key": "rating_title",
                                "stat": {"type": "double", "value": rating},
                            },
                            "Accurate passes": {
                                "key": "accurate_passes",
                                "stat": {
                                    "type": "fractionWithPercentage",
                                    "value": accurate_passes,
                                    "total": passes,
                                },
                            },
                        },
                    }
                ],
            }
        ]
    }


def advanced_player_stats_payload(
    minutes: int,
    actions: int,
    passes: int,
    pass_accuracy: float,
    progressive_carries: int,
    progressive_carry_distance: float,
    pass_live: int,
) -> dict:
    return {
        "data": {
            "players": [
                {
                    "player": {"id": "player-1", "name": "Player One"},
                    "minutes_played": minutes,
                    "actions": actions,
                    "possession_value": {
                        "xt_total": 0.1,
                        "vaep_total": 0.2,
                    },
                    "passing": {
                        "passes": passes,
                        "pass_accuracy": pass_accuracy,
                        "progressive_passes": 2,
                        "progressive_pass_distance": 20.5,
                    },
                    "carrying": {
                        "carries": 8,
                        "carry_distance": 110.5,
                        "progressive_carries": progressive_carries,
                        "progressive_carry_distance": progressive_carry_distance,
                        "carries_into_final_third": 1,
                        "carries_into_box": 1,
                        "take_ons": 3,
                        "take_ons_won": 2,
                        "miscontrols": 1,
                        "dispossessed": 1,
                    },
                    "creation": {
                        "sca": 2,
                        "gca": 1,
                        "chances_created": 1,
                        "second_assists": 0,
                        "xag": 0.1,
                        "xg_chain": 0.4,
                        "xg_buildup": 0.3,
                        "sca_breakdown": {"pass_live": pass_live},
                    },
                    "defending": {
                        "tackles": 1,
                        "interceptions": 2,
                        "blocks": 1,
                        "clearances": 3,
                        "duels_won": 4,
                        "aerials": 2,
                        "aerials_won": 1,
                    },
                    "goalkeeping": None,
                }
            ]
        }
    }


def heatmap_payload(actions: int, cells: list[list[int]]) -> dict:
    return {
        "data": {
            "grid": {"length": 16, "width": 12, "frame": "acting_ltr"},
            "players": [
                {
                    "player": {"id": "player-1"},
                    "actions": actions,
                    "cells": cells,
                }
            ],
        }
    }


class PlayerSeasonStatsTests(unittest.TestCase):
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
                    name="League One",
                    country_code="FRA",
                    matches_checked=2,
                ),
                Team(id="team-1", name="Team One", image_url="team.png"),
                Player(
                    id="player-1",
                    name="Player One",
                    image_url="player.png",
                ),
                Match(
                    id="match-1",
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    match_date="2026-08-15",
                    status="finished",
                    home_team_id="team-1",
                    away_team_id="team-1",
                ),
                Match(
                    id="match-2",
                    league_key=LEAGUE_KEY,
                    season=SEASON,
                    match_date="2026-08-22",
                    status="finished",
                    home_team_id="team-1",
                    away_team_id="team-1",
                ),
                MatchPayload(
                    match_id="match-1",
                    endpoint="player_stats",
                    availability="available",
                    payload=player_stats_payload(90, 1, 0, 8.0, 20, 25),
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="player_stats",
                    availability="available",
                    payload=player_stats_payload(45, 0, 1, 6.0, 18, 20),
                ),
                MatchPayload(
                    match_id="match-1",
                    endpoint="advanced_player_stats",
                    availability="available",
                    payload=advanced_player_stats_payload(90, 100, 20, 80, 3, 40.5, 2),
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="advanced_player_stats",
                    availability="available",
                    payload=advanced_player_stats_payload(45, 50, 10, 100, 2, 24.5, 1),
                ),
                MatchPayload(
                    match_id="match-1",
                    endpoint="lineups",
                    availability="available",
                    payload={
                        "data": {
                            "home": {
                                "confirmed": True,
                                "starters": [{"player_id": "player-1"}],
                            },
                            "away": {"confirmed": True, "starters": []},
                        }
                    },
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="lineups",
                    availability="available",
                    payload={
                        "data": {
                            "home": {
                                "confirmed": True,
                                "starters": [{"player_id": "another-player"}],
                                "subs": [{"player_id": "player-1"}],
                            },
                            "away": {"confirmed": True, "starters": []},
                        }
                    },
                ),
            ]
        )
        self.session.commit()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_builds_player_rankings_with_per_90_values_and_images(self):
        result = get_top_5_player_season_stats(
            self.session, [LEAGUE_KEY], SEASON
        )

        self.assertEqual(result["player_count"], 1)
        player = result["players"][0]
        self.assertEqual(player["matches_played"], 2)
        self.assertEqual(player["image_url"], "player.png")
        self.assertEqual(player["team_image_url"], "team.png")
        groups = {group["key"]: group for group in player["groups"]}
        top_stats = {stat["key"]: stat for stat in groups["top_stats"]["stats"]}
        advanced_passing = {
            stat["key"]: stat
            for stat in groups["advanced_passing"]["stats"]
        }

        self.assertEqual(top_stats["goals"]["value"], 0.67)
        self.assertEqual(top_stats["goals"]["unit"], "per_90")
        self.assertEqual(top_stats["goals"]["season_total"], 1)
        self.assertIsNone(advanced_passing["pass_accuracy"]["season_total"])
        self.assertEqual(
            top_stats["big_chances_created"]["label"],
            "Big chances created par 90 min",
        )
        self.assertEqual(top_stats["accurate_passes"]["value"], 25.33)
        self.assertEqual(top_stats["accurate_passes"]["total"], 30)
        self.assertEqual(top_stats["accurate_passes"]["percentage"], 84.44)
        self.assertEqual(top_stats["accurate_passes"]["unit"], "per_90")
        self.assertEqual(advanced_passing["progressive_passes"]["value"], 2.67)
        self.assertEqual(advanced_passing["pass_accuracy"]["value"], 86.67)
        self.assertEqual(advanced_passing["pass_accuracy"]["unit"], "percent")

    def test_ranking_shows_a_transferred_player_once_in_the_current_club(self):
        self.session.add_all(
            [
                Team(id="team-2", name="Current Team", image_url="current-team.png"),
                Match(
                    id="match-3",
                    league_key="league-2",
                    season=SEASON,
                    match_date="2026-09-01",
                    status="finished",
                    home_team_id="team-2",
                    away_team_id="team-1",
                ),
                MatchPayload(
                    match_id="match-3",
                    endpoint="player_stats",
                    availability="available",
                    payload={
                        "data": [
                            {
                                "player": {
                                    "id": "player-1",
                                    "name": "Player One",
                                },
                                "team_id": "team-2",
                                "stats": [
                                    {
                                        "key": "top_stats",
                                        "stats": {
                                            "Minutes played": {
                                                "key": "minutes_played",
                                                "stat": {
                                                    "type": "integer",
                                                    "value": 90,
                                                },
                                            },
                                            "Goals": {
                                                "key": "goals",
                                                "stat": {
                                                    "type": "integer",
                                                    "value": 1,
                                                },
                                            },
                                        },
                                    }
                                ],
                            }
                        ]
                    },
                ),
            ]
        )
        self.session.commit()

        result = get_top_5_player_season_stats(
            self.session, [LEAGUE_KEY, "league-2"], SEASON
        )

        player = result["players"][0]
        self.assertEqual(result["player_count"], 1)
        self.assertEqual(player["matches_played"], 3)
        # Statistics cover the whole season, former club included.
        self.assertEqual(player["minutes_played"], 225)
        self.assertEqual(player["playing_time_pct"], 83.3)
        self.assertEqual(player["team_id"], "team-2")
        self.assertEqual(player["team_name"], "Current Team")
        self.assertEqual(player["team_image_url"], "current-team.png")
        self.assertEqual(player["current_league_key"], "league-2")

    def test_aggregates_match_stats_and_confirmed_starts(self):
        stats = get_player_season_stats(self.session, "player-1", SEASON)

        self.assertEqual(stats["matches_played"], 2)
        self.assertEqual(stats["starts"], 1)
        self.assertEqual(stats["minutes_played"], 135)
        self.assertEqual(stats["goals"], 0.67)
        self.assertEqual(stats["goals_total"], 1)
        self.assertEqual(stats["assists_total"], 1)
        self.assertEqual(stats["assists"], 0.67)
        # La note de match (retirée par PitchAPI) est ignorée, même dans les anciens matchs
        self.assertNotIn("average_rating", stats)
        self.assertFalse(any(stat["key"] == "rating_title"
                             for group in stats["groups"] for stat in group["stats"]))
        accurate_passes = next(
            stat
            for group in stats["groups"]
            for stat in group["stats"]
            if stat["key"] == "accurate_passes"
        )
        self.assertEqual(accurate_passes["value"], 25.33)
        self.assertEqual(accurate_passes["season_total"], 38)
        self.assertEqual(accurate_passes["total"], 30)
        self.assertEqual(accurate_passes["percentage"], 84.44)
        self.assertEqual(accurate_passes["unit"], "per_90")
        advanced_stats = {
            (group["key"], stat["key"]): stat
            for group in stats["groups"]
            if group["key"].startswith("advanced_")
            for stat in group["stats"]
        }
        self.assertEqual(
            advanced_stats[("advanced_carrying", "progressive_carries")]["value"],
            3.33,
        )
        self.assertEqual(
            advanced_stats[
                ("advanced_carrying", "progressive_carry_distance")
            ]["value"],
            43.33,
        )
        self.assertEqual(
            advanced_stats[("advanced_passing", "pass_accuracy")]["value"], 86.67
        )
        self.assertEqual(
            advanced_stats[
                ("advanced_creation_breakdown", "pass_live")
            ]["value"],
            2,
        )

    def test_unknown_player_has_no_season_stats(self):
        self.assertIsNone(
            get_player_season_stats(self.session, "missing-player", SEASON)
        )

    def test_aggregates_heatmap(self):
        self.session.add_all(
            [
                MatchPayload(
                    match_id="match-1",
                    endpoint="heatmaps",
                    availability="available",
                    payload=heatmap_payload(10, [[1, 2, 4], [3, 5, 6]]),
                ),
                MatchPayload(
                    match_id="match-2",
                    endpoint="heatmaps",
                    availability="available",
                    payload=heatmap_payload(7, [[1, 2, 3], [4, 6, 4]]),
                ),
            ]
        )
        self.session.commit()

        stats = get_player_season_stats(self.session, "player-1", SEASON)
        self.assertEqual(
            stats["heatmap"],
            {
                "length": 16,
                "width": 12,
                "frame": "acting_ltr",
                "actions": 11.33,
                "matches": 2,
                "cells": [
                    {"x": 1, "y": 2, "actions": 4.67},
                    {"x": 3, "y": 5, "actions": 4},
                    {"x": 4, "y": 6, "actions": 2.67},
                ],
            },
        )


if __name__ == "__main__":
    unittest.main()
