"""Where files live. Works from source and from a PyInstaller build.

Set AIMCOACH_DATA to put profiles, logs and exports somewhere else (used by tests).
"""
import os
import sys


def app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def bundle_dir():
    """Folder holding read-only bundled files (drills, schema)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return app_dir()


def _writable(d):
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".write_test")
        with open(probe, "w") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def data_dir():
    """Next to the game when that folder is writable, otherwise in the user's AppData folder."""
    d = os.environ.get("AIMCOACH_DATA")
    if d:
        os.makedirs(d, exist_ok=True)
        return d
    d = os.path.join(app_dir(), "data")
    if _writable(d):
        return d
    alt = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "AimCoach")
    os.makedirs(alt, exist_ok=True)
    return alt


def logs_dir():
    d = os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


def exports_dir():
    d = os.path.join(data_dir(), "exports")
    os.makedirs(d, exist_ok=True)
    return d


def drills_dir():
    return os.path.join(bundle_dir(), "drills")


def schema_path():
    return os.path.join(bundle_dir(), "schema", "drill_schema.json")


def assets_dir():
    return os.path.join(bundle_dir(), "assets")
