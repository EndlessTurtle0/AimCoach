"""The feature contract between training (tools/train_models.py) and the game's runtime
recommender (aim_coach/recommender.py). One module defines the column order and the
vectorizer, so the game replays exactly what the models were trained on.

Rows are plain dicts (the CSV row, or the dict from features.extract_features).
Missing values stay NaN; the imputer inside the saved pipelines handles them.
No pandas: the game must run without it.
"""
import numpy as np

SKILLS = ["accuracy", "reaction", "tracking", "strafing"]
TIERS = ["beginner", "intermediate", "experienced"]

NUMERIC = [
    "dpi", "sensitivity", "edpi", "cm_360",
    "accuracy", "kills_per_second", "mean_reaction_ms", "best_streak",
    "tracking_time_on_target_pct", "mean_angular_error_deg", "mean_shot_error_deg",
    "n_targets", "reach_rate", "time_to_target_ms", "target_kill_rate",
    "mean_target_speed_mps", "max_target_speed_mps",
    "overshoot_rate", "n_overshoot_targets", "err_speed_corr", "n_speed_targets",
    "avg_fps", "p99_frame_ms",
]
CATEGORICAL = ["skill_tag"]
FEATURES = NUMERIC + CATEGORICAL  # column order meta.json records


def _num(v):
    if v is None or v == "":
        return np.nan
    try:
        f = float(v)
    except (TypeError, ValueError):
        return np.nan
    return f if np.isfinite(f) else np.nan


def vectorize(rows):
    """List of feature dicts -> 2D float array [numeric..., one-hot(skill_tag)]."""
    out = np.empty((len(rows), len(NUMERIC) + len(SKILLS)), dtype=float)
    for i, row in enumerate(rows):
        for j, k in enumerate(NUMERIC):
            out[i, j] = _num(row.get(k))
        tag = row.get("skill_tag")
        for j, s in enumerate(SKILLS):
            out[i, len(NUMERIC) + j] = 1.0 if tag == s else 0.0
    return out
