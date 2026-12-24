"""Per-session feature extraction from session logs (Phase 2, plan section 6.2).

One feature row per session: identity and label from the `session_meta` header,
summary numbers from the `session_end` footer, and movement features computed
from the event stream:

- overshoot_rate: share of static/blink targets where the crosshair crossed the
  target and came back (signed yaw/pitch errors in the 100 Hz aim samples).
- time_to_target_ms: mean time from a target's spawn to the first aim sample
  within ON_TARGET_DEG of it. Works for every drill family, tracking included.
- reach_rate: share of targets that were ever reached within ON_TARGET_DEG.
- target_kill_rate: killed targets over all targets (a strafing hit rate that
  ignores spray; the shot-level accuracy stays in the footer).
- mean/max_target_speed_mps: speed context for the session. Target speed is
  constant within most drills, so "how accuracy drops as speed rises" is learned
  ACROSS sessions (drill presets scale speed), not within one.
- err_speed_corr: Pearson correlation between target speed and per-target aim
  error, defined only for sessions whose targets vary in speed (n_speed_targets
  records the support); None for constant-speed drills like the core battery.

Readers ignore unknown fields, so this tolerates older and newer log versions.
Plain stdlib on purpose: no numpy/pandas needed to build the dataset.
"""
import json
import math
import os

from .sensitivity import STATIC_MANEUVERS, analyze_overshoot

ON_TARGET_DEG = 2.0   # within this angular error a sample counts as "on target"
MIN_SPEED_POINTS = 5  # need at least this many targets to trust a speed-error correlation

# CSV column order: identity first, then footer summaries, then stream features.
COLUMNS = [
    "player_id", "session_id", "session_index", "date_utc",
    "drill_id", "skill_tag", "preset_id", "label",
    "dpi", "sensitivity", "edpi", "cm_360", "fov_h",
    "log_version", "app_version", "rng_seed",
    "duration_s", "wall_duration_s", "pause_total_s",
    "avg_fps", "p99_frame_ms", "max_frame_ms",
    "accuracy", "score", "kills", "misses", "timeouts", "kills_per_second",
    "mean_reaction_ms", "best_streak",
    "tracking_time_on_target_pct", "mean_angular_error_deg", "mean_shot_error_deg",
    "n_targets", "reach_rate", "time_to_target_ms", "target_kill_rate",
    "mean_target_speed_mps", "max_target_speed_mps",
    "overshoot_rate", "n_overshoot_targets",
    "err_speed_corr", "n_speed_targets",
]


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def pearson(points):
    """Pearson r for (x, y) pairs, or None when undefined (few points or zero variance)."""
    if len(points) < MIN_SPEED_POINTS:
        return None
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    sxx = sum((p[0] - mx) ** 2 for p in points)
    syy = sum((p[1] - my) ** 2 for p in points)
    if sxx <= 0 or syy <= 0:
        return None
    sxy = sum((p[0] - mx) * (p[1] - my) for p in points)
    return sxy / math.sqrt(sxx * syy)


def extract_features(path, meta=None, footer=None):
    """One feature dict for one JSONL log. footer=None (crashed/abandoned) gives footer columns None."""
    if meta is None or footer is None:
        from .history import read_summary
        s = read_summary(path)
        if s is None:
            raise ValueError(f"not an Aim Coach log: {path}")
        meta = meta or s["meta"]
        footer = footer or s["footer"] or {}

    targets = {}       # target_id -> {spawn_t, speed, shot_err, reason, reaction_ms}
    first_on = {}      # target_id -> ms from spawn to first on-target sample
    sample_errs = {}   # target_id -> [angular_error_deg per sample]
    with open(path, encoding="utf-8") as f:
        f.readline()  # header already parsed
        for line in f:
            try:
                ev = json.loads(line)
            except ValueError:
                continue  # a torn last line after a crash must not kill the extraction
            typ = ev.get("type")
            if typ == "target_spawn":
                targets[ev["target_id"]] = {"spawn_t": ev.get("t"), "speed": ev.get("speed_mps") or 0.0,
                                            "shot_err": None, "reason": None}
            elif typ == "aim_sample":
                tid = ev.get("target_id")
                err = ev.get("angular_error_deg")
                if tid is None or err is None or tid not in targets:
                    continue
                sample_errs.setdefault(tid, []).append(err)
                if tid not in first_on and err <= ON_TARGET_DEG:
                    first_on[tid] = ev["t"] - targets[tid]["spawn_t"]
            elif typ == "target_despawn":
                rec = targets.get(ev.get("target_id"))
                if rec is not None:
                    rec["reason"] = ev.get("reason")
            elif typ == "shot":
                tid = ev.get("target_id")
                rec = targets.get(tid) if ev.get("hit") else None
                if rec is not None and ev.get("angular_error_deg") is not None:
                    rec["shot_err"] = ev["angular_error_deg"]

    n_targets = len(targets)
    reached = [dt for tid, dt in first_on.items() if dt >= 0]
    n_killed = sum(1 for r in targets.values() if r["reason"] == "killed")
    speeds = [r["speed"] for r in targets.values()]

    # Per-target error measure: the killing shot's error when there is one,
    # otherwise the mean sample error (tracking drills never fire).
    points = []
    for tid, r in targets.items():
        if r["speed"] <= 0:
            continue
        err = r["shot_err"]
        if err is None:
            err = _mean(sample_errs.get(tid) or [])
        if err is not None:
            points.append((r["speed"], err))

    over_rate, over_n = analyze_overshoot([path]) if n_targets else (None, 0)
    if meta["drill_definition"]["targets"][0]["maneuver"]["type"] not in STATIC_MANEUVERS:
        over_rate, over_n = None, 0
    speed_corr = pearson(points)

    row = {
        "player_id": meta.get("player_id"), "session_id": meta.get("session_id"),
        "session_index": None,  # filled by build_dataset after sorting by date
        "date_utc": meta.get("date_utc"),
        "drill_id": meta.get("drill_id"), "skill_tag": meta.get("skill_tag"),
        "preset_id": meta.get("preset_id"), "label": meta.get("self_reported_level"),
        "dpi": meta.get("dpi"), "sensitivity": meta.get("sensitivity"),
        "edpi": meta.get("edpi"), "cm_360": meta.get("cm_360"), "fov_h": meta.get("fov_h"),
        "log_version": meta.get("log_version"), "app_version": meta.get("app_version"),
        "rng_seed": meta.get("rng_seed"),
        "duration_s": footer.get("duration_s"), "wall_duration_s": footer.get("wall_duration_s"),
        "pause_total_s": footer.get("pause_total_s"),
        "avg_fps": footer.get("avg_fps"), "p99_frame_ms": footer.get("p99_frame_ms"),
        "max_frame_ms": footer.get("max_frame_ms"),
        "accuracy": footer.get("accuracy"), "score": footer.get("score"),
        "kills": footer.get("kills"), "misses": footer.get("misses"), "timeouts": footer.get("timeouts"),
        "kills_per_second": footer.get("kills_per_second"), "mean_reaction_ms": footer.get("mean_reaction_ms"),
        "best_streak": footer.get("best_streak"),
        "tracking_time_on_target_pct": footer.get("tracking_time_on_target_pct"),
        "mean_angular_error_deg": footer.get("mean_angular_error_deg"),
        "mean_shot_error_deg": footer.get("mean_shot_error_deg"),
        "n_targets": n_targets,
        "reach_rate": round(len(reached) / n_targets, 4) if n_targets else None,
        "time_to_target_ms": round(_mean(reached), 1) if reached else None,
        "target_kill_rate": round(n_killed / n_targets, 4) if n_targets else None,
        "mean_target_speed_mps": round(_mean(speeds), 2) if speeds else None,
        "max_target_speed_mps": round(max(speeds), 2) if speeds else None,
        "overshoot_rate": round(over_rate, 4) if over_rate is not None else None,
        "n_overshoot_targets": over_n,
        "err_speed_corr": round(speed_corr, 4) if speed_corr is not None else None,
        "n_speed_targets": len(points),
    }
    return row


def extract_dir(logs_dir, complete_only=True):
    """Extract every readable log in a folder. Yields (path, row|None, reason) with
    reason 'unreadable' | 'incomplete' | None. Rows carry session_index=None."""
    from .history import read_summary
    for fn in sorted(os.listdir(logs_dir)):
        if not fn.endswith(".jsonl"):
            continue
        path = os.path.join(logs_dir, fn)
        s = read_summary(path)
        if s is None:
            yield path, None, "unreadable"
            continue
        if complete_only and s["footer"] is None:
            yield path, None, "incomplete"
            continue
        yield path, extract_features(path, s["meta"], s["footer"]), None
