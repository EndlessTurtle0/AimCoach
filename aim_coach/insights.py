"""Insights built from a player's own session history. Nothing here trains a model.

Most items are plain statistics on the logs (weak spots, forecast, plateau, fatigue, badges, plan, tips).
`explain_tier` is the one place that uses the trained skill-tier model, and it falls back to None without it.
Every function is safe on an empty history and never raises on a damaged log.
"""
import json
import math
from collections import defaultdict

from . import ai_models, rules
from . import drills as drillmod

SKILLS = drillmod.SKILLS


# ------------------------------------------------------------------ log reading
def read_shots(path):
    """Shot events of one session log: [{t, hit, ye, pe, ang, dist, score, streak}]. [] on any problem."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"type":"shot"' not in line:
                    continue
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                out.append({"t": e.get("t", 0.0), "hit": bool(e.get("hit")), "ye": e.get("yaw_err_deg"),
                            "pe": e.get("pitch_err_deg"), "ang": e.get("angular_error_deg"),
                            "dist": e.get("distance_m"), "score": e.get("score_total", 0.0),
                            "streak": e.get("streak", 0)})
    except OSError:
        return []
    return out


def _shooting(sessions):
    return [s for s in sessions if s.get("footer") and (s["footer"].get("shots") or 0) >= 8
            and s["meta"].get("skill_tag") != "tracking"]


def _ratings_series(sessions):
    out = []
    for s in sessions:
        if s.get("footer"):
            try:
                out.append(rules.session_rating(s["meta"]["skill_tag"], s["footer"], s["meta"]["preset_id"]))
            except (KeyError, TypeError, ValueError):
                continue
    return out


# ------------------------------------------------------------------ A1 weak spots
def _direction(dx, dy):
    parts = []
    if abs(dy) >= 0.5:
        parts.append("high" if dy > 0 else "low")
    if abs(dx) >= 0.5:
        parts.append("right" if dx > 0 else "left")
    return "-".join(parts)


def weak_spots(sessions, max_sessions=8):
    """Findings from the last shooting sessions: miss drift, distance weakness, speed. Each finding is
    {kind, title, detail, drill_id, severity (0-1), value}."""
    shoot = _shooting(sessions)[-max_sessions:]
    shots = []
    for s in shoot:
        shots.extend(read_shots(s["path"]))
    out = []
    misses = [x for x in shots if not x["hit"] and x["ye"] is not None and x["pe"] is not None]
    if len(misses) >= 12:
        # a miss lands opposite to the target's error (error = target minus view)
        dx = -sum(m["ye"] for m in misses) / len(misses)
        dy = -sum(m["pe"] for m in misses) / len(misses)
        side = sum(1 for m in misses if (-m["ye"] > 0) == (dx > 0)) / len(misses)
        vert = sum(1 for m in misses if (-m["pe"] > 0) == (dy > 0)) / len(misses)
        name = _direction(dx if side >= 0.58 else 0, dy if vert >= 0.58 else 0)
        if name:
            mag = math.hypot(dx if side >= 0.58 else 0, dy if vert >= 0.58 else 0)
            out.append({"kind": "drift", "title": f"Your misses drift {name}",
                        "detail": f"On average a miss lands {mag:.1f} degrees {name} of the target "
                                  f"({len(misses)} misses checked). Aim a little {_opposite(name)} of where it feels right.",
                        "drill_id": "micro_targets" if "high" in name or "low" in name else "wide_flick",
                        "severity": min(1.0, mag / 3.0), "value": mag})
    dist = [x for x in shots if x["dist"] is not None]
    if len(dist) >= 30:
        ds = sorted(x["dist"] for x in dist)
        lo, hi = ds[len(ds) // 3], ds[2 * len(ds) // 3]
        bands = {"near": [x for x in dist if x["dist"] <= lo], "mid": [x for x in dist if lo < x["dist"] <= hi],
                 "far": [x for x in dist if x["dist"] > hi]}
        overall = sum(1 for x in dist if x["hit"]) / len(dist)
        rates = {k: (sum(1 for x in v if x["hit"]) / len(v) if v else None) for k, v in bands.items()}
        for k, r in rates.items():
            if r is not None and len(bands[k]) >= 10 and overall - r >= 0.12:
                out.append({"kind": "distance", "title": f"{k.capitalize()} targets cost you hits",
                            "detail": f"You hit {r * 100:.0f}% of {k} targets against {overall * 100:.0f}% overall.",
                            "drill_id": "long_range" if k == "far" else "grid_burst",
                            "severity": min(1.0, (overall - r) / 0.3), "value": r})
    if shoot:
        acc = [s["footer"].get("accuracy") for s in shoot if s["footer"].get("accuracy") is not None]
        if acc and sum(acc) / len(acc) < 0.55:
            out.append({"kind": "accuracy", "title": "Accuracy is below 55%",
                        "detail": f"Your last {len(acc)} shooting sessions average {sum(acc) / len(acc) * 100:.0f}%. "
                                  "Slow down a little: a clean hit scores more than a fast miss.",
                        "drill_id": "six_pack", "severity": 0.6, "value": sum(acc) / len(acc)})
    rated = rules.skill_ratings(sessions)
    if rated:
        low = min(rated, key=rated.get)
        if rated[low] < 65:
            first = next((d for d in drillmod.load_all().values() if d["skill_tag"] == low), None)
            out.append({"kind": "skill", "title": f"{low.capitalize()} is your weakest skill",
                        "detail": f"Rated {rated[low]:.0f} out of 100. One {low} drill a day is the quickest way to lift it.",
                        "drill_id": first["drill_id"] if first else None,
                        "severity": min(1.0, (65 - rated[low]) / 40.0), "value": rated[low]})
    out.sort(key=lambda f: -f["severity"])
    return out[:4]


def _opposite(name):
    swap = {"high": "low", "low": "high", "left": "right", "right": "left"}
    return "-".join(swap[p] for p in name.split("-"))


# ------------------------------------------------------------------ A3 forecast, A8 plateau
def progress_forecast(sessions, horizon=10):
    """Linear trend of session ratings, projected `horizon` sessions ahead with a rough 80% band."""
    r = _ratings_series(sessions)
    if len(r) < 5:
        return None
    n = len(r)
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(r) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, r)) / sxx if sxx else 0.0
    icpt = my - slope * mx
    resid = [y - (icpt + slope * x) for x, y in zip(xs, r)]
    sd = math.sqrt(sum(e * e for e in resid) / max(1, n - 2))
    now = sum(r[-3:]) / len(r[-3:])
    proj = icpt + slope * (n - 1 + horizon)
    band = 1.28 * sd * math.sqrt(1 + 1.0 / n + (n - 1 + horizon - mx) ** 2 / sxx) if sxx else 1.28 * sd
    clamp = lambda v: max(0.0, min(100.0, v))
    return {"n": n, "now": clamp(now), "projected": clamp(proj), "low": clamp(proj - band), "high": clamp(proj + band),
            "slope": slope, "horizon": horizon, "series": r[-30:], "sd": sd}


def plateau(sessions, window=6):
    """{'state': 'rising'|'plateau'|'declining'|'unknown', 'slope', 'advice'} from the last `window` ratings."""
    r = _ratings_series(sessions)[-window:]
    if len(r) < window:
        return {"state": "unknown", "slope": 0.0, "advice": "Play a few more sessions to see your trend."}
    n = len(r)
    mx, my = (n - 1) / 2, sum(r) / n
    slope = sum((i - mx) * (y - my) for i, y in enumerate(r)) / sum((i - mx) ** 2 for i in range(n))
    sd = math.sqrt(sum((y - my) ** 2 for y in r) / n)
    if slope > 1.0:
        return {"state": "rising", "slope": slope, "advice": "You are improving. Keep your current routine."}
    if slope < -1.0:
        return {"state": "declining", "slope": slope,
                "advice": "Ratings are dropping. Take a break or step the difficulty down one level."}
    if sd < 6.0:
        return {"state": "plateau", "slope": slope,
                "advice": "Progress has stalled. Try the next difficulty level or a drill you play less often."}
    return {"state": "plateau", "slope": slope, "advice": "Results are bouncing around. Aim for steady, clean sessions."}


# ------------------------------------------------------------------ A6 fatigue
def fatigue(sessions, max_sessions=6):
    """Compare kills in the first and last third of long sessions. {'ratio', 'n', 'tired': bool}."""
    ratios = []
    for s in _shooting(sessions)[-max_sessions:]:
        dur = (s["footer"].get("duration_s") or 0) * 1000.0
        if dur < 30000:
            continue
        hits = [x["t"] for x in read_shots(s["path"]) if x["hit"]]
        a = sum(1 for t in hits if t < dur / 3)
        b = sum(1 for t in hits if t >= 2 * dur / 3)
        if a >= 5:
            ratios.append(b / a)
    if len(ratios) < 3:
        return {"ratio": None, "n": len(ratios), "tired": False}
    ratio = sum(ratios) / len(ratios)
    return {"ratio": ratio, "n": len(ratios), "tired": ratio < 0.8}


# ------------------------------------------------------------------ A2 / A9 plan
def _drill_for(drills, skill, avoid=()):
    cands = [d for d in drills.values() if d["skill_tag"] == skill and d["drill_id"] not in avoid]
    return cands[0] if cands else None


def daily_plan(coach, sessions, drills, ratings, played_counts=None):
    """Three steps: warm-up, weakest skill, second weakest skill. Presets come from the coach."""
    order = sorted(SKILLS, key=lambda k: ratings.get(k, -1.0))  # unplayed skills (-1) come first
    strong = order[-1]
    plan, used = [], set()
    counts = played_counts or defaultdict(int)
    for s in sessions:
        counts[s["meta"].get("drill_id")] += 1

    def pick(skill, role, reason):
        pool = [d for d in drills.values() if d["skill_tag"] == skill and d["drill_id"] not in used]
        if not pool:
            return
        pool.sort(key=lambda d: counts.get(d["drill_id"], 0))  # least played first keeps the plan fresh
        d = pool[0]
        used.add(d["drill_id"])
        try:
            preset = coach.preset_for(sessions, drills, d["drill_id"])[0]
        except Exception:  # rules or model trouble must not break the plan
            preset = None
        plan.append({"drill_id": d["drill_id"], "name": d["name"], "skill": skill, "role": role, "reason": reason,
                     "preset": preset or "P3", "minutes": max(1, round(d["options"]["duration_s"] / 60.0))})
    pick(strong, "Warm-up", f"Your strongest skill ({strong}).")
    weak = order[0]
    pick(weak, "Focus", f"Your weakest skill ({weak})." if weak in ratings else f"You have not played {weak} yet.")
    if len(order) > 1:
        pick(order[1], "Support", f"Next on your list ({order[1]}).")
    return plan


# ------------------------------------------------------------------ A12 tips
def build_tips(sessions, ratings, weak, plat, tired, forecast):
    tips = []
    if not sessions:
        return ["Play a few drills and the coach will start giving you tips."]
    for f in [w for w in weak if w["kind"] != "skill"][:2]:
        tips.append(f["detail"])
    if tired.get("tired"):
        tips.append(f"You score about {(1 - tired['ratio']) * 100:.0f}% fewer kills late in a session. "
                    "Shorter, sharper sessions may suit you.")
    if plat["state"] in ("plateau", "declining"):
        tips.append(plat["advice"])
    if forecast and forecast["slope"] > 0.3:
        tips.append(f"At this pace you could reach about {forecast['projected']:.0f} in {forecast['horizon']} sessions.")
    if ratings:
        low = min(ratings, key=ratings.get)
        tips.append(f"Your lowest skill is {low} ({ratings[low]:.0f}). One {low} drill a day helps most.")
    return tips[:5] or ["Keep playing. Consistent sessions make the coach's advice more accurate."]


# ------------------------------------------------------------------ A5 what the model looks at
def explain_tier(coach, sessions, top=6):
    """Which stats the skill model leans on, and which way each one pushes YOUR latest session.
    Uses the trained model; returns None in rules mode. The push is a what-if: replace one stat with the
    typical (median) value and see how the model's confidence in your tier changes."""
    if getattr(coach, "mode", "rules") != "model":
        return None
    try:
        from .features import extract_features
        from .modelio import NUMERIC, SKILLS as MODEL_SKILLS
        names = list(NUMERIC) + [f"skill is {k}" for k in MODEL_SKILLS]
        last = [s for s in sessions if s.get("footer")][-1:]
        if not last:
            return None
        row = extract_features(last[0]["path"], last[0]["meta"], last[0]["footer"])
        X = coach._vectorize([row])
        pipe = coach.tier_model
        classes = list(pipe.classes_)
        base = pipe.predict_proba(X)[0]
        k = int(base.argmax())
        imp = pipe.named_steps["rf"].feature_importances_
        stats = pipe.named_steps["imp"].statistics_
        # the imputer drops columns that were empty in training, so map importances back to FEATURES
        keep = [i for i, v in enumerate(stats) if v == v]
        order = sorted(range(len(imp)), key=lambda j: -imp[j])[:top]
        rows = []
        for j in order:
            i = keep[j]
            X2 = X.copy()
            X2[0][i] = stats[i]
            push = float(base[k] - pipe.predict_proba(X2)[0][k])
            val = X[0][i]
            rows.append({"feature": names[i], "importance": float(imp[j]),
                         "value": None if val != val else float(val), "push": push})
        return {"tier": str(classes[k]), "confidence": float(base[k]), "rows": rows, "session": last[0]["meta"].get("drill_id")}
    except Exception:  # an odd model file must never break the screen
        return None


# ------------------------------------------------------------------ G8 badges
def achievements(sessions, player):
    fs = [s for s in sessions if s.get("footer")]
    n = len(fs)
    skills_played = {s["meta"].get("skill_tag") for s in fs}
    best_acc = max([s["footer"].get("accuracy") or 0 for s in fs if (s["footer"].get("shots") or 0) >= 20] or [0])
    best_streak = max([s["footer"].get("best_streak") or 0 for s in fs] or [0])
    days = len({s["meta"].get("date_utc", "")[:10] for s in fs})
    p5 = sum(1 for s in fs if s["meta"].get("preset_id") == "P5")
    streak = (player or {}).get("day_streak", 0)
    drills_played = len({s["meta"].get("drill_id") for s in fs})
    spec = [
        ("first", "First steps", "Finish your first drill", n >= 1, min(1.0, n / 1)),
        ("ten", "Getting serious", "Finish 10 drills", n >= 10, min(1.0, n / 10)),
        ("fifty", "Regular", "Finish 50 drills", n >= 50, min(1.0, n / 50)),
        ("sharp", "Sharpshooter", "90% accuracy in a drill (20+ shots)", best_acc >= 0.9, min(1.0, best_acc / 0.9)),
        ("combo", "Combo king", "A streak of 20 hits", best_streak >= 20, min(1.0, best_streak / 20)),
        ("round", "All rounder", "Play all four skills", len(skills_played) >= 4, min(1.0, len(skills_played) / 4)),
        ("explorer", "Explorer", "Try 10 different drills", drills_played >= 10, min(1.0, drills_played / 10)),
        ("streak3", "On a roll", "Play 3 days in a row", streak >= 3, min(1.0, streak / 3)),
        ("streak7", "Seven days", "Play 7 days in a row", streak >= 7, min(1.0, streak / 7)),
        ("days5", "Dedicated", "Play on 5 different days", days >= 5, min(1.0, days / 5)),
        ("elite", "Top level", "Finish 3 drills on P5", p5 >= 3, min(1.0, p5 / 3)),
        ("pro", "Rated 80", "Reach an overall rating of 80",
         (rules.overall(rules.skill_ratings(sessions)) or 0) >= 80,
         min(1.0, (rules.overall(rules.skill_ratings(sessions)) or 0) / 80)),
    ]
    return [{"id": i, "name": n_, "desc": d, "unlocked": u, "progress": p} for i, n_, d, u, p in spec]


def _plan_with_forecast(ai, sessions, plan):
    """Adds the model's expected result to each plan step (key 'expected': {'pred', 'band'}) when the model is loaded."""
    for p in plan:
        p["expected"] = ai_models.forecast_next(ai, sessions, p["skill"], p["preset"])
    return plan


# ------------------------------------------------------------------ one call for the screens
def build_all(coach, sessions, drills, player=None, ai=None):
    ratings = rules.skill_ratings(sessions)
    earlier = rules.skill_ratings(sessions[:-5]) if len(sessions) > 5 else {}
    weak = weak_spots(sessions)
    plat = plateau(sessions)
    tired = fatigue(sessions)
    fc = progress_forecast(sessions)
    return {"ratings": ratings, "earlier": earlier, "overall": rules.overall(ratings), "weak": weak, "plateau": plat,
            "fatigue": tired, "forecast": fc, "plan": _plan_with_forecast(ai, sessions, daily_plan(coach, sessions, drills, ratings)),
            "style": ai_models.aim_style(ai, sessions), "ai_summary": ai.summary() if ai is not None else "AI lab models: off",
            "tips": build_tips(sessions, ratings, weak, plat, tired, fc), "badges": achievements(sessions, player),
            "explain": explain_tier(coach, sessions), "n_sessions": len(sessions)}
