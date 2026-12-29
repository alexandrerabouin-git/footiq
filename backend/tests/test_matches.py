import unittest

from app.analysis.matches import (
    _cancelled_goals, _curated, _number, _player_rows, _scores_before, _team_stats,
)


class NumberTests(unittest.TestCase):
    def test_reads_the_leading_number(self):
        self.assertEqual(_number("652 (91%)"), 652)
        self.assertEqual(_number("1.44"), 1.44)
        self.assertEqual(_number(3), 3.0)
        self.assertIsNone(_number(""))
        self.assertIsNone(_number("n/a"))


class TeamStatsTests(unittest.TestCase):
    def test_keeps_full_match_and_converts_distance(self):
        payload = {"data": {"periods": [
            {"period": "FirstHalf", "groups": [{"items": [
                {"key": "BallPossesion", "home": "60", "away": "40"}]}]},
            {"period": "All", "groups": [{"items": [
                {"key": "BallPossesion", "home": "76", "away": "24"},
                {"key": "physical_metrics_distance_covered", "home": "121377", "away": "118000"},
                {"key": "unknown", "home": "1", "away": "2"},
            ]}]},
        ]}}
        rows = {r["key"]: r for r in _team_stats(payload)}
        self.assertEqual((rows["BallPossesion"]["home"], rows["BallPossesion"]["away"]), (76, 24))
        self.assertEqual(rows["physical_metrics_distance_covered"]["home"], 121.4)
        self.assertNotIn("unknown", rows)


class PlayerRowsTests(unittest.TestCase):
    def test_merges_basic_and_advanced_stats_without_rating(self):
        basic = {"data": [{
            "player": {"id": "p1", "name": "A"}, "team_id": "t1",
            "stats": [{"key": "top_stats", "stats": {
                "Minutes": {"key": "minutes_played", "stat": {"value": 90}},
                "Rating": {"key": "rating_title", "stat": {"value": 7.1}},
                "Goals": {"key": "goals", "stat": {"value": 1}},
            }}, {"key": "duels", "stats": {
                "Aerials": {"key": "aerials_won", "stat": {"value": 2, "total": 5}},
            }}],
        }]}
        advanced = {"data": {"players": [{
            "player": {"id": "p1"}, "passing": {"key_passes": 3, "pass_accuracy": 88.5},
        }]}}
        rows = _player_rows(basic, advanced)
        groups = rows["p1"]["groups"]
        self.assertNotIn("rating_title", groups["top_stats"])
        self.assertEqual(groups["duels"]["aerials_won"], (2.0, 5))
        self.assertEqual(groups["advanced_passing"]["key_passes"], (3.0, None))
        themes = {t["label"]: {s["key"]: s for s in t["stats"]} for t in _curated(groups)}
        self.assertEqual(themes["Finition"]["goals"]["value"], 1.0)
        self.assertEqual(themes["Création"]["key_passes"]["value"], 3.0)
        self.assertEqual(themes["Passes"]["pass_accuracy"]["unit"], "percent")
        self.assertEqual(themes["Défense"]["aerials_won"]["total"], 5)

    def test_theme_with_only_zeros_is_hidden(self):
        groups = {"attack": {"goals": (0.0, None), "total_shots": (0.0, None)},
                  "defense": {"interceptions": (2.0, None)}}
        labels = [t["label"] for t in _curated(groups)]
        self.assertNotIn("Finition", labels)
        self.assertIn("Défense", labels)


class CancelledGoalsTests(unittest.TestCase):
    def test_goal_that_does_not_change_the_score_is_dropped(self):
        goal = lambda h, a: {"event_type": "goal", "score_home": h, "score_away": a}
        events = [goal(0, 0), goal(1, 0), {"event_type": "yellowcard"}, goal(1, 0), goal(2, 0)]
        # 41e en double : un seul des deux buts à 1-0 a compté ; final 3-0
        self.assertEqual(_cancelled_goals(events, 3, 0), {1})

    def test_last_goal_checked_against_final_score(self):
        goal = lambda h, a: {"event_type": "goal", "score_home": h, "score_away": a}
        self.assertEqual(_cancelled_goals([goal(0, 0), goal(1, 0)], 1, 0), {1})
        self.assertEqual(_cancelled_goals([goal(0, 0), goal(1, 0)], 2, 0), set())



class ScoreConventionTests(unittest.TestCase):
    @staticmethod
    def goal(team, h, a):
        return {"event_type": "goal", "team_id": team, "score_home": h, "score_away": a}

    def test_score_after_goal_is_brought_back_to_score_before(self):
        # Fulham 0-4 Brighton, synchro du 29/12 : 0-1, 0-2, 0-3, 0-4
        events = [self.goal("B", 0, n) for n in (1, 2, 3, 4)]
        fixed = _scores_before(events, "F", 0, 4)
        self.assertEqual([e["score_away"] for e in fixed], [0, 1, 2, 3])
        self.assertEqual(_cancelled_goals(fixed, 0, 4), set())

    def test_score_before_goal_is_kept(self):
        events = [self.goal("H", 0, 0), {"event_type": "yellowcard"}, self.goal("A", 1, 0)]
        self.assertIs(_scores_before(events, "H", 1, 1), events)

    def test_own_goal_after_convention(self):
        # but contre son camp : team_id est l'équipe qui en profite
        events = [self.goal("A", 0, 1), self.goal("H", 1, 1)]
        fixed = _scores_before(events, "H", 1, 1)
        self.assertEqual([(e["score_home"], e["score_away"]) for e in fixed], [(0, 0), (0, 1)])


if __name__ == "__main__":
    unittest.main()
