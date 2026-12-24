"""Regenerate the sound effects in assets/sfx.   python tools/make_sfx.py"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from aim_coach import sfx  # noqa: E402

names = sfx.build_all(os.path.join(ROOT, "assets", "sfx"))
print(f"wrote {len(names)} sounds to assets/sfx")
