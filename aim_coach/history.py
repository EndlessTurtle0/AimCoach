"""Read session summaries from log files (first line = header, last line = footer)."""
import json
import os

from . import paths


def _last_line(path):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - 8192))
        chunk = f.read().decode("utf-8", errors="replace")
    lines = [ln for ln in chunk.splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def read_summary(path):
    """Return {'path','meta','footer'} or None if the file is not a readable log. footer is None if incomplete."""
    try:
        with open(path, encoding="utf-8") as f:
            meta = json.loads(f.readline())
        if meta.get("type") != "session_meta":
            return None
        footer = None
        try:
            last = json.loads(_last_line(path))
            if last.get("type") == "session_end":
                footer = last
        except ValueError:
            pass
        return {"path": path, "meta": meta, "footer": footer}
    except (OSError, ValueError):
        return None


def list_sessions(player_id=None, logs_dir=None, complete_only=True):
    """Sessions oldest to newest, optionally for one player."""
    logs_dir = logs_dir or paths.logs_dir()
    out = []
    for fn in sorted(os.listdir(logs_dir)):
        if not fn.endswith(".jsonl"):
            continue
        s = read_summary(os.path.join(logs_dir, fn))
        if s is None or (player_id and s["meta"].get("player_id") != player_id):
            continue
        if complete_only and s["footer"] is None:
            continue
        out.append(s)
    out.sort(key=lambda s: s["meta"].get("date_utc", ""))
    return out
