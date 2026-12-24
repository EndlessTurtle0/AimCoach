"""Tests for the insights, live AI, crosshair code and report modules (no window needed)."""
import os
import tempfile
import unittest

from tests.helpers import make_session
from aim_coach import crosshair_code, history, insights, live_ai, recommender, report, rules
from aim_coach import drills as drillmod
from aim_coach.bot import Bot, play


def fake_session(i, skill="accuracy", drill="grid_burst", preset="P3", acc=0.7, kps=2.0, score=3000.0, date=None, path="x"):
    return {"meta": {"skill_tag": skill, "drill_id": drill, "preset_id": preset, "player_id": "p",
                     "date_utc": date or f"2026-12-{1 + i % 28:02d}T10:00:00Z"},
            "footer": {"accuracy": acc, "kills_per_second": kps, "shots": 60, "kills": 40, "misses": 20,
                       "best_streak": 12, "score": score, "mean_reaction_ms": 600.0, "duration_s": 60.0,
                       "tracking_time_on_target_pct": None},
            "path": path}


class CrosshairCode(unittest.TestCase):
    def test_roundtrip_presets(self):
        for name, ch in crosshair_code.PRESETS.items():
            self.assertEqual(crosshair_code.decode(crosshair_code.encode(ch)), ch, name)

    def test_rejects_bad_and_clamps(self):
        for bad in ("", "hello", "AC1|x|cyan|1|1|1|1", "AC1|dot|pink|1|1|1|1", "AC1|dot|red|a|1|1|1", "AC1|dot|red|1|1|1"):
            self.assertIsNone(crosshair_code.decode(bad), bad)
        ch = crosshair_code.decode("AC1|default|cyan|999|-5|99|7")
        self.assertEqual((ch["length"], ch["gap"], ch["thickness"], ch["opacity"]), (40, 0, 8, 1.0))


class Forecast(unittest.TestCase):
    def test_needs_five_sessions(self):
        self.assertIsNone(insights.progress_forecast([fake_session(i) for i in range(4)]))

    def test_rising_series_projects_higher(self):
        sess = [fake_session(i, acc=0.45 + 0.02 * i, kps=1.5 + 0.1 * i) for i in range(12)]
        fc = insights.progress_forecast(sess)
        self.assertGreater(fc["slope"], 0)
        self.assertGreater(fc["projected"], fc["now"] - 1)
        self.assertLessEqual(fc["low"], fc["projected"])
        self.assertGreaterEqual(fc["high"], fc["projected"])
        self.assertTrue(0 <= fc["low"] and fc["high"] <= 100)

    def test_plateau_states(self):
        flat = [fake_session(i, acc=0.6, kps=2.0) for i in range(8)]
        self.assertEqual(insights.plateau(flat)["state"], "plateau")
        up = [fake_session(i, acc=0.40 + 0.05 * i, kps=1.0 + 0.2 * i) for i in range(8)]
        self.assertEqual(insights.plateau(up)["state"], "rising")
        down = [fake_session(i, acc=0.9 - 0.06 * i, kps=3.0 - 0.25 * i) for i in range(8)]
        self.assertEqual(insights.plateau(down)["state"], "declining")
        self.assertEqual(insights.plateau(flat[:3])["state"], "unknown")


class BadgesAndPlan(unittest.TestCase):
    def test_badges_unlock_from_history(self):
        none = insights.achievements([], {})
        self.assertFalse(any(b["unlocked"] for b in none))
        sess = [fake_session(i, skill=s) for i, s in enumerate(["accuracy", "reaction", "tracking", "strafing"] * 3)]
        got = {b["id"]: b["unlocked"] for b in insights.achievements(sess, {"day_streak": 3})}
        self.assertTrue(got["first"] and got["ten"] and got["round"] and got["streak3"])
        self.assertFalse(got["fifty"] or got["streak7"])

    def test_plan_has_distinct_drills_and_valid_presets(self):
        drills = drillmod.load_all()
        coach = recommender.Coach()
        plan = insights.daily_plan(coach, [], drills, {})
        self.assertEqual(len(plan), 3)
        self.assertEqual(len({p["drill_id"] for p in plan}), 3)
        for p in plan:
            self.assertIn(p["preset"], drillmod.PRESETS)
            self.assertIn(p["drill_id"], drills)

    def test_empty_history_is_safe(self):
        coach = recommender.Coach()
        d = insights.build_all(coach, [], drillmod.load_all(), None)
        self.assertEqual(d["n_sessions"], 0)
        self.assertEqual(d["weak"], [])
        self.assertTrue(d["tips"])


class WeakSpotsOnRealLogs(unittest.TestCase):
    def test_logs_are_read_and_findings_are_well_formed(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = []
            for i in range(4):
                path = os.path.join(tmp, f"s{i}.jsonl")
                s = make_session("grid_burst", "P3", seed=i + 1, path=path, duration=20)
                play(s, Bot(0.4, seed=i))
                s.log.close() if hasattr(s.log, "close") else None
                sess.append({"meta": {"skill_tag": "accuracy", "drill_id": "grid_burst", "preset_id": "P3", "player_id": "p",
                                      "date_utc": f"2026-12-0{i + 1}T10:00:00Z"}, "footer": s.result, "path": path})
            shots = insights.read_shots(sess[0]["path"])
            self.assertGreater(len(shots), 10)
            self.assertTrue(all({"t", "hit", "ye", "pe", "dist"} <= set(x) for x in shots))
            for f in insights.weak_spots(sess):
                self.assertTrue({"kind", "title", "detail", "severity"} <= set(f))
                self.assertTrue(0.0 <= f["severity"] <= 1.0)
            self.assertEqual(insights.read_shots(os.path.join(tmp, "missing.jsonl")), [])


class LiveAI(unittest.TestCase):
    def run_live(self, drill, ghost=None, skill=0.6, dur=30):
        s = make_session(drill, "P3", seed=3, duration=dur)
        ai = live_ai.LiveAI(s, ghost=ghost)
        bot = Bot(skill, seed=2)
        orig = s.shoot

        def shoot(y, p):
            info = orig(y, p)
            ai.on_shot(info)
            return info
        s.shoot = shoot
        dt = 1 / 120
        while s.phase != "finished":
            y, p = bot.step(s, dt) if s.phase == "running" else (bot.yaw, bot.pitch)
            s.update(dt, y, p)
            ai.update(dt, y, p)
        return s, ai

    def test_metrics_in_range(self):
        s, ai = self.run_live("grid_burst")
        self.assertGreaterEqual(len(ai.timeline), 25)
        m = ai.m
        self.assertTrue(0 <= m["focus"] <= 100)
        self.assertTrue(0 <= m["acc"] <= 1)
        self.assertTrue(0 <= m["rhythm"] <= 1)
        self.assertIsNotNone(m["proj"])
        self.assertTrue(all(x["t"] <= s.duration_ms + 1100 for x in ai.timeline))

    def test_ghost_gives_pace_and_helpers(self):
        curve = live_ai.ghost_curve([{"t": 1000.0 * i, "score": 100.0 * i} for i in range(31)])
        self.assertAlmostEqual(live_ai.ghost_at(curve, 5500.0), 550.0, places=3)
        self.assertEqual(live_ai.ghost_at(curve, 99999.0), 3000.0)
        self.assertIsNone(live_ai.ghost_at([], 10.0))
        s, ai = self.run_live("grid_burst", ghost=curve)
        self.assertIsNotNone(ai.m["pace"])

    def test_tracking_drill_has_no_shot_metrics(self):
        s, ai = self.run_live("smooth_follow")
        self.assertIsNotNone(ai.m["acc"])
        self.assertIsNone(ai.m["compass"])

    def test_tilt_alert_after_fast_misses(self):
        s = make_session("grid_burst", "P3", seed=1, duration=20)
        s.update(0.0, 0.0, 0.0)
        s.update(5.0, 0.0, 0.0)
        ai = live_ai.LiveAI(s)
        for i in range(3):
            s.t += 400.0
            ai.on_shot({"hit": False, "streak": 0, "yaw_err": 1.0, "pitch_err": 0.0})
        ai._refresh(s.t)
        self.assertEqual(ai.m["alert_kind"], "warn")
        self.assertTrue(any(e["kind"] == "tilt" for e in ai.events))


class Report(unittest.TestCase):
    def test_report_is_written_and_escapes_names(self):
        sess = [fake_session(i, acc=0.5 + 0.02 * i) for i in range(8)]
        coach = recommender.Coach()
        data = insights.build_all(coach, sess, drillmod.load_all(), {"day_streak": 1})
        html = report.build_html({"display_name": "<b>X</b>"}, sess, data, drillmod.load_all(), {})
        self.assertIn("&lt;b&gt;X&lt;/b&gt;", html)
        self.assertNotIn("<b>X</b>", html)
        self.assertIn("<svg", html)


if __name__ == "__main__":
    unittest.main()
