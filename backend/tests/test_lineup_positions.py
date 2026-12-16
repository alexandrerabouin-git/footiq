import unittest
from collections import Counter

from app.positions import (
    _add_secondary,
    _add_sides,
    _formation_line_roles,
    _line_sides,
    _parse_formation_line_sizes,
    _resolve_position_votes,
    _split_wide_midfielders,
)


def players_at(*pitch_y: float) -> list[dict]:
    return [
        {"player_id": f"player-{index}", "pitch_y": value}
        for index, value in enumerate(pitch_y)
    ]


class FormationLineRoleTests(unittest.TestCase):
    def test_zero_forward_line_is_valid_for_460(self):
        self.assertEqual(_parse_formation_line_sizes("4-6-0"), [4, 6, 0])
        self.assertEqual(_parse_formation_line_sizes("4-0-6"), [])

    def test_four_defenders_distinguish_laterals_and_centre_backs(self):
        roles = _formation_line_roles(
            players_at(0.13, 0.38, 0.63, 0.88), 0, [4, 2, 3, 1]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Défenseur latéral",
                "player-1": "Défenseur central",
                "player-2": "Défenseur central",
                "player-3": "Défenseur latéral",
            },
        )

    def test_front_three_distinguishes_wingers_and_centre_forward(self):
        roles = _formation_line_roles(
            players_at(0.16, 0.5, 0.84), 2, [4, 3, 3]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Ailier",
                "player-1": "Avant-centre",
                "player-2": "Ailier",
            },
        )

    def test_343_has_wingers_but_352_has_two_centre_forwards(self):
        front_three = _formation_line_roles(
            players_at(0.21, 0.5, 0.79), 2, [3, 4, 3]
        )
        front_two = _formation_line_roles(players_at(0.3, 0.7), 2, [3, 5, 2])

        self.assertEqual(
            list(front_three.values()), ["Ailier", "Avant-centre", "Ailier"]
        )
        self.assertEqual(
            list(front_two.values()), ["Avant-centre", "Avant-centre"]
        )

    def test_two_strikers_are_both_centre_forwards(self):
        roles = _formation_line_roles(players_at(0.3, 0.7), 2, [4, 4, 2])

        self.assertEqual(set(roles.values()), {"Avant-centre"})

    def test_4231_attacking_midfield_three_has_wingers_on_the_sides(self):
        roles = _formation_line_roles(
            players_at(0.16, 0.5, 0.84), 2, [4, 2, 3, 1]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Ailier",
                "player-1": "Milieu offensif",
                "player-2": "Ailier",
            },
        )

    def test_five_defenders_use_pistons_and_three_centre_backs(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.3, 0.5, 0.7, 0.9), 0, [5, 3, 2]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Piston",
                "player-1": "Défenseur central",
                "player-2": "Défenseur central",
                "player-3": "Défenseur central",
                "player-4": "Piston",
            },
        )

    def test_three_defenders_and_midfield_four_use_pistons(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.4, 0.6, 0.9), 1, [3, 4, 3]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Piston",
                "player-1": "Milieu",
                "player-2": "Milieu",
                "player-3": "Piston",
            },
        )

    def test_3241_attacking_four_are_wingers_and_attacking_midfielders(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.35, 0.65, 0.9), 2, [3, 2, 4, 1]
        )

        self.assertEqual(
            roles,
            {
                "player-0": "Ailier",
                "player-1": "Milieu offensif",
                "player-2": "Milieu offensif",
                "player-3": "Ailier",
            },
        )

    def test_460_without_forward_line_keeps_six_players_in_midfield(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.25, 0.4, 0.6, 0.75, 0.9), 1, [4, 6, 0]
        )

        self.assertEqual(set(roles.values()), {"Milieu"})

    def test_5141_midfield_three_are_attacking_midfielders(self):
        roles = _formation_line_roles(
            players_at(0.16, 0.5, 0.84), 2, [5, 1, 3, 1]
        )

        self.assertEqual(set(roles.values()), {"Milieu offensif"})

    def test_541_wide_midfielders_remain_midfielders(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.4, 0.6, 0.9), 1, [5, 4, 1]
        )

        self.assertEqual(set(roles.values()), {"Milieu"})

    def test_4141_wide_midfield_row_remains_midfield(self):
        roles = _formation_line_roles(
            players_at(0.1, 0.4, 0.6, 0.9), 2, [4, 1, 4, 1]
        )

        self.assertEqual(set(roles.values()), {"Milieu"})

    def test_4132_three_midfielders_are_not_mistaken_for_attacking_mids(self):
        roles = _formation_line_roles(
            players_at(0.15, 0.5, 0.85), 2, [4, 1, 3, 2]
        )

        self.assertEqual(set(roles.values()), {"Milieu"})


class SecondaryTests(unittest.TestCase):
    def secondary(self, main: str, *starts: str) -> str | None:
        positions = {"p": {"position_label": main}}
        _add_secondary(positions, {"p": [(label, "Attaquant") for label in starts]})
        return positions["p"]["secondary_label"]

    def test_secondary_needs_thirty_percent_and_two_starts(self):
        main = "Avant-centre"
        wing = "Ailier droit"
        self.assertEqual(self.secondary(main, *[main] * 7, *[wing] * 3), wing)
        self.assertIsNone(self.secondary(main, *[main] * 8, *[wing] * 2))
        self.assertIsNone(self.secondary(main, main, wing))
        self.assertIsNone(self.secondary(main))

    def test_tie_goes_to_the_latest(self):
        self.assertEqual(
            self.secondary("a", *"aaaa", "b", "b", "c", "c"), None
        )
        self.assertEqual(self.secondary("a", "a", "a", "b", "b", "c", "c"), "c")

    def test_flat_midfield_has_wide_players(self):
        line = players_at(0.1, 0.4, 0.6, 0.9)
        roles = _split_wide_midfielders(
            line, _formation_line_roles(line, 1, [4, 4, 2])
        )
        self.assertEqual(
            list(roles.values()),
            ["Milieu latéral", "Milieu", "Milieu", "Milieu latéral"],
        )


class SideTests(unittest.TestCase):
    def test_only_wide_players_get_a_side(self):
        line = players_at(0.13, 0.38, 0.63, 0.88)
        roles = _formation_line_roles(line, 0, [4, 4, 2])
        self.assertEqual(
            _line_sides(line, roles), {"player-0": "gauche", "player-3": "droit"}
        )

    def test_most_frequent_side_of_the_main_role_then_latest(self):
        positions = {
            "a": {"position_label": "Ailier"},
            "b": {"position_label": "Défenseur latéral"},
            "c": {"position_label": "Piston"},
            "d": {"position_label": "Défenseur central"},
        }
        _add_sides(
            positions,
            {
                ("a", "Ailier"): ["droit", "droit", "gauche"],
                ("a", "Piston"): ["gauche"] * 5,
                ("b", "Défenseur latéral"): ["droit", "gauche"],
                ("d", "Piston"): ["droit"],
            },
        )
        self.assertEqual(
            [positions[key]["position_label"] for key in "abcd"],
            ["Ailier droit", "Latéral gauche", "Piston", "Défenseur central"],
        )


class PositionVoteTests(unittest.TestCase):
    def test_tied_roles_within_category_use_the_latest_role(self):
        positions = _resolve_position_votes(
            {
                "player-1": Counter(
                    {"Défenseur latéral": 2, "Défenseur central": 2}
                )
            },
            {},
            {"player-1": ["Défenseur central"]},
        )

        self.assertEqual(
            positions["player-1"],
            {
                "position_label": "Défenseur central",
                "position_category": "Défenseur",
            },
        )

    def test_most_frequent_category_beats_the_latest_role(self):
        positions = _resolve_position_votes(
            {
                "player-1": Counter(
                    {"Piston": 4, "Milieu offensif": 1, "Milieu": 1}
                )
            },
            {},
            {"player-1": ["Milieu"]},
        )

        self.assertEqual(
            positions["player-1"],
            {"position_label": "Piston", "position_category": "Défenseur"},
        )

    def test_tie_ignores_a_more_recent_role_that_is_not_tied(self):
        positions = _resolve_position_votes(
            {"player-1": Counter({"Ailier": 5, "Avant-centre": 5, "Milieu offensif": 1})},
            {},
            {
                "player-1": ["Ailier"] * 5 + ["Avant-centre"] * 5 + ["Milieu offensif"],
            },
        )

        self.assertEqual(
            positions["player-1"],
            {"position_label": "Avant-centre", "position_category": "Attaquant"},
        )

    def test_starter_role_takes_precedence_over_substitute_category(self):
        positions = _resolve_position_votes(
            {"player-1": Counter({"Ailier": 3})},
            {"player-1": Counter({"Gardien": 5})},
            {"player-1": ["Gardien"]},
        )

        self.assertEqual(
            positions["player-1"],
            {"position_label": "Ailier", "position_category": "Attaquant"},
        )

    def test_substitute_category_is_kept_as_fallback(self):
        positions = _resolve_position_votes(
            {},
            {"player-1": Counter({"Défenseur": 1})},
            {"player-1": ["Défenseur"]},
        )

        self.assertEqual(
            positions["player-1"],
            {"position_label": "Défenseur", "position_category": "Défenseur"},
        )

    def test_tied_categories_use_the_latest_detailed_role(self):
        positions = _resolve_position_votes(
            {"player-1": Counter({"Défenseur latéral": 2, "Ailier": 2})},
            {},
            {"player-1": ["Ailier"]},
        )

        self.assertEqual(
            positions["player-1"],
            {"position_label": "Ailier", "position_category": "Attaquant"},
        )


if __name__ == "__main__":
    unittest.main()
