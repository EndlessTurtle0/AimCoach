"""Tests for Phase 2 feature extraction and dataset building (plan section 6.2)."""
import csv
import importlib.util
import json
import os
import sys
import tempfile
import unittest

from aim_coach.bot import Bot, play
from aim_coach.features import COLUMNS, extract_features
from tests.helpers import make_session

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(TOOLS, f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_hand_log(path, header_meta, events, footer):
    """A minimal but well-formed log with hand-picked numbers."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "session_meta", "t": 0.0, **header_meta}) + "\n")
        for ev in events:
            f.write(json.dumps(ev) + "\n")
        if footer is not None:
            f.write(json.dumps({"type": "session_end", **footer}) + "\n")


def base_meta(drill_id="wide_flick", skill_tag="reaction", level="experienced", maneuver="static"):
    return {
        "log_version": "1.1.0", "player_id": "aaaaaaaa-1111", "session_id": "bbbbbbbb-2222",
        "date_utc": "2026-12-05T10:00:00Z", "self_reported_level": level,
        "dpi": 800, "sensitivity": 1.0, "fov_h": 103, "edpi": 800, "cm_360": 51.9,
        "drill_id": drill_id, "skill_tag": skill_tag, "preset_id": "P3", "weapon_id": "hitscan",
        "drill_definition": {"targets": [{"maneuver": {"type": maneuver}}]}, "app_version": "0.1.0",
    }


FOOTER = {"shots": 2, "hits": 1, "misses": 1, "kills": 1, "timeouts": 1, "accuracy": 0.5,
          "score": 105.0, "kills_per_second": 0.2, "mean_reaction_ms": 500.0,
          "duration_s": 5.0, "wall_duration_s": 5.2, "pause_total_s": 0.2}


class TestExtractFeatures(unittest.TestCase):
    def test_hand_log_exact_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            write_hand_log(path, base_meta(), [
                # t1: spawn 100, seen far (err 5, yaw +6), then on target (err 1, yaw -1) -> overshoot flip
                {"type": "target_spawn", "t": 100, "target_id": 1, "x": 2, "y": 1, "z": 10,
                 "size_m": 0.5, "speed_mps": 0.0, "lifetime_s": 0, "maneuver": "static"},
                {"type": "aim_sample", "t": 150, "yaw_deg": 0, "pitch_deg": 0, "target_id": 1,
                 "yaw_err_deg": 6, "pitch_err_deg": 0, "angular_error_deg": 5.0, "distance_m": 10},
                {"type": "aim_sample", "t": 250, "yaw_deg": 0, "pitch_deg": 0, "target_id": 1,
                 "yaw_err_deg": -1, "pitch_err_deg": 0, "angular_error_deg": 1.0, "distance_m": 10},
                # t2: spawn 200, reached at 350 (err 1.5 <= 2.0), then times out
                {"type": "target_spawn", "t": 200, "target_id": 2, "x": -2, "y": 0, "z": 10,
                 "size_m": 0.5, "speed_mps": 0.0, "lifetime_s": 1, "maneuver": "static"},
                {"type": "aim_sample", "t": 350, "yaw_deg": 0, "pitch_deg": 0, "target_id": 2,
                 "yaw_err_deg": 1.5, "pitch_err_deg": 0, "angular_error_deg": 1.5, "distance_m": 10},
                {"type": "shot", "t": 600, "hit": True, "target_id": 1, "angular_error_deg": 0.8,
                 "yaw_err_deg": 0, "pitch_err_deg": 0, "distance_m": 10, "score_delta": 100},
                {"type": "target_despawn", "t": 600, "target_id": 1, "reason": "killed", "reaction_ms": 500},
                {"type": "target_despawn", "t": 800, "target_id": 2, "reason": "timeout"},
            ], FOOTER)
            row = extract_features(path)
        self.assertEqual(row["label"], "experienced")
        self.assertEqual(row["n_targets"], 2)
        self.assertAlmostEqual(row["time_to_target_ms"], 150.0, places=1)  # both reached 150 ms after spawn
        self.assertAlmostEqual(row["reach_rate"], 1.0)
        self.assertAlmostEqual(row["target_kill_rate"], 0.5)              # 1 killed of 2
        self.assertAlmostEqual(row["overshoot_rate"], 1.0)                # t1 crossed and came back
        self.assertEqual(row["n_overshoot_targets"], 1)
        self.assertIsNone(row["err_speed_corr"])                          # every speed is 0
        self.assertEqual(row["accuracy"], 0.5)                            # footer pass-through
        self.assertEqual(row["mean_reaction_ms"], 500.0)

    def test_overshoot_skipped_for_moving_drills(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            write_hand_log(path, base_meta(drill_id="strafe_chase", skill_tag="strafing",
                                           maneuver="strafe"), [
                {"type": "target_spawn", "t": 0, "target_id": 1, "x": 2, "y": 0, "z": 10,
                 "size_m": 0.5, "speed_mps": 3.0, "lifetime_s": 0, "maneuver": "strafe"},
                {"type": "aim_sample", "t": 100, "yaw_deg": 0, "pitch_deg": 0, "target_id": 1,
                 "yaw_err_deg": 5, "pitch_err_deg": 0, "angular_error_deg": 5.0, "distance_m": 10},
                {"type": "aim_sample", "t": 200, "yaw_deg": 0, "pitch_deg": 0, "target_id": 1,
                 "yaw_err_deg": -5, "pitch_err_deg": 0, "angular_error_deg": 5.0, "distance_m": 10},
                {"type": "target_despawn", "t": 300, "target_id": 1, "reason": "timeout"},
            ], FOOTER)
            row = extract_features(path)
        self.assertIsNone(row["overshoot_rate"])  # strafing targets: crossing is chasing, not overshoot
        self.assertEqual(row["n_overshoot_targets"], 0)
        self.assertAlmostEqual(row["mean_target_speed_mps"], 3.0)  # speed context survives per session

    def test_speed_error_correlation(self):
        # errors grow linearly with speed -> correlation +1 over 6 targets
        events, footer = [], dict(FOOTER)
        for i in range(6):
            tid, spd = i + 1, 2.0 + i  # speeds 2..7, zero variance would give None
            events.append({"type": "target_spawn", "t": 100 * i, "target_id": tid, "x": 0, "y": 0, "z": 10,
                           "size_m": 0.5, "speed_mps": spd, "lifetime_s": 0, "maneuver": "strafe"})
            events.append({"type": "shot", "t": 100 * i + 50, "hit": True, "target_id": tid,
                           "angular_error_deg": 0.1 * spd, "score_delta": 100})
            events.append({"type": "target_despawn", "t": 100 * i + 50, "target_id": tid,
                           "reason": "killed", "reaction_ms": 50})
        footer.update({"shots": 6, "hits": 6, "misses": 0, "kills": 6, "timeouts": 0, "accuracy": 1.0})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            write_hand_log(path, base_meta(drill_id="strafe_chase", skill_tag="strafing",
                                           maneuver="strafe"), events, footer)
            row = extract_features(path)
        self.assertAlmostEqual(row["err_speed_corr"], 1.0, places=3)
        self.assertEqual(row["n_speed_targets"], 6)

    def test_speed_correlation_needs_enough_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            write_hand_log(path, base_meta(drill_id="strafe_chase", skill_tag="strafing",
                                           maneuver="strafe"), [
                {"type": "target_spawn", "t": 0, "target_id": 1, "x": 0, "y": 0, "z": 10,
                 "size_m": 0.5, "speed_mps": 2.0, "lifetime_s": 0, "maneuver": "strafe"},
                {"type": "target_spawn", "t": 100, "target_id": 2, "x": 2, "y": 0, "z": 10,
                 "size_m": 0.5, "speed_mps": 5.0, "lifetime_s": 0, "maneuver": "strafe"},
                {"type": "shot", "t": 150, "hit": True, "target_id": 1, "angular_error_deg": 0.2,
                 "score_delta": 100},
                {"type": "target_despawn", "t": 150, "target_id": 1, "reason": "killed", "reaction_ms": 150},
                {"type": "shot", "t": 250, "hit": True, "target_id": 2, "angular_error_deg": 0.5,
                 "score_delta": 100},
                {"type": "target_despawn", "t": 250, "target_id": 2, "reason": "killed", "reaction_ms": 150},
            ], FOOTER)
            row = extract_features(path)
        self.assertIsNone(row["err_speed_corr"])  # 2 points < MIN_SPEED_POINTS
        self.assertEqual(row["n_speed_targets"], 2)

    def test_incomplete_log_gives_empty_footer_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            write_hand_log(path, base_meta(), [
                {"type": "target_spawn", "t": 0, "target_id": 1, "x": 0, "y": 0, "z": 10,
                 "size_m": 0.5, "speed_mps": 0.0, "lifetime_s": 0, "maneuver": "static"},
            ], None)  # no session_end: crashed or abandoned
            row = extract_features(path)
        self.assertIsNone(row["accuracy"])
        self.assertIsNone(row["mean_reaction_ms"])
        self.assertEqual(row["n_targets"], 1)
        self.assertIsNone(row["time_to_target_ms"])  # never reached within ON_TARGET_DEG


class TestBuildDataset(unittest.TestCase):
    def test_end_to_end(self):
        bd = load_tool("build_dataset")
        with tempfile.TemporaryDirectory() as tmp:
            logs = os.path.join(tmp, "logs")
            os.makedirs(logs)
            # player A: two sessions in date order; player B: one; plus one abandoned log.
            # helpers fix one player_id for every log, so the test rewrites it to make two players.
            for pid, dates in (("aaaaaaaa-aaaa", ["2026-12-01T10:00:00Z", "2026-12-02T10:00:00Z"]),
                               ("bbbbbbbb-bbbb", ["2026-12-01T11:00:00Z"])):
                for k, date in enumerate(dates):
                    path = os.path.join(logs, f"session_{pid[:8]}_2026010{k+1}_000000_{pid[:8]}.jsonl")
                    play(make_session("grid_burst", path=path, duration=2), Bot(0.7, seed=3), fps=120)
                    self._rewrite_meta(path, date, pid)
            abandoned = os.path.join(logs, "session_cccccccc_20260103_000000_cccccccc.jsonl")
            make_session("grid_burst", path=abandoned, duration=2).abandon()

            out = os.path.join(tmp, "out")
            old = sys.argv
            sys.argv = ["build_dataset.py", logs, "--out", out, "--validate"]
            try:
                bd.main()
            finally:
                sys.argv = old

            with open(os.path.join(out, "sessions.csv"), encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
                f.seek(0)
                header = next(csv.reader(f))
            self.assertEqual(header, COLUMNS)
            self.assertEqual(len(rows), 3)  # abandoned log has no footer -> skipped
            a = sorted((r for r in rows if r["player_id"].startswith("aaaaaaaa")),
                       key=lambda r: int(r["session_index"]))
            self.assertEqual([r["session_index"] for r in a], ["0", "1"])
            self.assertTrue(all(r["label"] == "beginner" for r in rows))
            self.assertTrue(all(float(r["accuracy"]) > 0 for r in rows))

    def _rewrite_meta(self, path, date, pid):
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        meta = json.loads(lines[0])
        meta["date_utc"] = date
        meta["player_id"] = pid
        lines[0] = json.dumps(meta) + "\n"
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(lines)


if __name__ == "__main__":
    unittest.main()
