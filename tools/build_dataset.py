"""Build the Phase 2 dataset: one CSV row per completed session, from a folder of logs.

    python tools/build_dataset.py [logs_dir] [--out DIR] [--validate] [--keep-incomplete]

logs_dir defaults to data/dataset/sim_logs if it exists, else data/logs.
Writes <out>/sessions.csv and <out>/README.md, and prints a summary report.

Features follow plan.md section 6.2 (see aim_coach/features.py). The label is the
self-reported level from the log header -- a rough label, said so in the report.

SIMULATED logs (from tools/make_sample_logs.py) are for building and testing the
pipeline only. Never present them as real data in the final report.
"""
import argparse
import csv
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from aim_coach import paths  # noqa: E402
from aim_coach.features import COLUMNS, extract_dir  # noqa: E402


def load_validator():
    """Load validate_log.py from the game root (it is a script, not a package module)."""
    spec = importlib.util.spec_from_file_location("validate_log", os.path.join(ROOT, "validate_log.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def assign_session_index(rows):
    """Per player: 0, 1, 2... in date order (ties broken by session_id). Phase 2's improvement
    predictor needs this ordering; equal timestamps fall back to a stable id sort."""
    by_player = {}
    for r in rows:
        by_player.setdefault(r["player_id"], []).append(r)
    for sessions in by_player.values():
        sessions.sort(key=lambda r: (r["date_utc"] or "", r["session_id"] or ""))
        for i, r in enumerate(sessions):
            r["session_index"] = i


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in COLUMNS})


def write_readme(out, n_players, n_rows, simulated):
    src = ("tools/make_sample_logs.py (SIMULATED, pipeline development only)"
           if simulated else "real player sessions")
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Phase 2 dataset

Built by `tools/build_dataset.py` from {src} in the logs folder given on the command line.
One row per completed session (a log with a `session_end` line). Column meanings are in
`aim_coach/features.py` (COLUMNS) and `docs/LOG_FORMAT.md`.

- `label` is the player's self-reported level from the log header: rough, not ground truth.
- `session_index` orders a player's sessions in time (0 = first); the improvement
  predictor pairs early sessions with later ones on this.
- `err_speed_corr` is the correlation between target speed and per-target aim error:
  negative means accuracy holds up as targets move faster. It is only defined for
  sessions whose targets vary in speed (`n_speed_targets` > 0); for constant-speed
  drills, `mean_target_speed_mps` carries the speed context instead and the model
  learns the speed effect across sessions.
- Evaluate any model trained on this with leave-one-player-out, never held-out sessions.
- Simulated rows must never be reported as real data. In simulated logs
  `wall_duration_s` is compressed (the bot plays faster than real time), so
  frame-time and wall-clock columns are only meaningful in real sessions.
- {n_rows} sessions from {n_players} players at build time. Rebuild with real logs when
  collection starts.
""")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("logs", nargs="?",
                    default=None, help="folder of .jsonl session logs")
    ap.add_argument("--out", default=None, help="output folder (default: data/dataset)")
    ap.add_argument("--validate", action="store_true",
                    help="run validate_log.py on every log first and drop invalid files")
    ap.add_argument("--keep-incomplete", action="store_true",
                    help="also extract logs without a session_end footer (footer columns empty)")
    a = ap.parse_args()

    default_logs = os.path.join(paths.data_dir(), "dataset", "sim_logs")
    if a.logs:
        logs = a.logs
    elif os.path.isdir(default_logs):
        logs = default_logs
    else:
        logs = paths.logs_dir()
    if not os.path.isdir(logs):
        sys.exit(f"logs folder not found: {logs}")

    validator = load_validator() if a.validate else None
    rows, reasons = [], {"unreadable": 0, "incomplete": 0, "invalid": 0, "ok": 0}
    for path, row, reason in extract_dir(logs, complete_only=not a.keep_incomplete):
        if reason is None and validator is not None:
            try:
                validator.validate(path)
            except validator.Invalid as e:
                print(f"INVALID {os.path.basename(path)}: {e}")
                reason = "invalid"
        if reason is None:
            rows.append(row)
        reasons[reason or "ok"] += 1

    if not rows:
        sys.exit("no extractable sessions found (all unreadable, incomplete or invalid)")

    assign_session_index(rows)
    out = a.out or os.path.join(paths.data_dir(), "dataset")
    os.makedirs(out, exist_ok=True)
    csv_path = os.path.join(out, "sessions.csv")
    write_csv(rows, csv_path)

    players = {r["player_id"] for r in rows}
    by_level, by_drill = {}, {}
    for r in rows:
        by_level[r["label"]] = by_level.get(r["label"], 0) + 1
        by_drill[r["drill_id"]] = by_drill.get(r["drill_id"], 0) + 1
    simulated = "sim_logs" in os.path.normpath(logs).split(os.sep)
    write_readme(out, len(players), len(rows), simulated)

    print(f"dataset: {len(rows)} sessions, {len(players)} players -> {csv_path}")
    print(f"skipped: {reasons['incomplete']} incomplete, {reasons['unreadable']} unreadable"
          + (f", {reasons['invalid']} invalid" if a.validate else ""))
    print("sessions per level: " + ", ".join(f"{k}={v}" for k, v in sorted(by_level.items())))
    print("sessions per drill: " + ", ".join(f"{k}={v}" for k, v in sorted(by_drill.items())))


if __name__ == "__main__":
    main()
