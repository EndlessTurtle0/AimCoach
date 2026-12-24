import unittest

from aim_coach import progress as pg


class Progress(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(pg.level_info(0)[:3], (1, 0, 150))
        self.assertEqual(pg.level_info(149)[0], 1)
        self.assertEqual(pg.level_info(150)[:3], (2, 0, 200))
        self.assertEqual(pg.level_info(350)[0], 3)
        self.assertEqual(pg.level_info(10 ** 6)[3], "Legend")

    def test_xp_rules(self):
        self.assertEqual(pg.xp_for_session(0), 20)
        self.assertEqual(pg.xp_for_session(5000), 20 + 150)
        self.assertEqual(pg.xp_for_session(5000, new_best=True, daily=True), 20 + 150 + 25 + 50)
        self.assertEqual(pg.xp_for_session(10 ** 7), 20 + 300)
        self.assertEqual(pg.xp_for_session(5000, completed=False), 0)

    def test_streaks(self):
        self.assertEqual(pg.update_streak(None, 0, "2026-12-05"), (1, "2026-12-05"))
        self.assertEqual(pg.update_streak("2026-12-05", 3, "2026-12-05"), (3, "2026-12-05"))
        self.assertEqual(pg.update_streak("2026-12-04", 3, "2026-12-05"), (4, "2026-12-05"))
        self.assertEqual(pg.update_streak("2026-12-01", 3, "2026-12-05"), (1, "2026-12-05"))

    def test_daily_drill_is_stable_and_varies(self):
        ids = [f"d{i}" for i in range(20)]
        self.assertEqual(pg.daily_drill(ids, "2026-12-05"), pg.daily_drill(list(reversed(ids)), "2026-12-05"))
        picks = {pg.daily_drill(ids, f"2026-12-{d:02d}") for d in range(1, 29)}
        self.assertGreater(len(picks), 8)

    def test_apply_session_awards_daily_bonus_once(self):
        p = {}
        a = pg.apply_session(p, 5000, True, True, "2026-12-05")
        self.assertTrue(a["daily_bonus"])
        self.assertEqual(a["gain"], 20 + 150 + 25 + 50)
        b = pg.apply_session(p, 5000, False, True, "2026-12-05")
        self.assertFalse(b["daily_bonus"])
        self.assertEqual(p["day_streak"], 1)


if __name__ == "__main__":
    unittest.main()
