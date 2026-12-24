"""Create SIMULATED session logs for developing the Phase 2 pipeline before real players have played.

    python tools/make_sample_logs.py out_folder [--players 60] [--sessions 10]

Simulated players are NOT real data and must never go in the final report as if they were.
Each log is a normal Aim Coach log, so validate_log.py and your feature code work on it unchanged.

The population is built so every Phase 2 coach part has a real signal to learn from:

1. skill tiers      - base skill by self-reported level, plus per-player spread;
2. weak families    - every player has a relatively weaker skill family (stable across
                      their sessions), so drill recommendation has something to find;
3. progress         - skill improves a little with each session, some players plateau;
4. sensitivity      - each player has a natural cm/360; their actual setup is a noisy
                      version of it. A setup faster than natural produces overshoot
                      (crossing past targets and correcting), a slower one produces
                      undershoot (longer time-to-target), and a badly mismatched setup
                      costs a little raw performance - the evidence the sensitivity
                      advisor and the models act on;
5. neglect          - players sometimes skip a drill for a session, so "not played
                      lately" happens too.
"""
import argparse
import math
import os
import random
import sys
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from aim_coach import drills as drillmod, logger as lg  # noqa: E402
from aim_coach.bot import Bot, play  # noqa: E402
from aim_coach.engine import Session  # noqa: E402

CORE = ["grid_burst", "reflex_flash", "smooth_follow", "strafe_chase"]
DPIS = [400, 800, 1600]


def sens_from_cm360(dpi, cm360):
    """sensitivity that yields the given cm per 360 at the given DPI (geometry.cm_per_360)."""
    return 2.54 * 360.0 / (0.022 * dpi * cm360)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--players", type=int, default=60)
    ap.add_argument("--sessions", type=int, default=10)
    ap.add_argument("--duration", type=int, default=30, help="seconds per drill (shorter = faster to generate)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rng = random.Random(1)
    allm = drillmod.load_all()
    n = 0
    for pi in range(a.players):
        level = ("beginner", "intermediate", "experienced")[pi % 3]
        base_skill = {"beginner": 0.2, "intermediate": 0.55, "experienced": 0.9}[level] + rng.uniform(-0.08, 0.08)
        fam_off = {s: rng.uniform(-0.18, 0.18) for s in drillmod.SKILLS}
        plateau_si = rng.randint(4, max(4, a.sessions))  # skill stops growing after this session index
        pid = str(uuid.uuid4())
        player = {"level": level}
        # --- mouse setup: a natural speed, and the actual setup as a noisy version of it
        natural_cm360 = max(14.0, rng.lognormvariate(math.log(35.0), 0.30))
        actual_cm360 = max(10.0, natural_cm360 * math.exp(rng.gauss(0.0, 0.35)))
        dpi = rng.choice(DPIS)
        sens = round(sens_from_cm360(dpi, actual_cm360), 2)
        settings = {"dpi": dpi, "sensitivity": sens, "fov_h": 103}
        mismatch_ln = math.log(actual_cm360 / natural_cm360)  # <0: mouse faster than natural
        overshoot_bias = max(-0.5, min(0.5, -mismatch_ln * 0.55))
        mismatch_penalty = 0.05 * abs(mismatch_ln)  # a badly matched setup costs raw performance
        for si in range(a.sessions):
            for did in CORE:
                if rng.random() < 0.10:  # neglect: the drill is skipped this day
                    continue
                preset = "P3"
                d = drillmod.resolve(allm[did], preset)
                d["options"]["duration_s"] = a.duration
                practice = 0.02 * min(si, plateau_si)
                skill = min(0.99, max(0.02, base_skill + fam_off[d["skill_tag"]] + practice - mismatch_penalty))
                sid = str(uuid.uuid4())
                seed = rng.randrange(10 ** 6)  # one seed per session, recorded in the log header
                path = lg.log_path(a.out, pid, sid)
                hdr = lg.make_header(player, settings, d, sid, pid, rng_seed=seed)
                hdr["date_utc"] = f"2026-12-{1 + si:02d}T12:00:00Z"
                s = Session(d, lg.SessionLogger(path), header=hdr, seed=seed, countdown_s=0)
                play(s, Bot(skill, seed=rng.randrange(10 ** 6), overshoot_bias=overshoot_bias))
                n += 1
    print(f"wrote {n} simulated logs for {a.players} players to {a.out}")


if __name__ == "__main__":
    main()
