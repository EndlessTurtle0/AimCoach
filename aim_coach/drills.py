"""Load drill files, validate them against the schema and resolve a difficulty preset."""
import copy
import json
import os

from jsonschema import Draft7Validator

from . import paths

SKILLS = ("accuracy", "reaction", "tracking", "strafing")
PRESETS = ("P1", "P2", "P3", "P4", "P5")

# Where each preset override key lands inside a drill.
TARGET_KEYS = {"size_m", "lifetime_s"}
MANEUVER_KEYS = {
    "speed_mps", "speed_var", "turn_min_s", "turn_max_s", "blink_interval_s", "radius_m",
    "dodge_trigger_deg", "dodge_distance_m", "dodge_cooldown_s", "amplitude_x_m", "amplitude_y_m",
    "hop_height_m", "hop_period_s", "react_after_s", "react_boost",
}
SPAWNER_KEYS = {
    "max_alive", "delay_min_s", "delay_max_s", "distance_m", "width_m", "height_m",
    "center_dead_zone_pct", "grid_cols", "grid_rows", "wave_size", "min_jump_m",
}
OPTION_KEYS = {"duration_s", "max_kills"}
INT_KEYS = {"max_alive", "grid_cols", "grid_rows", "wave_size", "max_kills"}


class DrillError(ValueError):
    pass


def _schema():
    with open(paths.schema_path(), encoding="utf-8") as f:
        return json.load(f)


def validate_drill(d):
    errs = sorted(Draft7Validator(_schema()).iter_errors(d), key=lambda e: list(e.path))
    if errs:
        msg = "; ".join(f"{'/'.join(str(p) for p in e.path) or '<root>'}: {e.message}" for e in errs[:5])
        raise DrillError(f"{d.get('drill_id', '?')}: {msg}")
    for pid, ov in d["presets"].items():
        for k in ov:
            if not (k in TARGET_KEYS or k in MANEUVER_KEYS or k in SPAWNER_KEYS or k in OPTION_KEYS):
                raise DrillError(f"{d['drill_id']}: preset {pid} has unknown key '{k}'")


def load_all(directory=None):
    """Return {drill_id: drill} ordered by the drill's 'order' field."""
    directory = directory or paths.drills_dir()
    out = []
    for fn in sorted(os.listdir(directory)):
        if fn.endswith(".json"):
            with open(os.path.join(directory, fn), encoding="utf-8") as f:
                d = json.load(f)
            validate_drill(d)
            out.append(d)
    out.sort(key=lambda d: d["order"])
    return {d["drill_id"]: d for d in out}


def resolve(drill, preset_id):
    """Return a deep copy of the drill with the preset's overrides applied."""
    if preset_id not in PRESETS:
        raise DrillError(f"unknown preset {preset_id}")
    d = copy.deepcopy(drill)
    for k, v in d["presets"][preset_id].items():
        v = int(round(v)) if k in INT_KEYS else v
        if k in TARGET_KEYS:
            for t in d["targets"]:
                t[k] = v
        elif k in MANEUVER_KEYS:
            for t in d["targets"]:
                t["maneuver"][k] = v
        elif k in SPAWNER_KEYS:
            d["spawner"][k] = v
        elif k in OPTION_KEYS:
            d["options"][k] = v
    d["preset_id"] = preset_id
    return d
