import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from aim_coach import drills                                  # noqa: E402
from aim_coach.engine import Session                          # noqa: E402
from aim_coach.logger import NullLogger, SessionLogger, make_header  # noqa: E402

SETTINGS = {"dpi": 800, "sensitivity": 1.0, "fov_h": 103}
PLAYER = {"level": "beginner"}


def make_session(drill_id, preset="P3", seed=1, path=None, countdown=0.0, duration=None):
    import random
    d = drills.resolve(drills.load_all()[drill_id], preset)
    if duration:
        d["options"]["duration_s"] = duration
    logger = SessionLogger(path) if path else NullLogger()
    header = make_header(PLAYER, SETTINGS, d, "11111111-2222-3333-4444-555555555555",
                         "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", rng_seed=seed)
    return Session(d, logger, header=header, countdown_s=countdown, seed=seed)
