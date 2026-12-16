import unittest

from app.pitchapi import extract_players


def player_row(player_id: str, minutes: int | None, saves: int = 0) -> dict:
    top_stats = {
        "Saves": {
            "key": "saves",
            "stat": {"type": "integer", "value": saves},
        }
    }
    if minutes is not None:
        top_stats["Minutes played"] = {
            "key": "minutes_played",
            "stat": {"type": "integer", "value": minutes},
        }
    return {
        "player": {"id": player_id, "name": "Player One"},
        "team_id": "team-1",
        "stats": [
            {
                "stats": top_stats,
            }
        ],
    }


class PlayerImportTests(unittest.TestCase):
    def test_imports_players_with_activity_and_excludes_inactive_rows(self):
        payload = {
            "data": [
                player_row("unused-player", 0),
                {"player": {"id": "empty-player"}, "team_id": "team-1", "stats": []},
                player_row("played-player", 12),
                player_row("activity-only-player", None, saves=4),
            ]
        }

        players = extract_players(payload)

        self.assertEqual(
            [player["id"] for player in players],
            ["played-player", "activity-only-player"],
        )


if __name__ == "__main__":
    unittest.main()
