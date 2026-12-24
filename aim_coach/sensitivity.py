"""Sensitivity and DPI suggestion. A starting point to test, never a promise of an optimal value."""
import json

from .geometry import cm_per_360, edpi

COMMON_RANGE_CM = (25.0, 55.0)  # a range many players use; individual preference varies a lot
STATIC_MANEUVERS = ("static", "blink")


def analyze_overshoot(log_paths, min_err_deg=0.5):
    """Share of static-target flicks where the crosshair crossed the target and came back.

    Uses the signed errors in aim_sample events. Returns (overshoot_rate, n_targets) or (None, 0).
    """
    n_targets = n_over = 0
    for path in log_paths:
        try:
            with open(path, encoding="utf-8") as f:
                meta = json.loads(f.readline())
                man = meta["drill_definition"]["targets"][0]["maneuver"]["type"]
                if man not in STATIC_MANEUVERS:
                    continue
                state = {}  # target_id -> [last_sign_yaw, last_sign_pitch, flips]
                for line in f:
                    ev = json.loads(line)
                    t = ev.get("type")
                    if t == "aim_sample" and ev.get("target_id"):
                        st = state.setdefault(ev["target_id"], [0, 0, 0])
                        if ev["angular_error_deg"] > 20:
                            continue
                        for idx, key in ((0, "yaw_err_deg"), (1, "pitch_err_deg")):
                            e = ev[key]
                            if abs(e) > min_err_deg:
                                sign = 1 if e > 0 else -1
                                if st[idx] and sign != st[idx]:
                                    st[2] += 1
                                st[idx] = sign
                    elif t == "target_despawn" and ev.get("reason") == "killed" and ev["target_id"] in state:
                        n_targets += 1
                        n_over += 1 if state.pop(ev["target_id"])[2] > 0 else 0
        except (OSError, ValueError, KeyError):
            continue
    return (n_over / n_targets, n_targets) if n_targets else (None, 0)


def suggest(dpi, sensitivity, overshoot_rate=None, n_targets=0):
    """Return a dict: current values, notes and one cautious suggestion."""
    cm = cm_per_360(dpi, sensitivity)
    notes = []
    factor = 1.0
    if cm < COMMON_RANGE_CM[0]:
        notes.append(f"{cm:.0f} cm per 360 is faster than the common range of {COMMON_RANGE_CM[0]:.0f} to "
                     f"{COMMON_RANGE_CM[1]:.0f} cm. Very fast settings make small corrections hard.")
    elif cm > COMMON_RANGE_CM[1]:
        notes.append(f"{cm:.0f} cm per 360 is slower than the common range of {COMMON_RANGE_CM[0]:.0f} to "
                     f"{COMMON_RANGE_CM[1]:.0f} cm. Very slow settings can run out of mousepad on big flicks.")
    else:
        notes.append(f"{cm:.0f} cm per 360 is inside the common range of {COMMON_RANGE_CM[0]:.0f} to "
                     f"{COMMON_RANGE_CM[1]:.0f} cm.")
    if overshoot_rate is not None and n_targets >= 20:
        if overshoot_rate > 0.45:
            factor = 0.88
            notes.append(f"You crossed past the target and came back on {overshoot_rate * 100:.0f}% of static "
                         f"targets. That often means sensitivity is a little high.")
        elif overshoot_rate < 0.12:
            factor = 1.08
            notes.append(f"You rarely overshot ({overshoot_rate * 100:.0f}% of targets). A slightly higher "
                         f"sensitivity may be worth testing if big flicks feel slow.")
        else:
            notes.append(f"Overshoot on {overshoot_rate * 100:.0f}% of targets is in a normal range.")
    elif overshoot_rate is None or n_targets < 20:
        notes.append("Play more flick drills (for example Reflex Flash or Wide Flick) so there is enough data "
                     "to look for overshoot.")
    suggestion = None
    if factor != 1.0:
        new_sens = round(sensitivity * factor, 3)
        new_cm = cm_per_360(dpi, new_sens)
        if new_cm > COMMON_RANGE_CM[1] * 1.1 or new_cm < COMMON_RANGE_CM[0] * 0.9:
            notes.append("A change in that direction would move you well outside the common range, so work on "
                         "flick control at your current setting first.")
            factor = 1.0
    if factor != 1.0:
        suggestion = {"sensitivity": new_sens, "edpi": round(edpi(dpi, new_sens), 1),
                      "cm_360": round(cm_per_360(dpi, new_sens), 1)}
        notes.append(f"Try sensitivity {new_sens} for a few sessions and compare. This is a starting point to "
                     f"test, not an optimal value.")
    return {"dpi": dpi, "sensitivity": sensitivity, "edpi": round(edpi(dpi, sensitivity), 1),
            "cm_360": round(cm, 1), "notes": notes, "suggestion": suggestion}
