import unittest
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.enrichment import played_for, save_player
from app.matching import match_squad, match_teams
from app.models import Base, Player, PlayerProfile


def people(*names: str) -> list[dict]:
    return [{"id": name, "name": name} for name in names]


class MatchingTests(unittest.TestCase):
    def match(self, players: list[str], candidates: list[str]) -> dict[str, str]:
        found = match_squad(people(*players), people(*candidates))
        return {key: item["name"] for key, item in found.items()}

    def test_accents_word_order_and_short_names(self):
        self.assertEqual(
            self.match(
                ["Đorđe Petrović", "Son Heung-min", "Abner", "Matthew O'Riley"],
                ["Djordje Petrovic", "Heung-Min Son", "Abner Vinícius", "Matt O'Riley"],
            ),
            {
                "Đorđe Petrović": "Djordje Petrovic",
                "Son Heung-min": "Heung-Min Son",
                "Abner": "Abner Vinícius",
                "Matthew O'Riley": "Matt O'Riley",
            },
        )

    def test_ambiguous_names_are_left_out(self):
        self.assertEqual(self.match(["Gabriel"], ["Gabriel Jesus", "Gabriel Silva"]), {})
        self.assertEqual(self.match(["Jean Dupont"], ["Luc Martin"]), {})

    def test_clubs_are_paired_by_their_players(self):
        squad = ["A One", "B Two", "C Three", "D Four", "E Five"]
        self.assertEqual(
            match_teams(
                {"rennes": squad, "other": ["Z Last"]},
                {7: [*squad, "F Six"], 8: ["Y Else"]},
            ),
            {"rennes": 7},
        )


class ProfileTests(unittest.TestCase):
    def test_club_confirmation(self):
        transfers = {
            "transfers": [
                {"transfer_date": "2026-08-27", "from_team_id": 107, "to_team_id": 2}
            ]
        }
        self.assertTrue(played_for(transfers, 107, "2025-01-01"))
        self.assertFalse(played_for(transfers, 10, "2025-01-01"))
        self.assertFalse(played_for(transfers, 107, "2026-09-01"))

    def test_stable_facts_survive_an_incomplete_update(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            session.add(Player(id="p", name="Player"))
            full = {
                "id": 1,
                "date_of_birth": "2000-01-02",
                "height_cm": 180,
                "preferred_foot": "L",
                "contract_until": "2028-06-30",
                "market_value_eur": 5_000_000,
            }
            save_player(session, "p", full)
            session.commit()
            save_player(session, "p", {"id": 1, "preferred_foot": ""})
            session.commit()
            row = session.get(PlayerProfile, "p")
            self.assertEqual(row.date_of_birth, date(2000, 1, 2))
            self.assertEqual(row.preferred_foot, "left")
            self.assertIsNone(row.contract_until)
            self.assertIsNone(row.market_value_eur)


if __name__ == "__main__":
    unittest.main()
