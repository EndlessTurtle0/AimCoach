import json
import os
import tempfile
import unittest
import zipfile

from tests.helpers import make_session
from aim_coach import geometry as g, profile, history, rules, sensitivity, drills
from aim_coach.bot import Bot, play
import validate_log


class Geometry(unittest.TestCase):
    def test_angles_round_trip_and_signs(self):
        for yaw, pitch in ((0, 0), (30, 10), (-45, -20), (170, 5)):
            v = g.dir_from_angles(yaw, pitch)
            y2, p2 = g.angles_from_vec(v)
            self.assertAlmostEqual(y2, yaw, places=6)
            self.assertAlmostEqual(p2, pitch, places=6)
        ye, pe, ang, d = g.error_to_target(0, 0, (1.0, 1.0, 10.0))
        self.assertGreater(ye, 0)   # target to the right -> positive
        self.assertGreater(pe, 0)   # target above -> positive
        self.assertAlmostEqual(d, (1 + 1 + 100) ** 0.5)

    def test_sensitivity_counts_to_degrees(self):
        # 800 DPI at sens 1.0: 360 degrees = 360/0.022 counts = 16363.6 counts = 20.45 in = 51.95 cm
        self.assertAlmostEqual(g.cm_per_360(800, 1.0), 51.95, places=1)
        self.assertAlmostEqual(g.deg_per_count(2.0), 0.044)

    def test_ray_sphere(self):
        self.assertAlmostEqual(g.ray_hits_sphere(0, 0, (0, 0, 10), 0.25), 9.75)
        self.assertIsNone(g.ray_hits_sphere(10, 0, (0, 0, 10), 0.25))
        self.assertIsNone(g.ray_hits_sphere(180, 0, (0, 0, 10), 0.25))  # behind the player


class Profiles(unittest.TestCase):
    def test_create_save_reload_and_no_name_in_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = profile.ProfileStore(os.path.join(tmp, "p.json"))
            self.assertTrue(store.needs_first_run())
            pid = store.create_player("Real Name Here", "intermediate", True)
            again = profile.ProfileStore(os.path.join(tmp, "p.json"))
            self.assertEqual(again.active["display_name"], "Real Name Here")
            self.assertEqual(again.active["level"], "intermediate")
            self.assertTrue(again.active["consent_given"])
            # log produced for this player never contains the name
            p = os.path.join(tmp, "s.jsonl")
            s = make_session("grid_burst", "P2", path=p, duration=5)
            play(s, Bot(0.5))
            self.assertNotIn("Real Name Here", open(p).read())
            self.assertEqual(validate_log.validate(p), "complete")

    def test_export_includes_only_consenting_players(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = profile.ProfileStore(os.path.join(tmp, "p.json"))
            yes = store.create_player("A", "beginner", True)
            no = store.create_player("B", "beginner", False)
            logs = os.path.join(tmp, "logs")
            os.makedirs(logs)
            for pid in (yes, no):
                open(os.path.join(logs, f"session_{pid[:8]}_20260101_000000_abcd1234.jsonl"), "w").write("{}\n")
            out, n = profile.export_logs(store, os.path.join(tmp, "out"), logs)
            self.assertEqual(n, 1)
            names = zipfile.ZipFile(out).namelist()
            self.assertEqual(len(names), 1)
            self.assertIn(yes[:8], names[0])


class HistoryRulesSensitivity(unittest.TestCase):
    def _make_logs(self, tmp, skill, drill_ids, preset="P3", n=1):
        for did in drill_ids:
            for k in range(n):
                p = os.path.join(tmp, f"{did}_{k}.jsonl")
                s = make_session(did, preset, seed=k + 1, path=p, duration=20)
                play(s, Bot(skill, seed=k))

    def test_history_reads_footer_and_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._make_logs(tmp, 0.6, ["grid_burst"])
            p = os.path.join(tmp, "inc.jsonl")
            s = make_session("grid_burst", "P3", path=p, duration=20)
            for _ in range(200):
                s.update(1 / 120, 0, 0)
            s.abandon()
            self.assertEqual(len(history.list_sessions(logs_dir=tmp)), 1)
            self.assertEqual(len(history.list_sessions(logs_dir=tmp, complete_only=False)), 2)

    def test_better_player_gets_higher_rating_and_tier_order(self):
        with tempfile.TemporaryDirectory() as lo_dir, tempfile.TemporaryDirectory() as hi_dir:
            ids = ["grid_burst", "reflex_flash", "smooth_follow", "strafe_chase"]
            self._make_logs(lo_dir, 0.15, ids)
            self._make_logs(hi_dir, 0.95, ids)
            lo = rules.skill_ratings(history.list_sessions(logs_dir=lo_dir))
            hi = rules.skill_ratings(history.list_sessions(logs_dir=hi_dir))
            self.assertEqual(set(lo), {"accuracy", "reaction", "tracking", "strafing"})
            for k in lo:
                self.assertLess(lo[k], hi[k], k)
            self.assertEqual(rules.tier_from_rating(rules.overall(lo)), "beginner")
            self.assertEqual(rules.tier_from_rating(rules.overall(hi)), "experienced")

    def test_recommend_preset_steps_and_clamps(self):
        good = {"accuracy": 0.97, "kills_per_second": 2.0}
        bad = {"accuracy": 0.2, "kills_per_second": 0.2}
        self.assertEqual(rules.recommend_preset("accuracy", good, "P3"), "P4")
        self.assertEqual(rules.recommend_preset("accuracy", bad, "P3"), "P2")
        self.assertEqual(rules.recommend_preset("accuracy", good, "P5"), "P5")
        self.assertEqual(rules.recommend_preset("accuracy", bad, "P1"), "P1")

    def test_overshoot_analysis_and_suggestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._make_logs(tmp, 0.5, ["reflex_flash", "wide_flick"], n=2)
            files = [os.path.join(tmp, f) for f in os.listdir(tmp)]
            rate, n = sensitivity.analyze_overshoot(files)
            self.assertIsNotNone(rate)
            self.assertGreater(n, 10)
        out = sensitivity.suggest(800, 1.0, 0.6, 50)
        self.assertLess(out["suggestion"]["sensitivity"], 1.0)
        out = sensitivity.suggest(800, 1.0, 0.05, 50)
        self.assertGreater(out["suggestion"]["sensitivity"], 1.0)
        out = sensitivity.suggest(800, 1.0, None, 0)
        self.assertIsNone(out["suggestion"])
        self.assertTrue(any("starting point" in n or "Play more" in n for n in out["notes"]))


class ValidatorCatchesProblems(unittest.TestCase):
    def _good(self, tmp):
        p = os.path.join(tmp, "g.jsonl")
        s = make_session("grid_burst", "P3", path=p, duration=5)
        play(s, Bot(0.6))
        return p

    def _bad(self, tmp, mutate):
        p = self._good(tmp)
        lines = [json.loads(x) for x in open(p)]
        lines = mutate(lines)
        q = os.path.join(tmp, "b.jsonl")
        open(q, "w").write("".join(json.dumps(x) + "\n" for x in lines))
        with self.assertRaises(validate_log.Invalid):
            validate_log.validate(q)

    def test_rejects_name_field(self):
        def m(ls):
            ls[1]["display_name"] = "Someone"
            return ls
        with tempfile.TemporaryDirectory() as tmp:
            self._bad(tmp, m)

    def test_rejects_wrong_footer_count(self):
        def m(ls):
            ls[-1]["shots"] += 1
            return ls
        with tempfile.TemporaryDirectory() as tmp:
            self._bad(tmp, m)

    def test_rejects_time_going_backwards(self):
        def m(ls):
            ls[5]["t"] = 99999.0
            return ls
        with tempfile.TemporaryDirectory() as tmp:
            self._bad(tmp, m)

    def test_rejects_bad_sample_spacing(self):
        def m(ls):
            idx = [i for i, x in enumerate(ls) if x["type"] == "aim_sample"]
            del ls[idx[10]]
            return ls
        with tempfile.TemporaryDirectory() as tmp:
            self._bad(tmp, m)

    def test_rejects_resume_without_pause(self):
        def m(ls):
            ls.insert(3, {"type": "session_resumed", "t": ls[2]["t"], "wall_delta_ms": 5})
            return ls
        with tempfile.TemporaryDirectory() as tmp:
            self._bad(tmp, m)


if __name__ == "__main__":
    unittest.main()
