"""JSONL session logger. One JSON object per line, flushed regularly so a crash leaves a usable file."""
import json
import os
import time as _time

from . import LOG_VERSION, APP_VERSION


def make_header(player, settings, drill, session_id, player_id, started_utc=None, rng_seed=None):
    """Build the first line. Never include names or machine identifiers."""
    from .geometry import edpi, cm_per_360
    dpi, sens = settings["dpi"], settings["sensitivity"]
    definition = {k: v for k, v in drill.items() if k != "presets"}
    head = {
        "type": "session_meta", "log_version": LOG_VERSION, "t": 0.0,
        "player_id": player_id, "session_id": session_id,
        "date_utc": started_utc or _time.strftime("%Y-%m-%dT%H:%M:%SZ", _time.gmtime()),
        "self_reported_level": player.get("level", "beginner"),
        "dpi": dpi, "sensitivity": sens, "fov_h": settings["fov_h"],
        "edpi": round(edpi(dpi, sens), 2), "cm_360": round(cm_per_360(dpi, sens), 2),
        "drill_id": drill["drill_id"], "skill_tag": drill["skill_tag"],
        "preset_id": drill["preset_id"], "weapon_id": "hitscan",
        "drill_definition": definition, "app_version": APP_VERSION,
    }
    if rng_seed is not None:
        head["rng_seed"] = rng_seed  # the session's random seed, so a session can be re-created exactly
    return head


class SessionLogger:
    FLUSH_EVERY = 40

    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._f = open(path, "w", encoding="utf-8")
        self._n = 0
        self.closed = False

    def write(self, obj, force_flush=False):
        if self.closed:
            return
        self._f.write(json.dumps(obj, separators=(",", ":")) + "\n")
        self._n += 1
        if force_flush or self._n % self.FLUSH_EVERY == 0:
            self._f.flush()

    def close(self):
        if self.closed:
            return
        self._f.flush()
        try:
            os.fsync(self._f.fileno())
        except OSError:
            pass
        self._f.close()
        self.closed = True


class NullLogger:
    """Used by tests that do not need a file."""
    path = None
    closed = False

    def __init__(self):
        self.lines = []

    def write(self, obj, force_flush=False):
        self.lines.append(obj)

    def close(self):
        self.closed = True


def log_path(logs_dir, player_id, session_id):
    stamp = _time.strftime("%Y%m%d_%H%M%S")
    return os.path.join(logs_dir, f"session_{player_id[:8]}_{stamp}_{session_id[:8]}.jsonl")
