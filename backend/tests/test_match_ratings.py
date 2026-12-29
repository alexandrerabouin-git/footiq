import unittest

from app.analysis.match_ratings import STARTER_GROUPS, match_group
from app.analysis.catalog import KEY_STATS


class MatchGroupTests(unittest.TestCase):
    def test_starter_is_rated_at_the_position_held_that_day(self):
        self.assertEqual(match_group(("Ailier", True), "Latéral"), "Ailier")
        self.assertEqual(match_group(("Défenseur latéral", True), "Ailier"), "Latéral")
        self.assertEqual(match_group(("Milieu latéral", True), "Milieu central"), "Ailier")

    def test_substitute_keeps_usual_position_within_the_same_line(self):
        self.assertEqual(match_group(("Attaquant", False), "Ailier"), "Ailier")
        self.assertEqual(match_group(("Défenseur", False), "Latéral"), "Latéral")

    def test_substitute_in_another_line_uses_that_line(self):
        self.assertEqual(match_group(("Milieu", False), "Avant-centre"), "Milieu")
        self.assertEqual(match_group(("Attaquant", False), "Défenseur central"), "Attaquant")

    def test_no_lineup_falls_back_to_usual_position(self):
        self.assertEqual(match_group(None, "Gardien"), "Gardien")
        self.assertIsNone(match_group(None, None))

    def test_every_role_has_key_stats(self):
        for group in set(STARTER_GROUPS.values()):
            self.assertIn(group, KEY_STATS)


if __name__ == "__main__":
    unittest.main()
