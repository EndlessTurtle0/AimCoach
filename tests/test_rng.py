import collections
import json
import math
import os
import random
import tempfile
import unittest

from tests.helpers import make_session
from aim_coach.bot import Bot, play
from aim_coach.geometry import angles_from_vec
from aim_coach.spawn import DelayPlanner, PositionPlanner, ShuffledBag


class Bags(unittest.TestCase):
    def test_every_item_once_per_round_and_no_boundary_repeat(self):
        rng = random.Random(3)
        bag = ShuffledBag(range(5), rng)
        draws = [bag.draw() for _ in range(50)]
        for r in range(10):
            self.assertEqual(sorted(draws[r * 5:(r + 1) * 5]), [0, 1, 2, 3, 4])
        self.assertTrue(all(a != b for a, b in zip(draws, draws[1:])))

    def test_delays_cover_short_medium_and_long(self):
        rng = random.Random(4)
        dp = DelayPlanner(0.5, 2.0, rng, bins=5)
        ds = [dp.next() for _ in range(50)]
        self.assertTrue(all(0.5 <= d <= 2.0 for d in ds))
        bins = collections.Counter(min(4, int((d - 0.5) / 1.5 * 5)) for d in ds)
        self.assertEqual(set(bins.values()), {10})  # exactly even


class Positions(unittest.TestCase):
    def test_wall_is_covered_evenly(self):
        rng = random.Random(1)
        pp = PositionPlanner(rng, 8.0, 4.5, 0.0, cols=5, rows=3)
        lim_x, lim_y = 4.0 - 0.25, 2.25 - 0.25
        cells = collections.Counter()
        last = None
        for _ in range(150):
            x, y = pp.next(0.5, [], last)
            last = (x, y)
            c = min(4, int((x + lim_x) / (2 * lim_x) * 5))
            r = min(2, int((y + lim_y) / (2 * lim_y) * 3))
            cells[(c, r)] += 1
        self.assertEqual(len(cells), 15)
        self.assertLessEqual(max(cells.values()) - min(cells.values()), 4)

    def test_consecutive_spawns_are_not_on_top_of_each_other(self):
        rng = random.Random(2)
        pp = PositionPlanner(rng, 8.0, 4.5, 0.1)
        last, close = None, 0
        for _ in range(200):
            x, y = pp.next(0.5, [], last)
            if last and math.hypot(x - last[0], y - last[1]) < 0.28 * 4.5:
                close += 1
            last = (x, y)
        self.assertLess(close, 10)

    def test_far_flick_uses_all_distance_buckets(self):
        rng = random.Random(5)
        pp = PositionPlanner(rng, 14.0, 6.0, 0.0, pattern="far_flick", min_jump=3.0)
        last, dists = (0.0, 0.0), []
        for _ in range(120):
            x, y = pp.next(0.6, [], last)
            dists.append(math.hypot(x - last[0], y - last[1]))
            last = (x, y)
        self.assertGreater(min(dists), 2.5)
        buckets = collections.Counter(min(3, int((d - 3.0) / 3.0)) for d in dists)
        self.assertGreaterEqual(len(buckets), 3)

    def test_dead_zone_is_respected(self):
        rng = random.Random(6)
        pp = PositionPlanner(rng, 8.0, 4.5, 0.3)
        for _ in range(200):
            x, y = pp.next(0.5, [], None)
            self.assertGreaterEqual(math.hypot(x / 4.0, y / 2.25), 0.3 - 1e-9)


class SessionRandomness(unittest.TestCase):
    def _spawns(self, seed, bot_seed=1):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.jsonl")
            s = make_session("grid_burst", "P3", seed=seed, path=p, duration=8)
            play(s, Bot(0.6, seed=bot_seed), fps=120)
            return [(e["x"], e["y"]) for e in map(json.loads, open(p)) if e["type"] == "target_spawn"]

    def test_same_seed_replays_exactly_and_different_seeds_differ(self):
        self.assertEqual(self._spawns(11), self._spawns(11))
        self.assertNotEqual(self._spawns(11), self._spawns(12))

    def test_header_records_the_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "s.jsonl")
            s = make_session("grid_burst", "P3", seed=77, path=p, duration=5)
            play(s, Bot(0.5))
            self.assertEqual(json.loads(open(p).readline())["rng_seed"], 77)

    def test_strafe_directions_are_balanced(self):
        counts = collections.Counter()
        for seed in range(40):
            s = make_session("strafe_chase", "P3", seed=seed)
            s.update(0.01, 0, 0)
            s.update(0.5, 0, 0)
            for tg in s.targets:
                counts[tg.state["dir"]] += 1
        self.assertGreater(min(counts.values()), 12)


class NewDrills(unittest.TestCase):
    def test_sequence_shot_enforces_order(self):
        s = make_session("sequence_shot", "P1", seed=3)
        s.update(0.01, 0, 0)
        for _ in range(60):
            s.update(1 / 60, 0, 0)
        ts = sorted(s.targets, key=lambda t: t.seq)
        self.assertEqual([t.seq for t in ts], [1, 2, 3])
        self.assertEqual([t.correct for t in ts], [True, False, False])
        y, p = angles_from_vec(ts[1].pos)
        res = s.shoot(y, p)                       # hitting number 2 first is wrong
        self.assertFalse(res["hit"])
        self.assertEqual(len(s.targets), 3)
        for tg in ts:                              # now in the right order
            y, p = angles_from_vec(tg.pos)
            self.assertTrue(s.shoot(y, p)["hit"])
        self.assertEqual(s.kills, 3)

    def test_combo_multiplier_grows_and_resets(self):
        s = make_session("grid_burst", "P2", seed=9)
        s.update(0.01, 0, 0)
        for _ in range(30):
            s.update(1 / 60, 0, 0)
        for _ in range(4):
            tg = s.targets[0]
            y, p = angles_from_vec(tg.pos)
            s.shoot(y, p)
            for _ in range(20):
                s.update(1 / 60, y, p)
        shots = [e for e in s.log.lines if e["type"] == "shot"]
        self.assertEqual([e["multiplier"] for e in shots], [1.0, 1.05, 1.1, 1.15])
        self.assertEqual(s.streak, 4)
        s.shoot(80.0, 0.0)
        self.assertEqual(s.streak, 0)
        self.assertEqual(s.best_streak, 4)

    def test_reactive_target_bursts_away_when_tracked_too_long(self):
        s = make_session("reactive_follow", "P3", seed=2, duration=30)
        s.update(0.01, 0, 0)
        s.update(0.2, 0, 0)
        tg = s.targets[0]
        burst = False
        for _ in range(600):
            y, p = angles_from_vec(tg.pos)
            s.update(1 / 120, y, p)               # crosshair glued to the target
            if tg.state["burst"] > 0:
                burst = True
                break
        self.assertTrue(burst)

    def test_new_maneuvers_move_and_stay_inside(self):
        for did in ("bounce_shot", "hop_shot"):
            s = make_session(did, "P5", seed=4, duration=20)
            s.update(0.01, 0, 0)
            s.update(0.3, 0, 0)
            tg = s.targets[0]
            start = (tg.x, tg.y)
            moved = 0.0
            for _ in range(1200):
                s.update(1 / 120, 0, 0)
                moved = max(moved, math.hypot(tg.x - start[0], tg.y - start[1]))
                self.assertLessEqual(abs(tg.x), s.hw)
                self.assertLessEqual(abs(tg.y), s.hh)
            self.assertGreater(moved, 1.0, did)


class FooterHasQualityFields(unittest.TestCase):
    def test_footer_reports_frame_stats_and_streak(self):
        s = make_session("grid_burst", "P3", seed=1, duration=6)
        play(s, Bot(0.8), fps=100)
        r = s.result
        self.assertAlmostEqual(r["avg_fps"], 100, delta=3)
        self.assertIn("p99_frame_ms", r)
        self.assertGreaterEqual(r["best_streak"], 1)


if __name__ == "__main__":
    unittest.main()
