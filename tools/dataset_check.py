"""Sanity check: does the dataset separate the self-reported levels? Development tool."""
import csv
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from aim_coach import paths  # noqa: E402

csv_path = os.path.join(paths.data_dir(), "dataset", "sessions.csv")
rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
g = defaultdict(list)
for r in rows:
    g[r["label"]].append(r)

print(f"{'label':<14}{'n':>4}  {'acc':>7} {'react_ms':>9} {'ToT%':>6} {'reach_ms':>9} {'err_deg':>8} {'overshoot':>10}")
for lv in ("beginner", "intermediate", "experienced"):
    rs = g[lv]

    def m(key, cast=float):
        xs = [cast(r[key]) for r in rs if r[key] != ""]
        return sum(xs) / len(xs) if xs else float("nan")

    acc = m("accuracy") * 100
    react = m("mean_reaction_ms")
    tot = m("tracking_time_on_target_pct")
    reach = m("time_to_target_ms")
    err = m("mean_angular_error_deg")
    ov = m("overshoot_rate")
    ov = ov * 100 if ov == ov else float("nan")
    print(f"{lv:<14}{len(rs):>4}  {acc:>6.1f}% {react:>9.0f} {tot:>5.1f}% {reach:>9.0f} {err:>8.2f} {ov:>9.1f}%")

corr = [float(r["err_speed_corr"]) for r in rows if r["err_speed_corr"] != ""]
print(f"\nerr_speed_corr present in {len(corr)}/{len(rows)} rows"
      + (f", mean {sum(corr) / len(corr):+.2f}" if corr else " (constant-speed drills only in this corpus)"))
reach = [float(r["time_to_target_ms"]) for r in rows if r["time_to_target_ms"] != ""]
print(f"time_to_target_ms present in {len(reach)}/{len(rows)} rows")
over_n = sum(1 for r in rows if r["overshoot_rate"] != "")
print(f"overshoot_rate present in {over_n}/{len(rows)} rows (static/blink drills only)")
