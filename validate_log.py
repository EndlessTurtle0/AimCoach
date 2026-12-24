#!/usr/bin/env python3
"""Check an Aim Coach session log (JSONL) against the log format.

Usage:  python validate_log.py logs/<file>.jsonl [more files ...]
Exit code 0 = valid (complete or incomplete), 1 = invalid, 2 = usage error.
A log with no session_end line is "valid but incomplete" (e.g. the game crashed or the drill was abandoned).
"""
import json
import math
import sys

REQUIRED_META = [
    "type", "log_version", "player_id", "session_id", "date_utc", "self_reported_level", "dpi", "sensitivity",
    "fov_h", "edpi", "cm_360", "drill_id", "skill_tag", "preset_id", "drill_definition", "app_version",
]
SKILLS = {"accuracy", "reaction", "tracking", "strafing"}
LEVELS = {"beginner", "intermediate", "experienced"}
KNOWN = {"session_meta", "target_spawn", "target_despawn", "shot", "aim_sample",
         "session_paused", "session_resumed", "session_end"}
BANNED_KEYS = {"name", "display_name", "username", "user", "email", "hostname", "computer", "machine", "ip"}
SAMPLE_MS = 10.0


class Invalid(Exception):
    pass


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _scan_banned(o, line_no):
    if isinstance(o, dict):
        for k, v in o.items():
            if k.lower() in BANNED_KEYS:
                raise Invalid(f"line {line_no}: identity field '{k}' must never appear in a log")
            _scan_banned(v, line_no)
    elif isinstance(o, list):
        for v in o:
            _scan_banned(v, line_no)


def validate(path):
    """Return 'complete' or 'incomplete'. Raise Invalid with a line-numbered message otherwise."""
    lines = []
    with open(path, encoding="utf-8") as f:
        for i, raw in enumerate(f, 1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                lines.append((i, json.loads(raw)))
            except json.JSONDecodeError as e:
                # a crash can truncate the very last line; anything earlier is a real error
                if i == sum(1 for _ in open(path, encoding="utf-8")):
                    break
                raise Invalid(f"line {i}: not valid JSON ({e.msg})")
    if not lines:
        raise Invalid("file is empty")

    n0, meta = lines[0]
    if meta.get("type") != "session_meta":
        raise Invalid("line 1: first line must be session_meta")
    for k in REQUIRED_META:
        if k not in meta:
            raise Invalid(f"line 1: session_meta missing '{k}'")
    if meta["skill_tag"] not in SKILLS:
        raise Invalid(f"line 1: bad skill_tag '{meta['skill_tag']}'")
    if meta["self_reported_level"] not in LEVELS:
        raise Invalid(f"line 1: bad self_reported_level '{meta['self_reported_level']}'")
    for k in ("dpi", "sensitivity", "fov_h", "edpi", "cm_360"):
        if not _finite(meta[k]) or meta[k] <= 0:
            raise Invalid(f"line 1: '{k}' must be a positive number")
    # the drill definition has a 'name' field (the drill's title, not a person), so it is not scanned
    _scan_banned({k: v for k, v in meta.items() if k != 'drill_definition'}, 1)

    live, seen = set(), set()
    last_t = 0.0
    paused = False
    last_sample_t = None
    n_shots = n_hits = n_kills = n_timeouts = 0
    footer = None
    for ln, ev in lines[1:]:
        _scan_banned(ev, ln)
        typ = ev.get("type")
        if footer is not None:
            raise Invalid(f"line {ln}: nothing may follow session_end")
        if typ not in KNOWN:
            continue  # readers ignore unknown event types
        if typ == "session_meta":
            raise Invalid(f"line {ln}: second session_meta")
        t = ev.get("t")
        if not _finite(t):
            raise Invalid(f"line {ln}: '{typ}' has no finite t")
        if t + 1e-6 < last_t:
            raise Invalid(f"line {ln}: t went backwards ({t} < {last_t})")
        last_t = t
        if typ == "target_spawn":
            tid = ev.get("target_id")
            if tid in live:
                raise Invalid(f"line {ln}: duplicate live target_id {tid}")
            if tid in seen:
                raise Invalid(f"line {ln}: target_id {tid} reused")
            live.add(tid)
            seen.add(tid)
        elif typ == "target_despawn":
            tid = ev.get("target_id")
            if tid not in live:
                raise Invalid(f"line {ln}: despawn of target {tid} that is not live")
            live.discard(tid)
            if ev.get("reason") == "killed":
                n_kills += 1
                if not _finite(ev.get("reaction_ms")) or ev["reaction_ms"] < 0:
                    raise Invalid(f"line {ln}: killed despawn needs reaction_ms >= 0")
            elif ev.get("reason") == "timeout":
                n_timeouts += 1
        elif typ == "shot":
            n_shots += 1
            if ev.get("hit"):
                n_hits += 1
            for k in ("view_yaw_deg", "view_pitch_deg", "score_total"):
                if not _finite(ev.get(k)):
                    raise Invalid(f"line {ln}: shot field '{k}' must be a finite number")
            for k in ("angular_error_deg", "yaw_err_deg", "pitch_err_deg", "distance_m"):
                v = ev.get(k)
                if v is not None and not _finite(v):
                    raise Invalid(f"line {ln}: shot field '{k}' must be finite or null")
            ae = ev.get("angular_error_deg")
            if ae is not None and not (0 <= ae <= 180):
                raise Invalid(f"line {ln}: angular_error_deg out of range")
            if ev.get("hit") and ev.get("target_id") is None:
                raise Invalid(f"line {ln}: a hit needs a target_id")
        elif typ == "aim_sample":
            if not (_finite(ev.get("yaw_deg")) and _finite(ev.get("pitch_deg"))):
                raise Invalid(f"line {ln}: aim_sample needs finite yaw_deg and pitch_deg")
            if last_sample_t is not None and abs((t - last_sample_t) - SAMPLE_MS) > 0.6:
                raise Invalid(f"line {ln}: aim_sample spacing {t - last_sample_t:.1f} ms, expected {SAMPLE_MS:.0f}")
            last_sample_t = t
            if ev.get("target_id") is not None:
                if ev["target_id"] not in live:
                    raise Invalid(f"line {ln}: aim_sample references non-live target {ev['target_id']}")
                for k in ("yaw_err_deg", "pitch_err_deg", "angular_error_deg"):
                    if not _finite(ev.get(k)):
                        raise Invalid(f"line {ln}: aim_sample with a target needs finite '{k}'")
        elif typ == "session_paused":
            if paused:
                raise Invalid(f"line {ln}: pause while already paused")
            paused = True
        elif typ == "session_resumed":
            if not paused:
                raise Invalid(f"line {ln}: resume without a pause")
            if not _finite(ev.get("wall_delta_ms")) or ev["wall_delta_ms"] < 0:
                raise Invalid(f"line {ln}: session_resumed needs wall_delta_ms >= 0")
            paused = False
        elif typ == "session_end":
            footer = ev
            if live:
                raise Invalid(f"line {ln}: session_end with live targets {sorted(live)[:3]}")
            if paused:
                raise Invalid(f"line {ln}: session_end while paused")
            for key, val in (("shots", n_shots), ("hits", n_hits), ("kills", n_kills), ("timeouts", n_timeouts)):
                if ev.get(key) != val:
                    raise Invalid(f"line {ln}: footer {key}={ev.get(key)} but events say {val}")
            if ev.get("misses") != n_shots - n_hits:
                raise Invalid(f"line {ln}: footer misses does not match shots - hits")
            if ev.get("accuracy") is not None and not 0 <= ev["accuracy"] <= 1:
                raise Invalid(f"line {ln}: accuracy out of range")
    return "complete" if footer is not None else "incomplete"


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    bad = 0
    for p in argv[1:]:
        try:
            state = validate(p)
            print(f"VALID ({state}): {p}")
        except Invalid as e:
            bad += 1
            print(f"INVALID: {p}: {e}")
        except OSError as e:
            bad += 1
            print(f"ERROR: {p}: {e}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
