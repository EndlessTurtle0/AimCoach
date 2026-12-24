"""The Phase 2 runtime coach (plan.md section 6.4, operator spec for suggestions).

Loads the trained models with the game and turns session evidence into four
suggestions:

1. which drill to practise next  - the weakest skill family (model-rated),
2. one preset step up            - when a drill is comfortably handled,
3. one preset step down          - when a session went badly,
4. sensitivity / DPI nudges      - from overshoot/undershoot evidence in the logs.

When the model files are missing or fail to load, everything falls back to the
Phase 1 rules ladder and the game keeps working (plan rule: never block the game).
Mid-drill, during a pause, a short hint comes from the live session state - the
models only run between sessions, never inside the aim loop.
"""
import json
import os
import warnings

from . import paths, rules, sensitivity
from .history import list_sessions

# err_speed_corr is missing for constant-speed drills; the imputer inside the saved
# pipeline drops it and warns on every predict. The column stays for real data.
warnings.filterwarnings("ignore", message="Skipping features without any observed values")

SKILL_ORDER = ("accuracy", "reaction", "tracking", "strafing")
TIER_RANK = {"beginner": 0, "intermediate": 1, "experienced": 2}


class Coach:
    def __init__(self, models_dir=None):
        self.tier_model = None
        self.improve_acc = None
        self.improve_rt = None
        self.features = None
        self.eval = {}
        self.mode = "rules"
        self._tier_cache = {}  # (player_id, n_sessions) -> {skill: tier}
        self.load(models_dir)

    # ------------------------------------------------------------- model loading
    def load(self, models_dir=None):
        """Load joblib models. Missing or broken files are fine: rules mode."""
        d = models_dir or os.path.join(paths.app_dir(), "models")
        try:
            import joblib
            from .modelio import FEATURES, vectorize
            with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
            if meta.get("features") != FEATURES:
                self.mode = "rules"  # a stale model for an old format must not load
                return
            self.tier_model = joblib.load(os.path.join(d, "tier_rf.joblib"))
            for name in ("improve_acc", "improve_rt"):
                p = os.path.join(d, f"{name}.joblib")
                if os.path.exists(p):
                    setattr(self, name, joblib.load(p))
            self.features = FEATURES
            self._vectorize = vectorize
            self.eval = meta.get("eval", {})
            self.mode = "model"
        except Exception as e:  # any broken/incompatible pickle (e.g. sklearn version mismatch) -> rules, never crash
            self.load_error = f"{type(e).__name__}: {str(e)[:160]}"
            self.tier_model = self.improve_acc = self.improve_rt = None
            self.mode = "rules"

    # ------------------------------------------------------------- tier prediction
    def tier_for_rows(self, rows):
        """Majority model tier over feature rows, or None in rules mode."""
        if self.mode != "model" or not rows:
            return None
        from collections import Counter
        preds = [str(v) for v in self.tier_model.predict(self._vectorize(rows))]
        return Counter(preds).most_common(1)[0][0]

    def _family_rows(self, sessions, skill, per_family=3):
        """Feature rows for a family's most recent sessions, read from their logs."""
        from .features import extract_features
        mine = [s for s in sessions if s["meta"].get("skill_tag") == skill and s["footer"]][-per_family:]
        rows = []
        for s in mine:
            try:
                rows.append(extract_features(s["path"], s["meta"], s["footer"]))
            except (OSError, ValueError):
                continue
        return rows

    def family_tiers(self, sessions):
        """{skill: model tier} for families with sessions; cached per player+session count."""
        key = (id(sessions), len(sessions))
        pid = sessions[0]["meta"].get("player_id") if sessions else None
        key = (pid, len(sessions))
        if key in self._tier_cache:
            return self._tier_cache[key]
        out = {}
        for skill in SKILL_ORDER:
            t = self.tier_for_rows(self._family_rows(sessions, skill))
            if t is not None:
                out[skill] = t
        self._tier_cache[key] = out
        return out

    # ------------------------------------------------------------- 1: drill to practise
    def recommend_drill(self, sessions, drills):
        """(drill_id, preset, why): the weakest family, least-played drill in it."""
        if not sessions:
            return "grid_burst", "P2", "Warm up with the classic. The coach learns from your first sessions."
        ratings = rules.skill_ratings(sessions)
        tiers = self.family_tiers(sessions) if self.mode == "model" else {}
        weakest, why = None, None
        for skill in SKILL_ORDER:
            r = ratings.get(skill, -1)  # an untried family counts as weakest
            if weakest is None or r < weakest[1]:
                weakest = (skill, r)
        # the model may disagree with the crude rule rating: within a small band, trust it
        band = 8.0
        for skill, r in sorted(ratings.items(), key=lambda kv: kv[1]):
            if tiers.get(skill) and TIER_RANK[tiers[skill]] < TIER_RANK.get(
                    tiers.get(weakest[0]), 2) and r <= weakest[1] + band:
                weakest = (skill, r)
                break
        skill = weakest[0]
        plays = {}
        for s in sessions:
            plays[s["meta"]["drill_id"]] = plays.get(s["meta"]["drill_id"], 0) + 1
        pool = [d for d in drills.values() if d["skill_tag"] == skill]
        pick = min(pool, key=lambda d: (plays.get(d["drill_id"], 0), d["order"]))
        if weakest[1] < 0:
            why = f"You have not tried {skill} yet."
        elif tiers.get(skill):
            why = f"Model reads your {skill} as {tiers[skill]} - the weakest area."
        else:
            why = f"Your {skill} is your lowest area."
        return pick["drill_id"], self.preset_for(sessions, drills, pick["drill_id"])[0], why

    # ------------------------------------------------------------- 2+3: preset step
    def preset_for(self, sessions, drills, drill_id):
        """(preset, why): +1 when comfortable, -1 when struggling, else stay (rules ladder,
        started from the model tier when the drill is new)."""
        tag = drills[drill_id]["skill_tag"] if drill_id in drills else None
        mine = [s for s in sessions if s["meta"].get("drill_id") == drill_id]
        if not mine:
            tiers = self.family_tiers(sessions) if self.mode == "model" else {}
            t = TIER_RANK.get(tiers.get(tag, "intermediate"), 1)
            return ("P3" if t >= 1 else "P2"), "Starting preset from your level."
        s = mine[-1]
        nxt = rules.recommend_preset(s["meta"]["skill_tag"], s["footer"], s["meta"]["preset_id"])
        if nxt > s["meta"]["preset_id"]:
            return nxt, "Comfortable last time - one step harder."
        if nxt < s["meta"]["preset_id"]:
            return nxt, "Struggled last time - one step easier."
        return nxt, "Keeping the current difficulty."

    # ------------------------------------------------------------- results feedback
    def feedback_after(self, log_path, meta, footer):
        """Post-session text for the results screen: model tier, preset step, improvement.
        meta=None -> the header is read from the log itself (full dpi/sensitivity context)."""
        out = {"tier": rules.tier_from_rating(rules.session_rating(meta["skill_tag"], footer, meta["preset_id"])),
               "tier_source": "rules", "step": None, "why": None, "forecast": None}
        row = None
        if self.mode == "model":
            from .features import extract_features
            try:
                row = extract_features(log_path, None, footer)
            except (OSError, ValueError):
                row = None
            if row is not None:
                t = self.tier_for_rows([row])
                if t is not None:
                    out["tier"], out["tier_source"] = t, "model"
        nxt = rules.recommend_preset(meta["skill_tag"], footer, meta["preset_id"])
        out["step"], out["why"] = nxt, (
            "step up" if nxt > meta["preset_id"] else "step down" if nxt < meta["preset_id"] else "stay")
        if row is not None and self.improve_acc is not None and self.mode == "model":
            try:
                pred = float(self.improve_acc.predict(self._vectorize([row]))[0])
                out["forecast"] = max(0.0, min(1.0, pred))
            except (ValueError, TypeError):
                pass
        return out

    # ------------------------------------------------------------- 4: sensitivity / DPI
    def sensitivity_advice(self, files, dpi, sens):
        """Evidence-based suggestion, plus eDPI-equivalent DPI/sensitivity pairs."""
        rate, n = sensitivity.analyze_overshoot(files)
        out = sensitivity.suggest(dpi, sens, rate, n)
        out["equivalents"] = {}
        if out.get("suggestion"):
            edpi_new = out["suggestion"]["edpi"]
            for d in (400, 800, 1600):
                if d != dpi:
                    out["equivalents"][d] = round(edpi_new / d, 2)
        return out

    # ------------------------------------------------------------- mid-drill (pause)
    def live_hint(self, session):
        """A short hint from the LIVE session state, shown on the pause overlay."""
        s = session
        if s is None or s.phase != "running":
            return None
        if not s.can_shoot:  # tracking drill
            if s.track_alive_s > 5.0 and s.track_alive_s > 0:
                ratio = s.track_on_s / s.track_alive_s
                if ratio < 0.35:
                    return "You keep losing the target. Follow slightly behind where it turns."
            return None
        if s.shots >= 12 and s.accuracy is not None:
            if s.accuracy < 0.35:
                return "Many misses. Stop the crosshair ON the target, then click - slow is smooth."
            if s.accuracy > 0.9 and s.kills >= 15:
                return "Feeling easy? The coach will suggest one step harder after this session."
        if s.timeouts >= 4 and s.timeouts > s.kills:
            return "Targets keep timing out. Try one preset easier for this drill."
        return None
