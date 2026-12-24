"""Sensitivity AI: a performance-based sensitivity suggestion with the reasoning behind it.

It combines three sources, and reports each one so the player can see WHY a value is suggested:

1. Aim evidence from the player's own session logs (overshoot on static targets, accuracy, shot error).
   Only sessions played at the CURRENT setting count, because the evidence says nothing about other settings.
2. The trained skill-tier model (random forest), which reads the player's level from their sessions.
   Stronger players get smaller steps, because they have usually tuned their setup already.
3. The trained improvement model (regressor), used as a what-if check: it forecasts the next-session
   accuracy at the current and at the suggested sensitivity. If it forecasts a drop, the step is halved.

When the model files are missing the module still works from the aim evidence alone (rules mode).
A suggestion is always a starting point to test for a few sessions, never an optimal value.
"""
import math

from . import ai_models
from . import sensitivity as rules_sens
from .features import extract_features
from .geometry import cm_per_360, edpi

MIN_FLICKS = 20          # static-target flicks needed before a suggestion is made
MAX_SESSIONS = 20        # most recent sessions that are read
MATCH_TOL = 0.04         # a session counts as "at the current setting" within 4% of cm per 360
OVER_HIGH, OVER_LOW = 0.45, 0.12
RANGE_LO, RANGE_HI = rules_sens.COMMON_RANGE_CM
TIER_STEP = {"beginner": 1.0, "intermediate": 0.85, "experienced": 0.6}
ALT_DPIS = (400, 800, 1600)


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def fmt_sens(s):
    """Sensitivity text that never hides a small change behind rounding."""
    return f"{s:.2f}" if abs(s * 100 - round(s * 100)) < 1e-6 else f"{s:.3f}"


def _rows_for(sessions):
    rows = []
    for s in sessions[-MAX_SESSIONS:]:
        if not s.get("footer"):
            continue
        try:
            rows.append(extract_features(s["path"], s["meta"], s["footer"]))
        except (OSError, ValueError, KeyError):
            continue
    return rows


def _band_distance(cm):
    lo, hi = RANGE_LO * 0.9, RANGE_HI * 1.1
    return max(0.0, lo - cm, cm - hi)


def _forecast(coach, rows, dpi, current, candidate):
    """(accuracy at current, accuracy at candidate) from the improvement model, or None."""
    if getattr(coach, "mode", "rules") != "model" or getattr(coach, "improve_acc", None) is None or not rows:
        return None
    base = rows[-6:]

    def with_sens(r, s):
        r2 = dict(r)
        r2.update(dpi=dpi, sensitivity=s, edpi=edpi(dpi, s), cm_360=cm_per_360(dpi, s))
        return r2
    try:
        cur = coach.improve_acc.predict(coach._vectorize([with_sens(r, current) for r in base]))
        new = coach.improve_acc.predict(coach._vectorize([with_sens(r, candidate) for r in base]))
        return _clamp(float(sum(cur) / len(cur))), _clamp(float(sum(new) / len(new)))
    except Exception:  # a broken model must never break the screen
        return None


def _flick_drill_names(drills, limit=3):
    ok = [d for d in drills.values()
          if d["targets"][0]["maneuver"]["type"] in rules_sens.STATIC_MANEUVERS and d["options"]["player_can_shoot"]]
    prefer = ("reflex_flash", "wide_flick", "micro_targets", "grid_burst")
    ok.sort(key=lambda d: (prefer.index(d["drill_id"]) if d["drill_id"] in prefer else 99, d.get("order", 0)))
    return [d["name"] for d in ok[:limit]]


def analyze(coach, sessions, drills, dpi, sens, ai=None):
    """Everything the Sensitivity AI screen shows, as one dict (see the keys set below)."""
    cm = cm_per_360(dpi, sens)
    model_on = getattr(coach, "mode", "rules") == "model"
    all_rows = _rows_for(sessions)
    rows = [r for r in all_rows if r.get("cm_360") and abs(r["cm_360"] / cm - 1.0) <= MATCH_TOL]
    adv = ai_models.sensitivity_gap(ai, sessions, cm)       # the trained sensitivity model, when its files are present
    out = {
        "model_used": "sens_advisor" if adv else None, "gap": adv["gap"] if adv else None,
        "dpi": dpi, "sensitivity": sens, "edpi": round(edpi(dpi, sens), 1), "cm_360": round(cm, 1),
        "model_on": model_on, "n_sessions": len(rows), "n_ignored": len(all_rows) - len(rows),
        "action": "collect", "recommended": None, "confidence": None, "progress": 0.0,
        "n_flicks": 0, "min_flicks": MIN_FLICKS, "overshoot": None, "accuracy": None, "shot_err": None,
        "tier": None, "forecast": None, "equivalents": {}, "reasons": [], "flick_drills": _flick_drill_names(drills),
    }

    # ---- evidence from the logs
    flick_rows = [r for r in rows if r.get("overshoot_rate") is not None and (r.get("n_overshoot_targets") or 0) > 0]
    n_fl = sum(r["n_overshoot_targets"] for r in flick_rows)
    over = (sum(r["overshoot_rate"] * r["n_overshoot_targets"] for r in flick_rows) / n_fl) if n_fl else None
    out["n_flicks"], out["overshoot"] = n_fl, over
    out["accuracy"] = _mean([r.get("accuracy") for r in rows])
    out["shot_err"] = _mean([r.get("mean_shot_error_deg") for r in rows])
    tier = coach.tier_for_rows(rows[-8:]) if (model_on and rows) else None
    out["tier"] = tier

    # ---- reasoning that does not depend on the decision
    reasons = []
    if cm < RANGE_LO:
        reasons.append(("warn", "SETUP", f"{cm:.0f} cm per 360 is faster than the common {RANGE_LO:.0f} to "
                                         f"{RANGE_HI:.0f} cm range, so small corrections are harder."))
    elif cm > RANGE_HI:
        reasons.append(("warn", "SETUP", f"{cm:.0f} cm per 360 is slower than the common {RANGE_LO:.0f} to "
                                         f"{RANGE_HI:.0f} cm range, so big flicks can run out of mousepad."))
    else:
        reasons.append(("good", "SETUP", f"{cm:.0f} cm per 360 sits inside the common {RANGE_LO:.0f} to "
                                         f"{RANGE_HI:.0f} cm range."))

    if not adv and (over is None or n_fl < MIN_FLICKS):
        out["progress"] = _clamp(n_fl / MIN_FLICKS)
        need = MIN_FLICKS - n_fl
        names = ", ".join(out["flick_drills"])
        reasons.append(("info", "AIM DATA", f"Only {n_fl} flick targets recorded at this setting. {need} more are needed. "
                                             f"Play {names} and the AI will scan again."))
        if out["n_ignored"]:
            reasons.append(("info", "NOTE", f"{out['n_ignored']} earlier session(s) used a different sensitivity, so they "
                                            f"are ignored."))
        if tier:
            reasons.append(("good", "MODEL", f"The skill model reads your play as {tier} so far."))
        out["reasons"] = reasons
        return out

    out["progress"] = 1.0
    if adv:
        g = adv["gap"]
        word = "fast" if g > 0 else "slow"
        reasons.append(("bad" if abs(g) > 0.15 else "warn" if abs(g) > 0.07 else "good", "SENS MODEL",
                        f"The sensitivity model reads your setup as about {abs(g) * 100:.0f}% too {word} for your natural "
                        f"speed ({adv['n_sessions']} sessions, {adv['n_targets']} targets)." if abs(g) >= 0.03 else
                        f"The sensitivity model finds your setup close to your natural speed "
                        f"({adv['n_sessions']} sessions, {adv['n_targets']} targets)."))
    else:
        reasons.append(("bad" if over > OVER_HIGH else "warn" if over < OVER_LOW else "good", "AIM DATA",
                        f"You crossed past the target and corrected on {over * 100:.0f}% of {n_fl} flick targets "
                        f"(a normal range is {OVER_LOW * 100:.0f}% to {OVER_HIGH * 100:.0f}%)."))

    # ---- decision from the evidence
    strength = 0.0
    if adv:                                                 # model path: damped, clipped step toward the natural speed
        step_cm = max(-adv["clip"], min(adv["clip"], adv["damping"] * adv["gap"]))
        strength = _clamp(abs(adv["gap"]) / 0.35)
        base_step = math.exp(-step_cm) - 1.0                # gap > 0: setup too fast, so sensitivity goes down
    elif over > OVER_HIGH:
        strength = _clamp((over - OVER_HIGH) / 0.35)
        base_step = -(0.08 + 0.10 * strength)
    elif over < OVER_LOW:
        strength = _clamp((OVER_LOW - over) / OVER_LOW)
        base_step = 0.05 + 0.08 * strength
    else:
        base_step = 0.0
    tier_scale = 1.0 if adv else TIER_STEP.get(tier, 0.85)
    step = base_step * tier_scale
    why = None
    if step == 0.0 and not adv and (cm > RANGE_HI or cm < RANGE_LO):
        step = (0.08 if cm > RANGE_HI else -0.08) * tier_scale  # evidence is neutral: nudge toward the common range
        why = "range"
    factor = 1.0 + step

    blocked = clamped = False
    lo_b, hi_b = RANGE_LO * 0.9, RANGE_HI * 1.1  # practical band: the common range plus 10% either side
    if factor < 1.0:                       # lower sensitivity = more cm per 360
        if cm >= hi_b:
            blocked = True
        elif factor < cm / hi_b:
            factor, clamped = cm / hi_b, True
    elif factor > 1.0:                     # higher sensitivity = fewer cm per 360
        if cm <= lo_b:
            blocked = True
        elif factor > cm / lo_b:
            factor, clamped = cm / lo_b, True
    if blocked:
        factor, step = 1.0, 0.0
    elif clamped:
        step = factor - 1.0

    cand = round(sens * factor, 2 if sens >= 0.3 else 3)
    fc = None
    halved = False
    if cand != sens:
        fc = _forecast(coach, rows, dpi, sens, cand)
        if fc and fc[1] - fc[0] < -0.01:
            halved = True
            factor = 1.0 + step / 2
            cand = round(sens * factor, 2 if sens >= 0.3 else 3)
            fc = _forecast(coach, rows, dpi, sens, cand) if cand != sens else None
    if abs(cand - sens) / max(sens, 1e-6) < 0.015:
        cand, factor = sens, 1.0
        fc = None

    action = "keep" if cand == sens else ("raise" if cand > sens else "lower")
    out["action"] = action
    out["forecast"] = fc
    if action != "keep":
        new_cm = cm_per_360(dpi, cand)
        out["recommended"] = {"sensitivity": cand, "edpi": round(edpi(dpi, cand), 1), "cm_360": round(new_cm, 1),
                              "change_pct": round((cand / sens - 1.0) * 100.0, 1)}
        target = cand
    else:
        target = sens
    for d in ALT_DPIS:
        if d != dpi:
            out["equivalents"][d] = round(edpi(dpi, target) / d, 3)

    # ---- confidence
    data = 0.35 + 0.35 * _clamp((adv["n_targets"] / 1.5 if adv else n_fl) / 80.0)
    if adv:
        agree = 1.0 - _clamp(adv["sd"] / 0.25)               # sessions that agree with each other earn more trust
        conf = data + 0.15 * agree + (0.12 * strength if action != "keep" else 0.10) + (0.05 if tier else 0.0)
    elif action == "keep":
        conf = data + 0.20 * (1.0 - abs(over - 0.28) / 0.28 if over is not None and OVER_LOW <= over <= OVER_HIGH else 0.0)
    else:
        conf = data + 0.12 * strength + (0.05 if tier else 0.0)
        if fc:
            conf += 0.15 if fc[1] - fc[0] >= 0.005 else 0.0
        if why == "range":
            conf -= 0.12
    out["confidence"] = _clamp(conf, 0.25, 0.95)

    # ---- reasons that describe the decision
    if tier:
        scale_txt = "" if adv else {"experienced": "so steps stay small", "intermediate": "so steps stay moderate",
                                    "beginner": "so full steps are allowed"}.get(tier, "")
        line = f"The skill model reads you as {tier} over {len(rows[-8:])} sessions" + (f", {scale_txt}." if scale_txt else ".")
        if fc:
            digits = 1 if abs(fc[1] - fc[0]) < 0.01 else 0
            line += f" Forecast accuracy {fc[0] * 100:.{digits}f}% to {fc[1] * 100:.{digits}f}% at the new value."
        if halved:
            line += " The full step forecast a small drop, so it was halved."
        reasons.append(("good", "MODEL", line))
    elif not model_on:
        reasons.append(("info", "RULES", "Trained model files were not found, so this uses your aim data only."))
    if action == "lower":
        reasons.append(("warn", "DECISION", f"Lower sensitivity by {abs(out['recommended']['change_pct']):.0f}% "
                                            f"{'to match your natural speed' if adv else 'to cut overshoot'} "
                                            f"({cm:.0f} to {out['recommended']['cm_360']:.0f} cm per 360)"
                                            f"{', capped to stay in a practical range' if clamped else ''}."
                        if why is None else
                        f"Your setup is faster than the common range, so a {abs(out['recommended']['change_pct']):.0f}% "
                        f"slower value is suggested."))
    elif action == "raise":
        reasons.append(("good", "DECISION", f"Raise sensitivity by {out['recommended']['change_pct']:.0f}% "
                                            f"({cm:.0f} to {out['recommended']['cm_360']:.0f} cm per 360)."
                        if why is None else
                        f"Your overshoot is normal and your setup is slower than the common range, so a "
                        f"{out['recommended']['change_pct']:.0f}% faster value is suggested."))
    elif blocked:
        reasons.append(("info", "DECISION", "A change in that direction would move you further from the common range. "
                                            "Keep this value and work on flick control first."))
    else:
        reasons.append(("good", "DECISION", "Your aim data and setup agree. Keep this sensitivity for now."))
    if out["n_ignored"]:
        reasons.append(("info", "NOTE", f"{out['n_ignored']} earlier session(s) used a different sensitivity and were ignored."))
    out["reasons"] = reasons
    return out
