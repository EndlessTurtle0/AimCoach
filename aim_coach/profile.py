"""Players, consent, settings and log export. Stored as JSON next to the app (data/profiles.json).

The display name lives ONLY here. Logs carry the pseudonymous player_id and nothing else.
"""
import json
import os
import time
import uuid
import zipfile

from . import paths

LEVELS = ("beginner", "intermediate", "experienced")
DPI_CHOICES = (400, 800, 1000, 1200, 1600, 3200)
CROSSHAIR_TYPES = ("default", "circle", "dot")
CROSSHAIR_COLORS = ("cyan", "green", "white", "red", "yellow", "magenta")

DEFAULT_SETTINGS = {
    "dpi": 800, "sensitivity": 1.0, "fov_h": 103,
    "crosshair": {"type": "default", "length": 10, "gap": 5, "thickness": 2, "opacity": 1.0, "color": "cyan"},
}


def _deep_merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _deep_merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


class ProfileStore:
    def __init__(self, path=None):
        self.path = path or os.path.join(paths.data_dir(), "profiles.json")
        self.data = {"active_player_id": None, "players": {}, "first_run_notice_seen": False}
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data.update(json.load(f))
            except (OSError, ValueError):
                pass  # a damaged file is replaced on the next save; logs are never touched

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        os.replace(tmp, self.path)

    @property
    def players(self):
        return self.data["players"]

    @property
    def active_id(self):
        return self.data.get("active_player_id")

    @property
    def active(self):
        return self.players.get(self.active_id) if self.active_id else None

    def needs_first_run(self):
        return not self.players

    def create_player(self, display_name, level, consent):
        if level not in LEVELS:
            raise ValueError("level must be one of " + ", ".join(LEVELS))
        pid = str(uuid.uuid4())
        self.players[pid] = {
            "player_id": pid, "display_name": (display_name or "Player").strip()[:24] or "Player",
            "level": level, "consent_given": bool(consent),
            "consent_date": time.strftime("%Y-%m-%d") if consent else None,
            "settings": json.loads(json.dumps(DEFAULT_SETTINGS)),
        }
        self.data["active_player_id"] = pid
        self.save()
        return pid

    def set_active(self, pid):
        if pid in self.players:
            self.data["active_player_id"] = pid
            self.save()

    def settings(self, pid=None):
        p = self.players[pid or self.active_id]
        p["settings"] = _deep_merge(DEFAULT_SETTINGS, p.get("settings", {}))
        return p["settings"]

    def update_setting(self, key, value, sub=None):
        s = self.settings()
        if sub:
            s[sub][key] = value
        else:
            s[key] = value
        self.save()

    def set_consent(self, pid, given):
        p = self.players[pid]
        p["consent_given"] = bool(given)
        p["consent_date"] = time.strftime("%Y-%m-%d") if given else None
        self.save()

    def set_level(self, pid, level):
        if level in LEVELS:
            self.players[pid]["level"] = level
            self.save()

    def mark_notice_seen(self):
        self.data["first_run_notice_seen"] = True
        self.save()


def export_logs(store, dest_dir, logs_dir=None):
    """Zip the session logs of players who gave consent. Returns (zip_path, n_files).

    The zip holds only log files. No profile, name or consent text is included.
    """
    logs_dir = logs_dir or paths.logs_dir()
    consenting = {pid[:8] for pid, p in store.players.items() if p.get("consent_given")}
    os.makedirs(dest_dir, exist_ok=True)
    out = os.path.join(dest_dir, "aimcoach_logs_" + time.strftime("%Y%m%d_%H%M%S") + ".zip")
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in sorted(os.listdir(logs_dir)):
            if fn.endswith(".jsonl") and fn.split("_")[1] in consenting:
                z.write(os.path.join(logs_dir, fn), fn)
                n += 1
    return out, n
