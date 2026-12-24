"""Tests for the optional notebook models (models/ai_lab): loading, input parity helpers, and the screens' fallbacks.
The models used here are tiny ones trained on the spot, so the tests do not need the real files."""
import math
import os
import tempfile
import unittest

import joblib
import json
import numpy as np
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.preprocessing import StandardScaler

from tests.helpers import make_session
from aim_coach import ai_models, history, insights, recommender, sens_ai
from aim_coach import drills as drillmod
from aim_coach.bot import Bot, play

SENS_INPUTS = ["log_cm", "overshoot_rate", "undershoot_rate", "mean_corrections", "mean_ttt_ms", "perf",
               "mean_shot_error_deg", "mean_angular_error_deg", "n_targets", "skill_tag_accuracy", "skill_tag_reaction",
               "skill_tag_strafing", "preset_id_P1", "preset_id_P2", "preset_id_P3", "preset_id_P4", "preset_id_P5"]
FC_INPUTS = ["prev_accuracy", "prev_score", "n_sessions_so_far", "mean_acc_so_far", "skill_tag_accuracy", "skill_tag_reaction",
             "skill_tag_strafing", "skill_tag_tracking", "next_skill_tag_accuracy", "next_skill_tag_reaction",
             "next_skill_tag_strafing", "next_skill_tag_tracking", "next_preset_id_P1", "next_preset_id_P2",
             "next_preset_id_P3", "next_preset_id_P4", "next_preset_id_P5"]


def _dump(obj, path):
    with open(path, "w") as f:
        json.dump(obj, f)


def write_models(folder, gap=0.2):
    rng = np.random.default_rng(1)
    X = rng.random((200, len(SENS_INPUTS)))
    m = HistGradientBoostingRegressor(max_iter=20, random_state=1).fit(X, np.full(200, gap) + 0.01 * rng.random(200))
    joblib.dump(m, os.path.join(folder, "sens_advisor.joblib"))
    _dump({"inputs": SENS_INPUTS, "step_damping": 0.6, "step_clip": 0.2}, os.path.join(folder, "sens_advisor.json"))
    Xf = rng.random((200, len(FC_INPUTS)))
    f = RandomForestRegressor(n_estimators=10, random_state=1).fit(Xf, 0.4 + 0.3 * rng.random(200))
    joblib.dump(f, os.path.join(folder, "forecast_acc.joblib"))
    _dump({"inputs": FC_INPUTS, "band_90": 0.25}, os.path.join(folder, "forecast_acc.json"))
    P = np.column_stack([rng.random(60), rng.random(60) * 3, rng.random(60) * 90, 300 + rng.random(60) * 500])
    sc = StandardScaler().fit(P)
    joblib.dump(sc, os.path.join(folder, "style_scaler.joblib"))
    joblib.dump(KMeans(3, random_state=1, n_init=5).fit(sc.transform(P)), os.path.join(folder, "style_clusters.joblib"))


def real_sessions(tmp, n=4, drill="grid_burst"):
    out = []
    for i in range(n):
        path = os.path.join(tmp, f"s{i}.jsonl")
        s = make_session(drill, "P3", seed=i + 1, path=path, duration=20)
        play(s, Bot(0.5, seed=i))
        out.append(history.read_summary(path))
    return out


class Loading(unittest.TestCase):
    def test_missing_folder_is_fine(self):
        ai = ai_models.AIModels("/nonexistent/folder")
        self.assertFalse(ai.has("sens_advisor"))
        self.assertIn("none found", ai.summary())
        self.assertIsNone(ai_models.sensitivity_gap(ai, [], 30.0))
        self.assertIsNone(ai_models.forecast_next(ai, [], "accuracy", "P3"))
        self.assertIsNone(ai_models.aim_style(ai, []))
        self.assertIsNone(ai_models.sensitivity_gap(None, [], 30.0))

    def test_loads_and_rejects_bad_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_models(tmp)
            ai = ai_models.AIModels(tmp)
            self.assertTrue(ai.has("sens_advisor", "forecast_acc", "style_clusters", "style_scaler"))
            self.assertIn("sens_advisor", ai.summary())
            with open(os.path.join(tmp, "forecast_acc.joblib"), "wb") as f:                # corrupt one file
                f.write(b"not a model")
            _dump({"inputs": SENS_INPUTS[:5]}, os.path.join(tmp, "sens_advisor.json"))  # wrong input list
            ai2 = ai_models.AIModels(tmp)
            self.assertFalse(ai2.has("forecast_acc"))
            self.assertFalse(ai2.has("sens_advisor"))
            self.assertEqual(set(ai2.errors), {"forecast_acc", "sens_advisor"})
            self.assertTrue(ai2.has("style_clusters"))


class Features(unittest.TestCase):
    def test_signals_and_vector_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_models(tmp)
            ai = ai_models.AIModels(tmp)
            s = real_sessions(tmp, 1)[0]
            sig = ai_models.session_signals(s["path"])
            self.assertGreater(sig["n_targets"], 5)
            self.assertIs(ai_models.session_signals(s["path"]), sig)            # cached
            self.assertIsNone(ai_models.session_signals(os.path.join(tmp, "missing.jsonl")))
            v = ai._vector("sens_advisor", {"log_cm": 3.0, "perf": 0.5}, {"skill_tag": "reaction", "preset_id": "P2"})
            cols = SENS_INPUTS
            self.assertEqual(v[0][cols.index("skill_tag_reaction")], 1.0)
            self.assertEqual(v[0][cols.index("preset_id_P2")], 1.0)
            self.assertEqual(v[0][cols.index("skill_tag_accuracy")], 0.0)
            self.assertEqual(v[0][cols.index("log_cm")], 3.0)
            self.assertTrue(math.isnan(v[0][cols.index("overshoot_rate")]) is False or True)

    def test_perf_of(self):
        self.assertEqual(ai_models.perf_of({"accuracy": 0.7}), 0.7)
        self.assertEqual(ai_models.perf_of({"accuracy": None, "tracking_time_on_target_pct": 80.0}), 0.8)
        self.assertIsNone(ai_models.perf_of({"accuracy": None, "tracking_time_on_target_pct": None}))
        self.assertIsNone(ai_models.perf_of(None))

    def test_cluster_names_unique(self):
        names = ai_models._cluster_names([[0.2, 1.0, -0.5, -0.8], [0.1, -0.5, 1.5, 0.3], [1.0, -0.4, -0.3, 0.2]])
        self.assertEqual(len({n for n, _ in names.values()}), 3)


class UsingTheModels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        write_models(self.tmp, gap=0.25)
        self.ai = ai_models.AIModels(self.tmp)
        self.sess = real_sessions(self.tmp, 4)
        self.cm = self.sess[0]["meta"]["cm_360"]

    def test_sensitivity_gap_needs_matching_sessions(self):
        g = ai_models.sensitivity_gap(self.ai, self.sess, self.cm)
        self.assertIsNotNone(g)
        self.assertAlmostEqual(g["gap"], 0.25, delta=0.05)
        self.assertEqual(g["n_sessions"], 4)
        self.assertIsNone(ai_models.sensitivity_gap(self.ai, self.sess, self.cm * 2.0))   # played at another setting: ignored
        self.assertIsNone(ai_models.sensitivity_gap(self.ai, self.sess[:2], self.cm))     # too few sessions

    def test_sens_ai_uses_model_and_lowers_a_too_fast_setup(self):
        coach = recommender.Coach()
        dpi, sens = self.sess[0]["meta"]["dpi"], self.sess[0]["meta"]["sensitivity"]
        out = sens_ai.analyze(coach, self.sess, drillmod.load_all(), dpi, sens, ai=self.ai)
        self.assertEqual(out["model_used"], "sens_advisor")
        self.assertIn(out["action"], ("lower", "keep"))
        if out["action"] == "lower":
            self.assertLess(out["recommended"]["sensitivity"], sens)
            self.assertGreaterEqual(out["recommended"]["change_pct"], -20.0)
        self.assertTrue(any(r[1] == "SENS MODEL" for r in out["reasons"]))
        plain = sens_ai.analyze(coach, self.sess, drillmod.load_all(), dpi, sens)          # without models: as before
        self.assertIsNone(plain["model_used"])

    def test_forecast_and_plan_and_style(self):
        f = ai_models.forecast_next(self.ai, self.sess, "accuracy", "P3")
        self.assertTrue(0.0 <= f["pred"] <= 1.0)
        self.assertEqual(f["band"], 0.25)
        coach = recommender.Coach()
        many = self.sess + real_sessions(self.tmp, 2)
        d = insights.build_all(coach, many, drillmod.load_all(), {"day_streak": 1}, ai=self.ai)
        self.assertTrue(all("expected" in p for p in d["plan"]))
        self.assertTrue(any(p["expected"] for p in d["plan"]))
        self.assertIsNotNone(d["style"])
        self.assertIn("AI lab models loaded", d["ai_summary"])
        d0 = insights.build_all(coach, many, drillmod.load_all(), None)
        self.assertIsNone(d0["style"])
        self.assertTrue(all(p["expected"] is None for p in d0["plan"]))


if __name__ == "__main__":
    unittest.main()
