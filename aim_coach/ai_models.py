"""Models trained by the Colab notebook (AimCoach_AI_Training_v2.ipynb), loaded from  models/ai_lab/ .

Why a separate folder: the notebook also writes a `tier_rf.joblib`, but with different input columns than the game's own
`models/tier_rf.joblib`. Keeping the notebook files in `models/ai_lab/` means the two never overwrite each other.

Used by the game (everything is optional; a missing or broken file just switches that feature back to its rules):
  sens_advisor    -> Sensitivity AI screen: how far the current setting is from the player's natural speed
  forecast_acc    -> Insights: expected result of each drill in today's plan
  style_clusters  -> Insights: the player's aim style (with style_scaler)

The notebook rebuilds every input from the same session logs the game writes. The functions below copy that code
exactly, so a model sees the same numbers in the game that it saw in training.
"""
import json
import math
import os

import numpy as np

from . import paths

WANTED = ("sens_advisor", "forecast_acc", "style_clusters", "style_scaler")
STYLE_FEATS = ("acc", "kps", "tot", "rt")
_SIGNAL_CACHE = {}


# ---------------------------------------------------------------------------------------------- loading
class AIModels:
    def __init__(self, folder=None):
        self.folder = folder or os.path.join(paths.app_dir(), "models", "ai_lab")
        self.models, self.meta, self.errors = {}, {}, {}
        self.load()

    def load(self):
        self.models, self.meta, self.errors = {}, {}, {}
        if not os.path.isdir(self.folder):
            return
        try:
            import joblib
        except ImportError:
            self.errors["all"] = "joblib is not installed"
            return
        import warnings
        for name in WANTED:
            p = os.path.join(self.folder, f"{name}.joblib")
            if not os.path.exists(p):
                continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")      # version notes from scikit-learn are not errors
                    model = joblib.load(p)
                meta = {}
                mp = os.path.join(self.folder, f"{name}.json")
                if os.path.exists(mp):
                    with open(mp, encoding="utf-8") as f:
                        meta = json.load(f)
                n_in = getattr(model, "n_features_in_", None)
                if meta.get("inputs") and n_in is not None and len(meta["inputs"]) != n_in:
                    raise ValueError(f"model expects {n_in} inputs but its json lists {len(meta['inputs'])}")
                self.models[name], self.meta[name] = model, meta
            except Exception as e:                         # any broken file only disables that one feature
                self.errors[name] = f"{type(e).__name__}: {str(e)[:120]}"

    def has(self, *names):
        return all(n in self.models for n in names)

    @property
    def signature(self):
        return tuple(sorted(self.models))

    def summary(self):
        if self.models:
            txt = "AI lab models loaded: " + ", ".join(n for n in self.models if n != "style_scaler")
        elif os.path.isdir(self.folder):
            txt = "AI lab models: none could be loaded"
        else:
            txt = "AI lab models: none found (put them in models/ai_lab)"
        return txt + (f"  ({len(self.errors)} failed)" if self.errors else "")

    # ------------------------------------------------------------------------------------------ prediction
    def _vector(self, name, numeric, cats):
        """One input row in the exact column order the model was trained with (one-hot columns look like skill_tag_accuracy)."""
        row = []
        for col in self.meta[name]["inputs"]:
            if col in numeric:
                v = numeric[col]
                row.append(np.nan if v is None else float(v))
            else:
                row.append(1.0 if any(col == f"{c}_{v}" for c, v in cats.items()) else 0.0)
        return np.array([row], dtype=float)

    def predict(self, name, numeric, cats):
        return float(self.models[name].predict(self._vector(name, numeric, cats))[0])


# ---------------------------------------------------------------------------------------------- log features (copied from the notebook)
def _flips(samples):
    """Sign flips of the aim error, counted per axis with separate sign memory (same as the notebook)."""
    yaw_f = pitch_f = 0
    py = pp = None
    for ev in samples:
        ye, pe = ev.get("yaw_err_deg"), ev.get("pitch_err_deg")
        if ye is not None and abs(ye) > 0.5:
            s = 1 if ye > 0 else -1
            if py is not None and s != py:
                yaw_f += 1
            py = s
        if pe is not None and abs(pe) > 0.5:
            s = 1 if pe > 0 else -1
            if pp is not None and s != pp:
                pitch_f += 1
            pp = s
    return yaw_f, pitch_f


def _first_on_target_ms(samples, spawn_t):
    if spawn_t is None:
        return None
    for ev in samples:
        if ev.get("angular_error_deg") is not None and ev["angular_error_deg"] <= 2.0:
            return float(ev.get("t", 0)) - float(spawn_t)
    return None


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return float(sum(xs) / len(xs)) if xs else None


def session_signals(path):
    """Per-session signals the sensitivity model reads:
    {overshoot_rate, undershoot_rate, mean_corrections, mean_ttt_ms, n_targets}, or None for an unreadable log."""
    try:
        key = (path, os.path.getsize(path))
    except OSError:
        return None
    if key in _SIGNAL_CACHE:
        return _SIGNAL_CACHE[key]
    targets, samples, shots = {}, {}, {}
    try:
        with open(path, encoding="utf-8") as f:
            f.readline()
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                typ = ev.get("type")
                if typ == "target_spawn":
                    tid = ev["target_id"]
                    targets[tid] = {"spawn_t": ev.get("t"), "correct": ev.get("correct", True)}
                    samples[tid] = []
                elif typ == "aim_sample":
                    if ev.get("target_id") in samples:
                        samples[ev["target_id"]].append(ev)
                elif typ == "shot":
                    tid = ev.get("target_id") or ev.get("nearest_target_id")
                    if tid is not None:
                        shots.setdefault(tid, []).append(ev)
    except (OSError, KeyError):
        return None
    over, under, corr, ttt = [], [], [], []
    for tid, t in targets.items():
        if not t["correct"] or len(shots.get(tid, [])) == 0:    # the notebook only counts targets that were shot at
            continue
        yf, pf = _flips(samples.get(tid, []))
        over.append(yf)
        under.append(pf)
        corr.append(yf + pf)
        ttt.append(_first_on_target_ms(samples.get(tid, []), t["spawn_t"]))
    out = {"overshoot_rate": _mean(over), "undershoot_rate": _mean(under), "mean_corrections": _mean(corr),
           "mean_ttt_ms": _mean(ttt), "n_targets": len(over)}
    _SIGNAL_CACHE[key] = out
    return out


def perf_of(footer):
    """Accuracy, or time on target (0 to 1) for tracking drills: the notebook's `perf` column."""
    if footer is None:
        return None
    if footer.get("accuracy") is not None:
        return float(footer["accuracy"])
    t = footer.get("tracking_time_on_target_pct")
    return None if t is None else float(t) / 100.0


# ---------------------------------------------------------------------------------------------- sensitivity advisor
MIN_SESSION_TARGETS = 8
MIN_ADVISOR_SESSIONS = 3
MIN_ADVISOR_TARGETS = 20


def sensitivity_gap(ai, sessions, cm, tol=0.04, max_sessions=12):
    """Estimate gap = log(natural cm/360 / current cm/360) from recent flick sessions played at the CURRENT setting.
    gap > 0 means the setup is too fast for the player. Returns None when there is not enough data."""
    if ai is None or not ai.has("sens_advisor"):
        return None
    preds, weights = [], []
    for s in reversed(sessions):
        if len(preds) >= max_sessions:
            break
        m, f = s.get("meta", {}), s.get("footer")
        if not f or m.get("skill_tag") == "tracking" or not m.get("cm_360"):
            continue
        if abs(m["cm_360"] / cm - 1.0) > tol:
            continue
        perf = perf_of(f)
        sig = session_signals(s["path"])
        if perf is None or sig is None or sig["n_targets"] < MIN_SESSION_TARGETS:
            continue
        numeric = {"log_cm": math.log(m["cm_360"]), "overshoot_rate": sig["overshoot_rate"],
                   "undershoot_rate": sig["undershoot_rate"], "mean_corrections": sig["mean_corrections"],
                   "mean_ttt_ms": sig["mean_ttt_ms"], "perf": perf, "mean_shot_error_deg": f.get("mean_shot_error_deg"),
                   "mean_angular_error_deg": f.get("mean_angular_error_deg"), "n_targets": sig["n_targets"]}
        try:
            preds.append(ai.predict("sens_advisor", numeric, {"skill_tag": m.get("skill_tag"), "preset_id": m.get("preset_id")}))
        except Exception:
            return None
        weights.append(sig["n_targets"])
    if len(preds) < MIN_ADVISOR_SESSIONS or sum(weights) < MIN_ADVISOR_TARGETS:
        return None
    w = np.array(weights, dtype=float)
    p = np.array(preds)
    gap = float(np.average(p, weights=w))
    sd = float(math.sqrt(np.average((p - gap) ** 2, weights=w)))
    ex = ai.meta["sens_advisor"]
    return {"gap": gap, "sd": sd, "n_sessions": len(preds), "n_targets": int(w.sum()),
            "damping": float(ex.get("step_damping", 0.6)), "clip": float(ex.get("step_clip", 0.2))}


# ---------------------------------------------------------------------------------------------- forecast
def forecast_next(ai, sessions, next_skill, next_preset):
    """Expected result (accuracy, or time on target for tracking drills) of the next session, with the model's 90% band."""
    if ai is None or not ai.has("forecast_acc"):
        return None
    seq = [(perf_of(s["footer"]), s) for s in sessions if s.get("footer")]
    seq = [(p, s) for p, s in seq if p is not None]
    if not seq:
        return None
    last_p, last = seq[-1]
    perfs = [p for p, _ in seq]
    numeric = {"prev_accuracy": last_p, "prev_score": last["footer"].get("score"), "n_sessions_so_far": len(seq),
               "mean_acc_so_far": float(sum(perfs) / len(perfs))}
    if numeric["prev_score"] is None:
        return None
    cats = {"skill_tag": last["meta"].get("skill_tag"), "next_skill_tag": next_skill, "next_preset_id": next_preset}
    try:
        pred = max(0.0, min(1.0, ai.predict("forecast_acc", numeric, cats)))
    except Exception:
        return None
    return {"pred": pred, "band": float(ai.meta["forecast_acc"].get("band_90", 0.25))}


# ---------------------------------------------------------------------------------------------- style
def aim_style(ai, sessions):
    """Aim style of the player from the notebook's 3 clusters. Cluster names come from what each centre looks like."""
    if ai is None or not ai.has("style_clusters", "style_scaler"):
        return None
    done = [s for s in sessions if s.get("footer")]
    if len(done) < 5:
        return None
    perf = [perf_of(s["footer"]) for s in done]
    kps = [s["footer"].get("kills_per_second") for s in done]
    tot = [s["footer"].get("tracking_time_on_target_pct") for s in done]
    rt = [s["footer"].get("mean_reaction_ms") for s in done]
    scaler = ai.models["style_scaler"]
    vals = []
    for i, xs in enumerate((perf, kps, tot, rt)):
        m = _mean(xs)
        vals.append(scaler.mean_[i] if m is None else m)       # never played that skill: use the population average
    try:
        z = scaler.transform(np.array([vals]))
        km = ai.models["style_clusters"]
        cid = int(km.predict(z)[0])
        names = _cluster_names(km.cluster_centers_)
    except Exception:
        return None
    name, desc = names[cid]
    return {"cluster": cid, "name": name, "desc": desc, "values": dict(zip(STYLE_FEATS, vals))}


def _cluster_names(centers):
    """centers are in standardised units, columns = acc, kps, tot, rt. Names: Tracker, Fast flicker, Precise."""
    c = np.asarray(centers, dtype=float)
    left, names = list(range(len(c))), {}
    t = max(left, key=lambda i: c[i][2])                      # strongest time on target
    names[t] = ("Tracker", "Strongest at smooth tracking and holding the crosshair on a moving target.")
    left.remove(t)
    if left:
        f = max(left, key=lambda i: c[i][1] - c[i][3])        # most kills per second with the quickest reactions
        names[f] = ("Fast flicker", "Quick and aggressive: high kill rate and fast reactions.")
        left.remove(f)
    for i in left:
        names[i] = ("Precise shooter", "Careful and accurate: high accuracy, a steadier pace.")
    return names
