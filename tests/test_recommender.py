"""Tests for the Phase 2 runtime coach (aim_coach/recommender.py)."""
import os
import tempfile
import types
import unittest

from tests.helpers import make_session
from aim_coach import drills as drillmod
from aim_coach.bot import Bot, play
from aim_coach import recommender


def hist_sessions(drill_id, preset, skill, footer, n=1, player="p1"):
    """History-format dicts the way history.list_sessions returns them."""
    return [{"meta": {"skill_tag": skill, "drill_id": drill_id, "preset_id": preset,
                      "player_id": player},
             "footer": dict(footer), "path": f"nonexistent_{drill_id}_{i}.jsonl"}
            for i in range(n)]


def footer(acc, kps, rt=None, tot=None):
    f = {"accuracy": acc, "kills_per_second": kps, "shots": 100, "kills": 30,
         "misses": 70, "timeouts": 0, "best_streak": 5, "score": 3000.0,
         "mean_reaction_ms": rt, "tracking_time_on_target_pct": tot}
    return f


class RulesFallback(unittest.TestCase):
    def test_missing_models_means_rules_mode(self):
        with tempfile.TemporaryDirectory() as d:
            c = recommender.Coach(models_dir=d)
            self.assertEqual(c.mode, "rules")
            self.assertIsNone(c.tier_model)

    def test_weakest_family_gets_recommended(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())  # empty dir -> rules mode
        sess = (hist_sessions("grid_burst", "P3", "accuracy", footer(0.9, 1.4))
                + hist_sessions("reflex_flash", "P3", "reaction", footer(0.95, 1.4, rt=300))
                + hist_sessions("smooth_follow", "P3", "tracking", footer(0, 0, tot=95.0))
                + hist_sessions("strafe_chase", "P3", "strafing", footer(0.3, 0.4)))
        did, preset, why = c.recommend_drill(sess, drillmod.load_all())
        strafing = {d for d, dd in drillmod.load_all().items() if dd["skill_tag"] == "strafing"}
        self.assertIn(did, strafing)
        self.assertIn("strafing", why)
        self.assertTrue(preset.startswith("P"))

    def test_untried_family_wins(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        sess = hist_sessions("grid_burst", "P3", "accuracy", footer(0.2, 0.2))
        did, _, why = c.recommend_drill(sess, drillmod.load_all())
        self.assertNotEqual(did, "grid_burst")
        self.assertIn("not tried", why)

    def test_no_sessions_warms_up(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        did, preset, _ = c.recommend_drill([], drillmod.load_all())
        self.assertEqual((did, preset), ("grid_burst", "P2"))


class PresetLadder(unittest.TestCase):
    def test_comfortable_steps_up(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        sess = hist_sessions("grid_burst", "P3", "accuracy", footer(0.95, 1.5))
        preset, why = c.preset_for(sess, drillmod.load_all(), "grid_burst")
        self.assertEqual(preset, "P4")
        self.assertIn("harder", why)

    def test_struggling_steps_down(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        sess = hist_sessions("grid_burst", "P3", "accuracy", footer(0.10, 0.2))
        preset, why = c.preset_for(sess, drillmod.load_all(), "grid_burst")
        self.assertEqual(preset, "P2")
        self.assertIn("easier", why)

    def test_mid_stays(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        sess = hist_sessions("grid_burst", "P3", "accuracy", footer(0.62, 0.9))
        preset, _ = c.preset_for(sess, drillmod.load_all(), "grid_burst")
        self.assertEqual(preset, "P3")

    def test_ladder_clamps_at_bottom(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        sess = hist_sessions("grid_burst", "P1", "accuracy", footer(0.10, 0.2))
        preset, _ = c.preset_for(sess, drillmod.load_all(), "grid_burst")
        self.assertEqual(preset, "P1")


class ModelMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Train a tiny forest on synthetic rows so mode=='model' end to end."""
        import json

        import joblib
        import numpy as np
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import Pipeline

        from aim_coach.modelio import FEATURES, NUMERIC, TIERS, vectorize

        rng = np.random.default_rng(0)
        rows, y = [], []
        for i in range(120):
            tier = TIERS[i % 3]
            acc = {"beginner": 0.35, "intermediate": 0.75, "experienced": 0.98}[tier]
            r = {k: np.nan for k in NUMERIC}
            r.update({"accuracy": acc + rng.normal(0, 0.02), "skill_tag": "accuracy"})
            rows.append(r)
            y.append(tier)
        pipe = Pipeline([("imp", SimpleImputer(strategy="median")),
                         ("rf", RandomForestClassifier(n_estimators=40, random_state=0))])
        pipe.fit(vectorize(rows), y)
        cls.tmp = tempfile.TemporaryDirectory()
        joblib.dump(pipe, os.path.join(cls.tmp.name, "tier_rf.joblib"))
        with open(os.path.join(cls.tmp.name, "meta.json"), "w", encoding="utf-8") as f:
            json.dump({"features": FEATURES, "tiers": TIERS,
                       "eval": {"tier_player_acc": 1.0}}, f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_loads_model_and_meta_gates_format(self):
        c = recommender.Coach(models_dir=self.tmp.name)
        self.assertEqual(c.mode, "model")
        self.assertEqual(c.features[0], "dpi")

    def test_stale_feature_format_falls_back_to_rules(self):
        import json

        import joblib
        with open(os.path.join(self.tmp.name, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        p = os.path.join(self.tmp.name, "meta.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump({**meta, "features": ["old", "format"]}, f)
        try:
            c = recommender.Coach(models_dir=self.tmp.name)
            self.assertEqual(c.mode, "rules")
        finally:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(meta, f)

    def test_feedback_after_uses_model_tier(self):
        c = recommender.Coach(models_dir=self.tmp.name)
        with tempfile.TemporaryDirectory() as d:
            s = make_session("grid_burst", preset="P2", seed=3, path=os.path.join(d, "g.jsonl"))
            play(s, Bot(0.95, seed=3))
            meta = {"skill_tag": "accuracy", "preset_id": "P2", "drill_id": "grid_burst", "player_id": "x"}
            fb = c.feedback_after(s.log.path, meta, s.result)
        self.assertEqual(fb["tier_source"], "model")
        self.assertIn(fb["tier"], recommender.TIER_RANK)
        self.assertIn(fb["step"], ("P1", "P2", "P3", "P4", "P5"))
        # a 0.95-skill bot on P2 must not step DOWN
        self.assertGreaterEqual(fb["step"], "P2")


class LiveHint(unittest.TestCase):
    def setUp(self):
        self.c = recommender.Coach(models_dir=tempfile.mkdtemp())

    def test_shooting_drill_many_misses(self):
        s = types.SimpleNamespace(phase="running", can_shoot=True, shots=20, accuracy=0.15,
                                  kills=2, timeouts=0)
        self.assertIn("misses", self.c.live_hint(s))

    def test_shooting_drill_too_easy(self):
        s = types.SimpleNamespace(phase="running", can_shoot=True, shots=25, accuracy=0.95,
                                  kills=18, timeouts=0)
        self.assertIn("harder", self.c.live_hint(s))

    def test_tracking_drill_loses_target(self):
        s = types.SimpleNamespace(phase="running", can_shoot=False, track_alive_s=10.0,
                                  track_on_s=2.0, shots=0, kills=0, timeouts=0, accuracy=None)
        self.assertIn("losing", self.c.live_hint(s))

    def test_healthy_session_gives_no_hint(self):
        s = types.SimpleNamespace(phase="running", can_shoot=True, shots=25, accuracy=0.7,
                                  kills=12, timeouts=0)
        self.assertIsNone(self.c.live_hint(s))

    def test_no_session(self):
        self.assertIsNone(self.c.live_hint(None))


class SensitivityAdvice(unittest.TestCase):
    def test_equivalents_match_edpi_math(self):
        c = recommender.Coach(models_dir=tempfile.mkdtemp())
        with tempfile.TemporaryDirectory() as d:
            for i, seed in enumerate((11, 12)):
                s = make_session("grid_burst", preset="P3", seed=seed,
                                 path=os.path.join(d, f"g{i}.jsonl"))
                play(s, Bot(0.15, seed=seed))  # a weak bot overshoots a lot
            out = c.sensitivity_advice([os.path.join(d, "g0.jsonl"), os.path.join(d, "g1.jsonl")],
                                       800, 1.0)
        self.assertIn("equivalents", out)
        if out.get("suggestion"):
            edpi = out["suggestion"]["edpi"]
            for dpi, sv in out["equivalents"].items():
                self.assertAlmostEqual(edpi / dpi, sv, places=1)


if __name__ == "__main__":
    unittest.main()
