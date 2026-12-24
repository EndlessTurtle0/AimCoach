"""Rule-based skill rating and difficulty suggestion (Phase 1 placeholder, Phase 2 baseline).

These are plain, explainable rules. In Phase 2 the trained models are compared against them.
Ratings run 0 to 100 and account for the difficulty preset played.
"""
from .drills import PRESETS

TIERS = ("beginner", "intermediate", "experienced")


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def raw_score01(skill, f):
    """0..1 performance for one session, before the preset weighting."""
    acc = f.get("accuracy") or 0.0
    kps = f.get("kills_per_second") or 0.0
    if skill == "accuracy":
        return 0.7 * acc + 0.3 * _clamp(kps / 1.5)
    if skill == "reaction":
        rt = f.get("mean_reaction_ms")
        speed = _clamp((900.0 - rt) / (900.0 - 250.0)) if rt else 0.0
        return 0.5 * speed + 0.5 * acc
    if skill == "tracking":
        return _clamp((f.get("tracking_time_on_target_pct") or 0.0) / 100.0)
    if skill == "strafing":
        return 0.6 * acc + 0.4 * _clamp(kps / 1.0)
    return 0.0


def session_rating(skill, footer, preset_id):
    """Rating 0..100. The same performance on a harder preset earns a higher rating."""
    i = PRESETS.index(preset_id) if preset_id in PRESETS else 2
    weight = 0.70 + 0.075 * i  # P1 0.70 ... P5 1.00
    return round(100.0 * _clamp(raw_score01(skill, footer) / 0.95 * weight), 1) if footer else 0.0


def tier_from_rating(rating):
    return TIERS[0] if rating < 35 else TIERS[1] if rating < 65 else TIERS[2]


def recommend_preset(skill, footer, current):
    """Rules ladder: step up after a strong session, down after a weak one, otherwise stay."""
    i = PRESETS.index(current) if current in PRESETS else 2
    s = raw_score01(skill, footer) if footer else 0.5
    if s >= 0.80:
        i += 1
    elif s < 0.45:
        i -= 1
    return PRESETS[max(0, min(len(PRESETS) - 1, i))]


def skill_ratings(sessions, last_n=5):
    """{skill: mean rating over the player's last N sessions of that skill} (skills never played are omitted)."""
    out = {}
    for skill in ("accuracy", "reaction", "tracking", "strafing"):
        r = [session_rating(s["meta"]["skill_tag"], s["footer"], s["meta"]["preset_id"])
             for s in sessions if s["meta"].get("skill_tag") == skill and s["footer"]]
        if r:
            r = r[-last_n:]
            out[skill] = round(sum(r) / len(r), 1)
    return out


def overall(ratings):
    return round(sum(ratings.values()) / len(ratings), 1) if ratings else None
