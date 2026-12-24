"""The AI HUD shown during a drill: off, compact strip, or full panel. F4 cycles the three.

It only reads numbers from LiveAI and redraws a label when its text changed, so it costs almost nothing per frame.
While you are flicking fast the panel fades, so it never covers the action (attention-aware HUD).
"""
import math

from ursina import Entity

from . import theme as T
from .theme import C
from .ui import flat, label

MODES = ("off", "compact", "full")
FLICK_FADE_DPS = 260.0   # view speed above which the panel fades out


def _fmt_score(v):
    return f"{v / 1000:.1f}k" if abs(v) >= 10000 else f"{v:,.0f}"


class AiHud:
    def __init__(self, parent, mode, accent, can_shoot, has_ghost, crosshair=None):
        self.parent, self.accent, self.mode = parent, accent, mode if mode in MODES else "full"
        self.can_shoot, self.has_ghost = can_shoot, has_ghost
        self._last = {}
        self._alpha = 1.0
        self.root = Entity(parent=parent)
        self.full = Entity(parent=self.root, z=-2)
        self.compact = Entity(parent=self.root, z=-2)
        self.ring = Entity(parent=parent, model="quad", texture=T.ring(size=128, thickness=0.06), scale=0.085,
                           position=(0, 0, -2.5), color=C(accent, 0.0))
        w = {}
        # ---- full panel (left side, under the drill name)
        px, top = -0.725, 0.345
        flat(self.full, px, top - 0.19, 0.305, 0.40, "#0a121d", 0.62, z=0.2, radius=0.02)
        flat(self.full, px, top - 0.19, 0.309, 0.404, accent, 0.35, z=0.25, radius=0.021)
        label(self.full, "AI LIVE", px - 0.135, top - 0.02, 0.7, accent, origin=(-0.5, 0), z=-0.1)
        label(self.full, "heuristics, not a model", px + 0.145, top - 0.02, 0.55, T.MUTED, origin=(0.5, 0), z=-0.1)
        w["focus_n"] = label(self.full, "--", px - 0.135, top - 0.085, 2.6, T.TEXT, origin=(-0.5, 0), z=-0.1)
        label(self.full, "FOCUS", px + 0.145, top - 0.072, 0.6, T.MUTED, origin=(0.5, 0), z=-0.1)
        flat(self.full, px, top - 0.135, 0.27, 0.011, "#0c121b", 0.9, z=-0.05, radius=0.005)
        w["focus_bar"] = flat(self.full, px - 0.135, top - 0.135, 0.002, 0.011, accent, 1.0, z=-0.1)
        w["rating"] = label(self.full, "", px - 0.135, top - 0.18, 0.78, T.TEXT, origin=(-0.5, 0), z=-0.1)
        w["pace"] = label(self.full, "", px - 0.135, top - 0.222, 0.78, T.MUTED, origin=(-0.5, 0), z=-0.1)
        w["proj"] = label(self.full, "", px - 0.135, top - 0.264, 0.78, T.MUTED, origin=(-0.5, 0), z=-0.1)
        label(self.full, "rhythm", px - 0.135, top - 0.306, 0.6, T.MUTED, origin=(-0.5, 0), z=-0.1)
        flat(self.full, px + 0.04, top - 0.306, 0.18, 0.009, "#0c121b", 0.9, z=-0.05, radius=0.004)
        w["rhythm_bar"] = flat(self.full, px - 0.05, top - 0.306, 0.002, 0.009, T.PURPLE, 1.0, z=-0.1)
        # miss compass
        self.cx, self.cy = px - 0.095, top - 0.352
        Entity(parent=self.full, model="quad", texture=T.ring(size=64, thickness=0.12), scale=0.05,
               position=(self.cx, self.cy, -0.05), color=C(T.MUTED, 0.6))
        w["arrow"] = Entity(parent=self.full, model="quad", scale=(0.004, 0.024), position=(self.cx, self.cy, -0.1),
                            color=C(T.WARN, 0.0))
        w["compass"] = label(self.full, "", px - 0.055, self.cy, 0.7, T.MUTED, origin=(-0.5, 0), z=-0.1)
        w["alert"] = label(self.full, "", px, top - 0.395, 0.82, T.WARN, z=-0.1)
        # ---- compact strip
        w["strip"] = label(self.compact, "", -0.86, 0.385, 0.78, T.TEXT, origin=(-0.5, 0), z=-0.1)
        self.w = w
        self.set_mode(self.mode)

    # ------------------------------------------------------------------ helpers
    def _set(self, key, txt, col=None):
        wd = self.w[key]
        if self._last.get(key) != (txt, col):
            wd.text = txt
            if col is not None:
                wd.color = C(col)
            self._last[key] = (txt, col)

    def set_mode(self, mode):
        self.mode = mode
        self.full.enabled = mode == "full"
        self.compact.enabled = mode == "compact"
        self.ring.enabled = mode != "off"

    def destroy(self):
        for e in (self.root, self.ring):
            try:
                e.enabled = False
            except Exception:
                pass

    # ------------------------------------------------------------------ per frame
    def update(self, live, dt):
        if self.mode == "off":
            return
        # fade while flicking (attention-aware), come back smoothly when the view is calm
        target = 0.25 if live.speed > FLICK_FADE_DPS else 1.0
        self._alpha += (target - self._alpha) * min(1.0, dt * (12.0 if target < self._alpha else 4.0))
        self.root.set_color_scale(1, 1, 1, self._alpha)  # multiplies every child, so one call fades the panel
        m = live.m
        focus = m["focus"]
        fcol = T.MUTED if focus is None else (T.GOOD if focus >= 65 else T.WARN if focus >= 40 else T.BAD)
        self.ring.color = C(fcol, 0.0 if focus is None else 0.55 * self._alpha)
        if self.mode == "compact":
            bits = [f"FOCUS {focus:.0f}" if focus is not None else "FOCUS --"]
            if m["pace"] is not None:
                bits.append(f"PACE {m['pace']:+,.0f}")
            if m["proj"] is not None:
                bits.append(f"PROJ {_fmt_score(m['proj'])}")
            if m["alert"]:
                bits.append(m["alert"].upper())
            self._set("strip", "   |   ".join(bits), T.WARN if m["alert"] else fcol)
            return
        self._set("focus_n", "--" if focus is None else f"{focus:.0f}", fcol)
        fw = 0.002 if focus is None else max(0.002, 0.27 * focus / 100.0)
        self.w["focus_bar"].scale_x = fw
        self.w["focus_bar"].x = -0.725 - 0.135 + fw / 2
        self.w["focus_bar"].color = C(fcol)
        if m["rating"] is None:
            self._set("rating", "live skill: warming up", T.MUTED)
        else:
            arrow = {1: "  rising", -1: "  falling", 0: "  steady"}[m["trend"]]
            self._set("rating", f"live skill {m['rating']:.0f}{arrow}",
                      T.GOOD if m["trend"] > 0 else T.BAD if m["trend"] < 0 else T.TEXT)
        if not self.has_ghost:
            self._set("pace", "no earlier run to race", T.MUTED)
        elif m["pace"] is None:
            self._set("pace", "pace: warming up", T.MUTED)
        else:
            self._set("pace", f"vs best run {m['pace']:+,.0f}", T.GOOD if m["pace"] >= 0 else T.BAD)
        self._set("proj", "on pace: -" if m["proj"] is None else f"on pace for {_fmt_score(m['proj'])}", T.MUTED)
        rh = m["rhythm"]
        rw = 0.002 if rh is None else max(0.002, 0.18 * rh)
        self.w["rhythm_bar"].scale_x = rw
        self.w["rhythm_bar"].x = -0.725 - 0.05 + rw / 2
        c = m["compass"]
        if c is None or not self.can_shoot:
            self.w["arrow"].color = C(T.WARN, 0.0)
            self._set("compass", "misses: centred" if self.can_shoot else "", T.MUTED)
        else:
            self.w["arrow"].color = C(T.WARN, 1.0)
            self.w["arrow"].rotation_z = c["angle"]
            a = math.radians(c["angle"])
            self.w["arrow"].position = (self.cx + 0.012 * math.sin(a), self.cy + 0.012 * math.cos(a), -0.1)
            self._set("compass", f"misses: {c['text']}", T.WARN)
        self._set("alert", m["alert"], T.WARN if m["alert_kind"] == "warn" else T.GOOD)
