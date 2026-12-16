import unittest
from types import SimpleNamespace

from app.analysis import snapshots
from app.analysis.catalog import KEY_STATS


class SnapshotIndexTests(unittest.TestCase):
    """Indice de « Qui monte » : moyenne pondérée des centiles sur les stats clés du poste."""

    def test_weighted_mean_of_key_stats(self):
        group = "Avant-centre"
        weights = KEY_STATS[group]
        player = SimpleNamespace(group=group, percentiles={k: 80.0 for k, _ in weights})
        self.assertEqual(snapshots.player_index(player), 80.0)
        player.percentiles[weights[0][0]] = 0.0
        total = sum(w for _, w in weights)
        expected = round((80 * (total - weights[0][1])) / total, 1)
        self.assertEqual(snapshots.player_index(player), expected)

    def test_missing_stats_are_ignored_and_unknown_group_has_no_index(self):
        group = "Ailier"
        key, _ = KEY_STATS[group][0]
        self.assertEqual(snapshots.player_index(SimpleNamespace(group=group, percentiles={key: 64.0})), 64.0)
        self.assertIsNone(snapshots.player_index(SimpleNamespace(group=None, percentiles={})))


if __name__ == "__main__":
    unittest.main()
