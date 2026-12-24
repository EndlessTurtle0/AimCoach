"""Machine-wide settings (graphics, sound). Read BEFORE the window opens, so they live in data/config.json
and not in a player's profile."""
import json
import os

from . import paths

DEFAULTS = {
    "vsync": False,        # off by default: V-Sync can lock the frame rate to half the refresh rate
    "fps_cap": 240,        # 0 = unlimited
    "ai_hud": "full",      # off, compact or full: the live AI panel in drills (F4 cycles it)
    "effects": "high",     # low, medium or high (see EFFECTS)
    "sound": True,
    "volume": 0.7,
    "window": "1280x720",  # or "1600x900", "1920x1080", "fullscreen"
}
FPS_CAPS = (60, 120, 144, 165, 240, 0)
AI_HUD = ("off", "compact", "full")
EFFECTS = ("low", "medium", "high")  # low: plain menus, no particles. medium: animated menu glow and score pop-ups.
#                                      high: everything, including menu orbs and kill bursts with sparks.
FPS_MIN, FPS_MAX = 30, 1000          # a typed frame rate cap must be 0 (unlimited) or inside this range
WINDOWS = ("1280x720", "1600x900", "1920x1080", "fullscreen")


def _file():
    return os.path.join(paths.data_dir(), "config.json")


def exists():
    return os.path.exists(_file())


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(_file(), encoding="utf-8") as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    if cfg.get("ai_hud") not in AI_HUD:
        cfg["ai_hud"] = DEFAULTS["ai_hud"]
    if cfg.get("effects") not in EFFECTS:
        cfg["effects"] = DEFAULTS["effects"]
    try:
        cap = int(cfg.get("fps_cap", 0))
        cfg["fps_cap"] = cap if cap == 0 or FPS_MIN <= cap <= FPS_MAX else DEFAULTS["fps_cap"]
    except (TypeError, ValueError):
        cfg["fps_cap"] = DEFAULTS["fps_cap"]
    return cfg


def save(cfg):
    try:
        tmp = _file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, _file())
    except OSError:
        pass


def window_size(cfg):
    w = cfg.get("window", "1280x720")
    if w == "fullscreen":
        return None, True
    try:
        a, b = w.split("x")
        return (int(a), int(b)), False
    except ValueError:
        return (1280, 720), False
