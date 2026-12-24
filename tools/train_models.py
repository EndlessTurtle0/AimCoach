"""Train the Phase 2 models on a sessions.csv dataset (plan.md sections 6.2 and 6.3).

    python tools/train_models.py [data/dataset/sessions.csv] [--out models]

Trains, evaluates honestly, then writes to the output folder:
  tier_rf.joblib      imputer + RandomForestClassifier: session features -> skill tier
  improve_acc.joblib  imputer + RandomForestRegressor: early-session features -> later accuracy
  improve_rt.joblib   imputer + Ridge: early-session features -> later reaction ms
  meta.json           feature order and eval numbers, so the game loads what was trained
  eval_report.txt     leave-one-player-out results against the baselines

Evaluation follows the plan: whole held-out PLAYERS, never just held-out sessions.
Baselines: the Phase 1 rules ladder for the tier, persistence ("same as last
session") for improvement. Reported honestly even when a model barely wins.
The feature transform lives in aim_coach/modelio.py so the game replays exactly
what was trained.
"""
import argparse
import csv
import json
import os
import sys
import warnings

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import confusion_matrix, mean_absolute_error
from sklearn.pipeline import Pipeline

# err_speed_corr is all-missing in the constant-speed corpus; the imputer drops it and
# warns per fold. The column stays in the contract for real data (speed-shift drills).
warnings.filterwarnings("ignore", message="Skipping features without any observed values")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from aim_coach.modelio import FEATURES, NUMERIC, SKILLS, TIERS, vectorize  # noqa: E402


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return np.nan


def load_csv(path):
    """(feature rows, labels, player_ids, drill_ids, raw meta). Drops rows with no label."""
    raw = list(csv.DictReader(open(path, encoding="utf-8")))
    rows, labels, players, drills, meta = [], [], [], [], []
    for r in raw:
        if not r.get("label"):
            continue
        rows.append({k: _f(r[k]) for k in NUMERIC} | {"skill_tag": r["skill_tag"]})
        labels.append(r["label"])
        players.append(r["player_id"])
        drills.append(r["drill_id"])
        meta.append(r)
    return rows, np.array(labels), np.array(players), np.array(drills), meta


def _tier_pipe():
    return Pipeline([("imp", SimpleImputer(strategy="median")),
                     ("rf", RandomForestClassifier(n_estimators=200, min_samples_leaf=2,
                                                   random_state=0, n_jobs=-1))])


def _reg_pipe(model):
    return Pipeline([("imp", SimpleImputer(strategy="median")), ("m", model)])


def train_tier(rows, y, players):
    """Leave-one-player-out: session accuracy, player accuracy, confusion, per-row predictions."""
    players_u = sorted(set(players))
    V = vectorize(rows)
    pred = np.empty(len(y), dtype=object)
    for p in players_u:
        te = players == p
        tr = ~te
        pipe = _tier_pipe()
        pipe.fit(V[tr], y[tr])
        pred[te] = pipe.predict(V[te])
    sess_acc = float((pred == y).mean())
    p_pred, p_true = [], []
    for p in players_u:
        m = players == p
        vals, counts = np.unique(pred[m], return_counts=True)
        p_pred.append(vals[counts.argmax()])
        p_true.append(max(set(y[m]), key=list(y[m]).count))
    p_pred, p_true = np.array(p_pred), np.array(p_true)
    conf = confusion_matrix(p_true, p_pred, labels=TIERS)
    return sess_acc, float((p_pred == p_true).mean()), conf, pred


def build_improvement_pairs(meta):
    """Per (player, drill): early features (session_index 0-2, mean) -> later accuracy
    and reaction (session_index 4+, mean)."""
    by = {}
    for r in meta:
        by.setdefault((r["player_id"], r["drill_id"]), []).append(r)
    rows, y_acc, y_rt, players = [], [], [], []
    for (pid, did), rs in sorted(by.items()):
        rs.sort(key=lambda r: int(r["session_index"]))
        early = [r for r in rs if int(r["session_index"]) <= 2]
        late = [r for r in rs if int(r["session_index"]) >= 4]
        if not early or not late:
            continue
        feat = {}
        for k in NUMERIC:
            vals = [_f(r[k]) for r in early if r[k] != ""]
            feat[k] = sum(vals) / len(vals) if vals else np.nan
        feat["skill_tag"] = rs[0]["skill_tag"]
        rows.append(feat)

        def late_mean(col):
            vals = [_f(r[col]) for r in late if r[col] != ""]
            return sum(vals) / len(vals) if vals else np.nan

        y_acc.append(late_mean("accuracy"))
        y_rt.append(late_mean("mean_reaction_ms"))
        players.append(pid)
    return rows, np.array(y_acc), np.array(y_rt), np.array(players)


def eval_improve(rows, y, players, make_model, fallback_value):
    """Grouped 5-fold CV by player: model MAE vs persistence vs global mean.
    Pairs whose late-session target is NaN are dropped: a missing target is not a value."""
    ok = np.isfinite(y)
    rows, y, players = (list(np.array(rows, dtype=object)[ok]), y[ok], players[ok])
    folds = min(5, len(set(players)))
    if folds < 2:
        return None, None, None
    groups = {p: i % folds for i, p in enumerate(sorted(set(players)))}
    g = np.array([groups[p] for p in players])
    V = vectorize(list(rows))
    early = np.array([row["accuracy"] if row["accuracy"] == row["accuracy"] else np.nan for row in rows])
    mae_m, mae_p, mae_g = [], [], []
    for k in range(folds):
        tr, te = g != k, g == k
        if te.sum() == 0 or tr.sum() == 0:
            continue
        pipe = _reg_pipe(make_model())
        pipe.fit(V[tr], np.nan_to_num(y[tr], nan=fallback_value))
        p = pipe.predict(V[te])
        mae_m.append(mean_absolute_error(y[te], p))
        mae_p.append(mean_absolute_error(y[te], np.nan_to_num(early[te], nan=fallback_value)))
        mae_g.append(mean_absolute_error(y[te], np.full(int(te.sum()), fallback_value)))
    return (float(np.mean(mae_m)), float(np.mean(mae_p)), float(np.mean(mae_g))) if mae_m else (None, None, None)


def save_models(out, rows, labels, players, rows_i, y_acc, y_rt, sess_acc, player_acc, rule_acc,
                conf=None, mae_acc=None, pers_acc=None, glob_acc=None,
                mae_rt=None, pers_rt=None, glob_rt=None):
    """Final fit on all data + artifacts. Shared by the CLI and the training notebook."""
    tier = _tier_pipe()
    tier.fit(vectorize(rows), labels)
    joblib.dump(tier, os.path.join(out, "tier_rf.joblib"))
    saved = {"tier_player_acc": player_acc, "tier_session_acc": sess_acc, "tier_rules_baseline": rule_acc}
    if len(rows_i) >= 10:
        ok_a = np.isfinite(y_acc)
        pa = _reg_pipe(RandomForestRegressor(n_estimators=150, min_samples_leaf=3, random_state=0, n_jobs=-1))
        pa.fit(vectorize(list(np.array(rows_i, dtype=object)[ok_a])), y_acc[ok_a])
        joblib.dump(pa, os.path.join(out, "improve_acc.joblib"))
        ok_r = np.isfinite(y_rt)
        rt = _reg_pipe(Ridge(alpha=1.0))
        rt.fit(vectorize(list(np.array(rows_i, dtype=object)[ok_r])), y_rt[ok_r])
        joblib.dump(rt, os.path.join(out, "improve_rt.joblib"))
        saved |= {"improve_acc_mae": mae_acc, "improve_persistence_mae": pers_acc,
                  "improve_rt_mae_ms": mae_rt, "improve_persistence_rt_mae_ms": pers_rt}
    with open(os.path.join(out, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"features": FEATURES, "skills": SKILLS, "tiers": TIERS, "eval": saved}, f, indent=2)
    with open(os.path.join(out, "eval_report.txt"), "w", encoding="utf-8") as f:
        f.write("Phase 2 model evaluation (SIMULATED training data - pipeline check only)\n\n")
        f.write(f"sessions: {len(rows)}, players: {len(set(players))}\n\n")
        f.write("Tier classifier (RandomForest), leave-one-player-out:\n")
        f.write(f"  session-level accuracy : {sess_acc:.0%}\n")
        f.write(f"  player-level accuracy  : {player_acc:.0%}\n")
        f.write(f"  rules baseline (Phase 1 ladder): {rule_acc:.0%}\n")
        if conf is not None:
            f.write("  player-level confusion matrix (rows=true, cols=pred):\n")
            f.write("     " + "  ".join(f"{t[:4]:>6}" for t in TIERS) + "\n")
            for t, row in zip(TIERS, conf):
                f.write(f"  {t[:4]:>6}" + "  ".join(f"{v:>6}" for v in row) + "\n")
        if mae_acc is not None:
            f.write("\nImprovement regressors, 5-fold CV grouped by player:\n")
            f.write(f"  accuracy MAE : model {mae_acc:.3f} | persistence {pers_acc:.3f} | global {glob_acc:.3f}\n")
            f.write(f"  reaction MAE : model {mae_rt:.0f} ms | persistence {pers_rt:.0f} | global {glob_rt:.0f} ms\n")
        f.write("\nSimulated data: never present these numbers as real-player results.\n")
    return tier


def main():
    from aim_coach import rules as R  # the Phase 1 baseline lives in the game package
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", default=os.path.join("data", "dataset", "sessions.csv"))
    ap.add_argument("--out", default="models")
    a = ap.parse_args()
    if not os.path.exists(a.csv):
        sys.exit(f"dataset not found: {a.csv} (run tools/build_dataset.py first)")
    os.makedirs(a.out, exist_ok=True)

    rows, labels, players, drills, meta = load_csv(a.csv)
    print(f"dataset: {len(rows)} sessions, {len(set(players))} players")

    # ---- tier classifier vs the Phase 1 rules ladder
    sess_acc, player_acc, conf, pred = train_tier(rows, labels, players)
    rule_tier = np.array([R.tier_from_rating(R.session_rating(dr, r, r.get("preset_id", "P3")))
                          for dr, r in zip(drills, meta)])
    rb_pred, rb_true = [], []
    for p in sorted(set(players)):
        m = players == p
        vals, counts = np.unique(rule_tier[m], return_counts=True)
        rb_pred.append(vals[counts.argmax()])
        rb_true.append(max(set(labels[m]), key=list(labels[m]).count))
    rule_acc = float((np.array(rb_pred) == np.array(rb_true)).mean())
    print(f"tier: session-level {sess_acc:.0%}, player-level (LOO) {player_acc:.0%} | "
          f"rules baseline {rule_acc:.0%}")

    # ---- improvement regressors vs persistence and global mean
    rows_i, y_acc, y_rt, players_i = build_improvement_pairs(meta)
    imp = {}
    mae_acc = mae_rt = pers_acc = pers_rt = glob_acc = glob_rt = None
    if len(rows_i) >= 10:
        mae_acc, pers_acc, glob_acc = eval_improve(rows_i, y_acc, players_i, RandomForestRegressor,
                                                   float(np.nanmean(y_acc)))
        mae_rt, pers_rt, glob_rt = eval_improve(rows_i, y_rt, players_i, Ridge, float(np.nanmean(y_rt)))
        print(f"improve accuracy: MAE {mae_acc:.3f} | persistence {pers_acc:.3f} | global {glob_acc:.3f}")
        print(f"improve reaction: MAE {mae_rt:.0f} ms | persistence {pers_rt:.0f} | global {glob_rt:.0f}")

    # ---- final fit on all data, save (shared with the training notebook)
    save_models(a.out, rows, labels, players, rows_i, y_acc, y_rt, sess_acc, player_acc, rule_acc,
                conf, mae_acc, pers_acc, glob_acc, mae_rt, pers_rt, glob_rt)
    print(f"saved models -> {a.out}")


if __name__ == "__main__":
    main()
