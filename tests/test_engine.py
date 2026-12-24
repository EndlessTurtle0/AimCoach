import os
import tempfile
import unittest

from tests.helpers import make_session
from aim_coach import drills
from aim_coach.bot import Bot, play
import validate_log


class EveryDrillPlaysAndLogsValidly(unittest.TestCase):
    def test_all_drills_all_presets_bot_session_validates(self):
        ids = list(drills.load_all())
        self.assertEqual(len(ids), 20)
        with tempfile.TemporaryDirectory() as tmp:
            for did in ids:
                for preset in ("P1", "P3", "P5"):
                    path = os.path.join(tmp, f"{did}_{preset}.jsonl")
                    s = make_session(did, preset, seed=7, path=path, duration=10)
                    play(s, Bot(0.6, seed=3), fps=120)
                    self.assertEqual(s.phase, "finished", (did, preset))
                    self.assertEqual(validate_log.validate(path), "complete", (did, preset))
                    # exactly one 100 Hz sample per 10 ms of drill time
                    n = sum(1 for ln in open(path) if '"aim_sample"' in ln)
                    self.assertAlmostEqual(n, 1000, delta=2, msg=(did, preset))

    def test_sample_rate_is_independent_of_frame_rate(self):
        counts = []
        with tempfile.TemporaryDirectory() as tmp:
            for fps in (30, 60, 144, 240):
                p = os.path.join(tmp, f"f{fps}.jsonl")
                s = make_session("grid_burst", "P3", path=p, duration=8)
                play(s, Bot(0.5), fps=fps)
                counts.append(sum(1 for ln in open(p) if '"aim_sample"' in ln))
                self.assertEqual(validate_log.validate(p), "complete")
        for c in counts:
            self.assertAlmostEqual(c, 800, delta=2)


class Behaviour(unittest.TestCase):
    def test_skilled_bot_scores_more_than_unskilled(self):
        hi = play(make_session("grid_burst", "P3", seed=5, duration=20), Bot(0.95, seed=1))
        lo = play(make_session("grid_burst", "P3", seed=5, duration=20), Bot(0.1, seed=1))
        self.assertGreater(hi.result["score"], lo.result["score"])
        self.assertGreater(hi.result["kills"], lo.result["kills"])

    def test_shot_records_hit_and_removes_target(self):
        s = make_session("grid_burst", "P3", seed=2)
        s.update(0.05, 0.0, 0.0)
        s.update(0.5, 0.0, 0.0)
        tg = s.targets[0]
        from aim_coach.geometry import angles_from_vec
        yaw, pitch = angles_from_vec(tg.pos)
        res = s.shoot(yaw, pitch)
        self.assertTrue(res["hit"])
        self.assertNotIn(tg, s.targets)
        self.assertEqual(s.kills, 1)

    def test_miss_records_error_and_keeps_target(self):
        s = make_session("grid_burst", "P3", seed=2)
        s.update(0.05, 0.0, 0.0)
        s.update(0.5, 0.0, 0.0)
        n = len(s.targets)
        res = s.shoot(60.0, 0.0)  # looking far away
        self.assertFalse(res["hit"])
        self.assertEqual(len(s.targets), n)
        self.assertEqual(s.misses, 1)

    def test_tracking_drill_ignores_clicks_and_counts_time_on_target(self):
        s = make_session("smooth_follow", "P2", seed=4, duration=10)
        play(s, Bot(0.9, seed=2), fps=120)
        r = s.result
        self.assertEqual(r["shots"], 0)
        self.assertGreater(r["tracking_time_on_target_pct"], 30)
        self.assertGreater(r["score"], 0)

    def test_pause_freezes_clock_and_logs_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "p.jsonl")
            s = make_session("grid_burst", "P3", path=p, duration=6)
            for _ in range(120):
                s.update(1 / 120, 0, 0)
            t_before = s.t
            s.pause()
            for _ in range(240):
                s.update(1 / 120, 0, 0)
            self.assertEqual(s.t, t_before)
            self.assertIsNone(s.shoot(0, 0))
            s.resume(wall_delta_s=2.0)
            play(s, Bot(0.5), fps=120)
            self.assertEqual(validate_log.validate(p), "complete")
            self.assertAlmostEqual(s.result["pause_total_s"], 2.0, places=1)
            types = [__import__("json").loads(x)["type"] for x in open(p)]
            self.assertEqual(types.count("session_paused"), 1)
            self.assertEqual(types.count("session_resumed"), 1)

    def test_abandoned_session_log_is_valid_but_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "a.jsonl")
            s = make_session("grid_burst", "P3", path=p, duration=30)
            for _ in range(300):
                s.update(1 / 120, 0, 0)
            s.abandon()
            self.assertEqual(validate_log.validate(p), "incomplete")

    def test_color_pick_decoy_hit_is_a_miss_with_penalty(self):
        s = make_session("color_pick", "P3", seed=9)
        s.update(0.05, 0, 0)
        for _ in range(60):
            s.update(1 / 60, 0, 0)
        decoys = [t for t in s.targets if not t.correct]
        self.assertTrue(decoys)
        from aim_coach.geometry import angles_from_vec
        y, p = angles_from_vec(decoys[0].pos)
        res = s.shoot(y, p)
        self.assertFalse(res["hit"])
        self.assertLess(s.score, 0)

    def test_targets_stay_inside_the_wall(self):
        for did in ("strafe_chase", "dodge_shot", "blink_shot", "smooth_follow", "orbit_follow", "speed_shift_follow"):
            s = make_session(did, "P5", seed=11, duration=10)
            hw, hh = s.hw, s.hh
            for _ in range(1500):
                s.update(1 / 120, 0, 0)
                for tg in s.targets:
                    self.assertLessEqual(abs(tg.x), hw + 1e-6, did)
                    self.assertLessEqual(abs(tg.y), hh + 1e-6, did)

    def test_presets_get_harder(self):
        for did, d in drills.load_all().items():
            p1 = drills.resolve(d, "P1")["targets"][0]["size_m"]
            p5 = drills.resolve(d, "P5")["targets"][0]["size_m"]
            self.assertGreater(p1, p5, did)


class SampleLivenessBoundary(unittest.TestCase):
    def test_samples_never_reference_despawned_targets(self):
        """A timeout can land a float hair after a 10 ms sample tick; the emitted sample must
        respect the despawn time as written (rounded to 0.1 ms), or validate_log rejects the
        file. Sweep seeds on the drill with the tightest lifetimes: validator is the oracle."""
        with tempfile.TemporaryDirectory() as tmp:
            for seed in range(1, 17):
                p = os.path.join(tmp, f"rf{seed}.jsonl")
                s = make_session("reflex_flash", "P3", seed=seed, path=p, duration=12)
                play(s, Bot(0.4, seed=seed * 31), fps=120)
                self.assertEqual(validate_log.validate(p), "complete", seed)


if __name__ == "__main__":
    unittest.main()
