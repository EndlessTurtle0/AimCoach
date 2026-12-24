"""The bot's sensitivity-mismatch coupling (aim_coach/bot.py overshoot_bias).

The simulated population gives the Phase 2 sensitivity advisor its evidence: a setup
faster than the player's natural speed must produce overshoot (signed-error sign
flips), a slower one must produce undershoot (long time-to-target, few flips).
"""
import os
import tempfile
import unittest

from tests.helpers import SETTINGS, make_session
from aim_coach.bot import Bot, play
from aim_coach.features import extract_features


def run_grid(bias, skill=0.7, seed=42, duration=15):
    from aim_coach import drills as drillmod, logger as lg
    from aim_coach.engine import Session
    d = drillmod.resolve(drillmod.load_all()["grid_burst"], "P3")
    d["options"]["duration_s"] = duration
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "g.jsonl")
        hdr = lg.make_header({"level": "intermediate"}, SETTINGS, d, "sid", "pid", rng_seed=seed)
        s = Session(d, lg.SessionLogger(path), header=hdr, seed=seed, countdown_s=0)
        play(s, Bot(skill, seed=seed + 1, overshoot_bias=bias))
        s.log.close()
        f = extract_features(path)
    return f["overshoot_rate"], f["time_to_target_ms"], f["accuracy"]


class OvershootCoupling(unittest.TestCase):
    def test_fast_setup_overshoots_more_than_slow_setup(self):
        over_fast, _, _ = run_grid(+0.4)
        over_slow, _, _ = run_grid(-0.4)
        self.assertGreater(over_fast - over_slow, 0.15)

    def test_slow_setup_reaches_targets_later(self):
        _, t_slow, _ = run_grid(-0.4)
        _, t_neutral, _ = run_grid(0.0)
        self.assertGreater(t_slow, t_neutral * 1.5)

    def test_mismatch_costs_accuracy(self):
        _, _, acc_neutral = run_grid(0.0)
        _, _, acc_fast = run_grid(+0.4)
        self.assertLess(acc_fast, acc_neutral)

    def test_neutral_matches_default_bot(self):
        """bias=0 must not change the classic bot's behavior (Phase 1 logs stay valid)."""
        rate_bias, _, _ = run_grid(0.0)
        from aim_coach import drills as drillmod, logger as lg
        from aim_coach.engine import Session
        d = drillmod.resolve(drillmod.load_all()["grid_burst"], "P3")
        d["options"]["duration_s"] = 15
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "g.jsonl")
            hdr = lg.make_header({"level": "intermediate"}, SETTINGS, d, "sid", "pid", rng_seed=42)
            s = Session(d, lg.SessionLogger(path), header=hdr, seed=42, countdown_s=0)
            play(s, Bot(0.7, seed=43))
            s.log.close()
            f_default = extract_features(path)
        self.assertAlmostEqual(rate_bias, f_default["overshoot_rate"], places=6)


if __name__ == "__main__":
    unittest.main()
