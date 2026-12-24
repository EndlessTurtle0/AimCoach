"""Short-lived visual effects: kill bursts (ring + sparks) in 3D and floating score pop-ups on the HUD."""
import math
import random

from ursina import Color, Entity, Text, destroy

from . import theme as T

MAX_ITEMS = 90


class FX:
    """level 0 = off, 1 = score pop-ups and kill rings, 2 = everything (adds sparks)."""

    def __init__(self, level=2):
        self.level = int(level)
        self.items = []
        self.rng = random.Random()

    @property
    def enabled(self):
        return self.level > 0

    @enabled.setter
    def enabled(self, on):
        self.level = 2 if on else 0

    def clear(self):
        for it in self.items:
            if it["e"]:
                destroy(it["e"])
        self.items = []

    def _tint(self, hexcol, a):
        c = T.C(hexcol)
        return Color(c.r, c.g, c.b, max(0.0, min(1.0, a)))

    def burst(self, pos, size, hexcol, strong=False):
        """A ring and a few sparks where a target died."""
        if self.level < 1 or len(self.items) > MAX_ITEMS:
            return
        x, y, z = pos
        ring = Entity(model="quad", texture=T.ring(), billboard=True, position=(x, y, z - 0.05),
                      scale=size, color=self._tint(hexcol, 0.9))
        self.items.append({"e": ring, "kind": "ring", "age": 0.0, "life": 0.28, "s0": size * 0.9,
                           "s1": size * (3.2 if strong else 2.4), "col": hexcol})
        for _ in range((12 if strong else 7) if self.level >= 2 else 0):
            a = self.rng.uniform(0, 2 * math.pi)
            sp = self.rng.uniform(1.2, 3.4) * (1.0 + size)
            e = Entity(model="quad", texture=T.glow(64), billboard=True, position=(x, y, z - 0.08),
                       scale=size * self.rng.uniform(0.12, 0.26), color=self._tint("#ffffff", 1.0))
            self.items.append({"e": e, "kind": "spark", "age": 0.0, "life": self.rng.uniform(0.22, 0.4),
                               "vx": math.cos(a) * sp, "vy": math.sin(a) * sp, "col": hexcol})

    def popup(self, parent, text, x, y, hexcol, size=1.3):
        """Floating text on the HUD (a score gain)."""
        if self.level < 1 or len(self.items) > MAX_ITEMS:
            return
        t = Text(text=text, parent=parent, position=(x, y, -4), origin=(0, 0), scale=size, color=self._tint(hexcol, 1.0))
        self.items.append({"e": t, "kind": "popup", "age": 0.0, "life": 0.7, "y0": y, "col": hexcol})

    def update(self, dt):
        alive = []
        for it in self.items:
            e = it["e"]
            if not e:
                continue
            it["age"] += dt
            k = it["age"] / it["life"]
            if k >= 1.0:
                destroy(e)
                continue
            if it["kind"] == "ring":
                e.scale = it["s0"] + (it["s1"] - it["s0"]) * (1 - (1 - k) ** 2)
                e.color = self._tint(it["col"], 0.9 * (1 - k))
            elif it["kind"] == "spark":
                e.x += it["vx"] * dt
                e.y += it["vy"] * dt
                it["vy"] -= 4.0 * dt
                e.color = self._tint(it["col"] if k > 0.35 else "#ffffff", 1 - k)
            elif it["kind"] == "popup":
                e.y = it["y0"] + 0.09 * (1 - (1 - k) ** 2)
                e.color = self._tint(it["col"], 1 - k * k)
            alive.append(it)
        self.items = alive
