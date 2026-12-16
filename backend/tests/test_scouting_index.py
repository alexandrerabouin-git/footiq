import unittest

from app.analysis import scouting, snapshots


class ScoutingNamesTests(unittest.TestCase):
    def test_level_index_does_not_shadow_the_player_index_endpoint(self):
        # scouting.player_index : liste des joueurs proposés à la recherche (sans argument)
        # scouting.level_index : indice de niveau d'un joueur
        self.assertIs(scouting.level_index, snapshots.player_index)
        self.assertIsNot(scouting.player_index, snapshots.player_index)


if __name__ == "__main__":
    unittest.main()
