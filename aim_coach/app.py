"""The Aim Coach window: menus, the 3D room, HUD, results, dashboard, settings and profiles.

All drill logic lives in engine.py. This file draws things and turns mouse and keyboard input into
update(dt, yaw, pitch) and shoot(yaw, pitch) calls, so it stays thin.
"""
import math
import os
import random
import time as pytime  # plain Python time, kept separate from Ursina's `time`
import uuid

from panda3d.core import ClockObject, Filename, WindowProperties, loadPrcFileData
from ursina import Color, Entity, InputField, Text, Ursina, application, camera, destroy, invoke, window
from ursina import time as utime
from ursina.shaders import unlit_shader

from . import APP_VERSION, config, drills as drillmod, history, paths, perf, profile as prof, progress, \
    recommender, rules
from . import ai_hud as aih, ai_models, crosshair_code, insights, live_ai, sens_ai, sensitivity, theme as T
from .engine import Session
from .fx import FX
from .geometry import cm_per_360, deg_per_count, edpi
from .insight_screens import InsightScreens
from .logger import SessionLogger, log_path, make_header
from .sfx import Sounds
from .theme import C, FAMILY_COLORS
from .ui import bar, button as ui_button, card, flat, label

ACCENT, TEXT, MUTED, GOOD, BAD, WARN, PANEL2 = T.ACCENT, T.TEXT, T.MUTED, T.GOOD, T.BAD, T.WARN, T.PANEL2
DARK_ON_ACCENT = "#06222a"
EFFECT_LEVEL = {"low": 0, "medium": 1, "high": 2}


class Controller(Entity):
    """Receives Ursina's per-frame update and key events and forwards them to the app."""

    def __init__(self, app, **kw):
        super().__init__(**kw)
        self.app = app

    def update(self):
        self.app.tick(utime.dt)

    def input(self, key):
        self.app.on_key(key)


class AimCoachApp(InsightScreens):
    def __init__(self, cfg=None):
        self.cfg = cfg or config.load()
        self.store = prof.ProfileStore()
        self.drills = drillmod.load_all()
        self.sounds = Sounds(self.cfg["sound"], self.cfg["volume"])
        self.fx = FX(EFFECT_LEVEL.get(self.cfg["effects"], 2))
        self.perf = perf.PerfMonitor()
        self.session = None
        self.cur = None
        self.last = None
        self.yaw = self.pitch = 0.0
        self.paused = False
        self.captured = False
        self.skip_mouse = True
        self.scripted = False
        self.autoplayer = None  # set by tools/playtest.py to drive a drill without a human
        self.screen = None
        self.ui = None
        self.bg = None
        self.ents = {}
        self.room = None
        self.hud = {}
        self.pause_ui = None
        self.selected = None
        self.selected_preset = "P3"
        self.ai = ai_models.AIModels()  # optional models from the Colab notebook (models/ai_lab); the game works without them
        self.coach = recommender.Coach()  # loads the Phase 2 models with the game; falls back to rules
        self.dash_filter = "all"
        self.insight_tab = "overview"
        self.xh_code = ""
        self._insight_cache = {}
        self.live = None
        self.ai_hud = None
        self.settings_tab = "mouse"
        self.form = {"level": "beginner", "name": "Player"}
        self.status = ""
        self.status_col = MUTED
        self.fields = {}
        self._sens_cache = {}
        self.hit_flash = 0.0
        self.kick = 0.0
        self.anim = None
        self.clock = 0.0
        self.seen_timeouts = 0
        self.last_count = None
        self.go_flash = 0.0
        self.show_perf = False
        self.renderer = ("", "", "")
        self.xh = None

    # ---------------------------------------------------------------- startup
    def build(self):
        Entity.default_shader = unlit_shader  # no per-frame fog maths: cheaper
        window.title = "Aim Coach"
        window.exit_button.visible = False
        window.fps_counter.enabled = False
        window.color = C(T.BG)
        camera.clip_plane_far = 200
        self.renderer = perf.renderer_info(base.win)  # noqa: F821  (base is created by Ursina)
        if perf.is_software(self.renderer[0], self.renderer[1]) and self.cfg.get("effects") != "low" \
                and not os.environ.get("AIMCOACH_KEEP_EFFECTS"):
            self.cfg["effects"] = "low"  # software rendering is slow: switch the fancy effects off for this run
            self.fx.level = 0
        self.apply_fps_cap()
        self.controller = Controller(self)
        self.make_backdrop()
        self.ui = Entity(parent=camera.ui)
        self.fade_e = Entity(parent=camera.ui, model="quad", scale=(3, 1.5), z=-20, color=C("#000000", 0.0))
        self.perf_text = Text(text="", parent=camera.ui, position=(-0.87, 0.47, -30), origin=(-0.5, 0.5), scale=0.8,
                              color=C("#ffe97a"), enabled=False)
        if self.store.needs_first_run():
            self.show("profile", True)
        else:
            self.show("menu")

    def apply_fps_cap(self):
        clk = ClockObject.getGlobalClock()
        cap = int(self.cfg.get("fps_cap", 0) or 0)
        if self.cfg.get("vsync") or cap <= 0:
            clk.setMode(ClockObject.MNormal)
        else:
            clk.setMode(ClockObject.MLimited)
            clk.setFrameRate(cap)

    def make_backdrop(self):
        """Animated menu background: gradient, drifting colour glows and floating orbs."""
        self.bg = Entity(parent=camera.ui)
        Entity(parent=self.bg, model="quad", scale=(3.2, 1.6), z=20, texture=T.gradient("#0f1a2e", "#05080d"))
        self.blobs = []
        for x, y, s, col in ((-0.55, 0.2, 1.1, ACCENT), (0.6, -0.15, 1.3, T.PURPLE), (0.0, -0.45, 1.0, "#ff8a3d")):
            e = Entity(parent=self.bg, model="quad", texture=T.glow(), scale=s, position=(x, y, 19), color=C(col, 0.22))
            self.blobs.append((e, x, y, random.uniform(0, 6.28)))
        self.orbs = []
        if self.cfg["effects"] == "high":
            rng = random.Random(7)
            for _ in range(16):
                s = rng.uniform(0.02, 0.07)
                col = rng.choice([ACCENT, T.PURPLE, "#ff8a3d", "#ffffff"])
                e = Entity(parent=self.bg, model="quad", texture=T.glow(64), scale=s,
                           position=(rng.uniform(-0.85, 0.85), rng.uniform(-0.5, 0.5), 18),
                           color=C(col, rng.uniform(0.25, 0.6)))
                self.orbs.append([e, e.x, e.y, rng.uniform(0.2, 0.6), rng.uniform(0, 6.28)])
        Entity(parent=self.bg, model="quad", texture=T.vignette(), scale=(3.2, 1.6), z=17)

    @property
    def fancy(self):
        return EFFECT_LEVEL.get(self.cfg.get("effects", "high"), 2) >= 1

    def animate_backdrop(self):
        if not self.fancy:
            return
        t = self.clock
        for e, x, y, ph in self.blobs:
            e.x = x + 0.07 * math.sin(t * 0.25 + ph)
            e.y = y + 0.05 * math.cos(t * 0.21 + ph)
        for o in self.orbs:
            e, bx, by, sp, ph = o
            e.x = bx + 0.04 * math.sin(t * sp + ph)
            e.y = ((by + 0.5 + t * 0.012 * sp * 4) % 1.1) - 0.55

    # ---------------------------------------------------------------- screens plumbing
    def clear_ui(self):
        if self.ui is not None:
            destroy(self.ui)
        self.ui = Entity(parent=camera.ui)
        self.hud = {}
        self.pause_ui = None
        self.anim = None
        self.xh = None
        self.fields = {}

    def show(self, name, *args):
        if self.screen == "play" and name != "play" and self.session and self.session.phase != "finished":
            self.session.abandon()
        if self.screen == "settings":
            self.commit_fields(silent=True)  # keep numbers the player typed but did not confirm
        self.screen = name
        self.clear_ui()
        if name != "play":  # narrower windows (for example 16:10) shrink the menu layout so nothing leaves the screen
            self.ui.scale = min(1.0, window.aspect_ratio / (16 / 9))
        self.bg.enabled = name != "play"
        if name != "play":
            self.capture(False)
            self.set_room_visible(False)
            self.clear_targets()
            self.fx.clear()
        getattr(self, "s_" + name)(*args)
        if self.fancy:
            self.fade_e.color = C("#000000", 1.0)
            self.fade_e.animate_color(C("#000000", 0.0), duration=0.22)

    def capture(self, on):
        props = WindowProperties()
        props.set_cursor_hidden(bool(on))
        props.set_mouse_mode(WindowProperties.M_confined if on else WindowProperties.M_absolute)
        base.win.request_properties(props)  # noqa: F821
        self.captured = bool(on)
        self.skip_mouse = True

    def btn(self, txt, x, y, w, h, fn, col=PANEL2, tcol=TEXT, z=0, size=1.0):
        return ui_button(self.ui, txt, x, y, w, h, fn, col=col, tcol=tcol, z=z, sounds=self.sounds, size=size)

    def header(self, title, back=True):
        label(self.ui, title, -0.85, 0.435, 2.1, TEXT, origin=(-0.5, 0))
        flat(self.ui, 0, 0.385, 1.78, 0.003, ACCENT, 0.7, z=1)
        if back:
            self.btn("< Menu", 0.78, 0.435, 0.14, 0.055, lambda: self.show("menu"))
        p = self.store.active
        if p:
            label(self.ui, p["display_name"], 0.63, 0.435, 0.9, MUTED, origin=(0.5, 0))

    def player_level(self):
        p = self.store.active
        return progress.level_info(p.get("xp", 0)) if p else (1, 0, 150, "Rookie")

    # ---------------------------------------------------------------- menu
    def daily_id(self):
        return progress.daily_drill(list(self.drills))

    def s_menu(self):
        label(self.ui, "AIM COACH", -0.46, 0.31, 4.4, TEXT, z=0)
        label(self.ui, "train your aim. the coach learns your level.", -0.46, 0.225, 0.95, MUTED)
        flat(self.ui, -0.46, 0.185, 0.4, 0.004, ACCENT, 0.9, z=1)
        items = [("Play", lambda: self.show("select")), ("Dashboard", lambda: self.show("dashboard")),
                 ("Insights", lambda: self.show("insights")), ("Settings", lambda: self.show("settings")),
                 ("Profile", lambda: self.show("profile")), ("Sensitivity AI", lambda: self.show("sens")),
                 ("Quit", application.quit)]
        for i, (txt, fn) in enumerate(items):
            self.btn(txt, -0.46, 0.125 - i * 0.078, 0.36, 0.062, fn, col=ACCENT if i == 0 else PANEL2,
                     tcol=DARK_ON_ACCENT if i == 0 else TEXT)
        if self.store.active:
            self._menu_extras()
        p = self.store.active
        label(self.ui, f"v{APP_VERSION}", 0.86, -0.47, 0.7, MUTED, origin=(0.5, 0))
        if not p:
            return
        lvl, into, need, rank = self.player_level()
        cx, cy, cw, ch = 0.30, 0.0, 0.84, 0.80
        card(self.ui, cx, cy, cw, ch, border=ACCENT, z=1)
        left = cx - cw / 2 + 0.05
        Entity(parent=self.ui, model="quad", texture=T.glow(), scale=0.30, position=(left + 0.07, 0.30, 0.4),
               color=C(ACCENT, 0.55))
        Entity(parent=self.ui, model="circle", scale=0.115, position=(left + 0.07, 0.30, 0.3), color=C("#0b2b36"))
        label(self.ui, str(lvl), left + 0.07, 0.30, 2.6, ACCENT, z=0)
        label(self.ui, p["display_name"], left + 0.17, 0.325, 1.5, TEXT, origin=(-0.5, 0))
        label(self.ui, f"{rank}   |   level {lvl}", left + 0.17, 0.283, 0.9, MUTED, origin=(-0.5, 0))
        bar(self.ui, left + 0.40, 0.235, 0.46, 0.016, into / need, ACCENT)
        label(self.ui, f"{into} / {need} XP", left + 0.64, 0.235, 0.7, MUTED, origin=(-0.5, 0))
        streak = p.get("day_streak", 0)
        label(self.ui, f"Day streak: {streak}" if streak else "Play today to start a streak", left, 0.18, 0.9,
              WARN if streak else MUTED, origin=(-0.5, 0))
        flat(self.ui, cx, 0.145, cw - 0.1, 0.002, "#3a4d68", 0.8, z=0.5)
        did = self.daily_id()
        d = self.drills[did]
        done = p.get("daily_done") == progress.today()
        label(self.ui, "DAILY CHALLENGE", left, 0.10, 0.9, WARN, origin=(-0.5, 0))
        label(self.ui, d["name"], left, 0.055, 1.5, FAMILY_COLORS[d["skill_tag"]], origin=(-0.5, 0))
        label(self.ui, d["description"], left, 0.01, 0.72, MUTED, origin=(-0.5, 0.5), wrap=62)
        if done:
            label(self.ui, "Completed today", left + 0.47, 0.055, 1.0, GOOD, origin=(-0.5, 0))
        else:
            self.btn("Play  +50 XP", left + 0.57, 0.055, 0.24, 0.058, lambda: self.start_drill(did, "P3"),
                     col=WARN, tcol="#2b1a00")
        flat(self.ui, cx, -0.085, cw - 0.1, 0.002, "#3a4d68", 0.8, z=0.5)
        # progress tiles (they replace the old coach card)
        sess = history.list_sessions(self.store.active_id)
        ratings = rules.skill_ratings(sess)
        ov = rules.overall(ratings)
        strongest = max(ratings, key=ratings.get) if ratings else None
        label(self.ui, "YOUR PROGRESS", left, -0.13, 0.9, ACCENT, origin=(-0.5, 0))
        tiles = [("SESSIONS", str(len(sess)), TEXT, 2.0),
                 ("OVERALL RATING", f"{ov:.0f}" if ov is not None else "-", ACCENT, 2.0),
                 ("STRONGEST SKILL", strongest or "-", FAMILY_COLORS.get(strongest, MUTED), 1.25)]
        tw, gap = 0.235, 0.018
        for i, (cap, val, col, size) in enumerate(tiles):
            tx = left + tw / 2 + i * (tw + gap)
            flat(self.ui, tx, -0.255, tw, 0.15, "#202e44", 0.95, z=0.5, radius=0.018)
            label(self.ui, cap, tx, -0.205, 0.68, MUTED, z=0)
            label(self.ui, val, tx, -0.272, size, col, z=0)
        label(self.ui, (f"Level: {rules.tier_from_rating(ov)}" if ov is not None
                        else "Play a few drills to get a rating."), left, -0.36, 0.8, MUTED, origin=(-0.5, 0))

    # ---------------------------------------------------------------- drill select
    def _best_scores(self):
        best = {}
        for s in history.list_sessions(self.store.active_id):
            k = s["meta"]["drill_id"]
            best[k] = max(best.get(k, 0), s["footer"]["score"])
        return best

    def coach_preset(self, drill_id):
        return self.coach.preset_for(history.list_sessions(self.store.active_id), self.drills, drill_id)[0]

    def s_select(self):
        self.header("Choose a drill")
        best = self._best_scores()
        daily = self.daily_id()
        if self.selected is None:
            self.selected = next(iter(self.drills))
        for col, skill in enumerate(drillmod.SKILLS):
            x = -0.645 + col * 0.43
            fam = [d for d in self.drills.values() if d["skill_tag"] == skill]
            flat(self.ui, x, 0.305, 0.40, 0.04, FAMILY_COLORS[skill], 0.95, z=1, radius=0.012)
            label(self.ui, skill.upper(), x, 0.305, 0.95, "#06151a")
            for i, d in enumerate(fam):
                sel = d["drill_id"] == self.selected
                is_daily = d["drill_id"] == daily
                b = f"best {int(best[d['drill_id']]):,}" if d["drill_id"] in best else "not played"
                by = 0.23 - i * 0.078
                if is_daily:  # the daily challenge is shown with a gold outline instead of a "DAILY" word
                    flat(self.ui, x, by, 0.412, 0.082, WARN, 1.0, z=0.6, radius=0.014)
                # the chosen drill is filled with its skill colour, so it stands out from all the others
                self.btn(f"{d['name']}\n{b}", x, by, 0.40, 0.07,
                         lambda did=d["drill_id"]: self.pick(did),
                         col=FAMILY_COLORS[skill] if sel else ("#3b3220" if is_daily else PANEL2),
                         tcol=DARK_ON_ACCENT if sel else TEXT, size=0.95)
        d = self.drills[self.selected]
        card(self.ui, 0, -0.295, 1.70, 0.275, border=FAMILY_COLORS[d["skill_tag"]], z=1)
        label(self.ui, d["name"], -0.80, -0.20, 1.6, FAMILY_COLORS[d["skill_tag"]], origin=(-0.5, 0))
        label(self.ui, d["description"], -0.80, -0.245, 0.85, TEXT, origin=(-0.5, 0), wrap=88)
        label(self.ui, "Difficulty", -0.80, -0.315, 0.9, MUTED, origin=(-0.5, 0))
        for i, p in enumerate(drillmod.PRESETS):
            sel = p == self.selected_preset
            self.btn(p, -0.62 + i * 0.105, -0.315, 0.095, 0.05, lambda pp=p: self.pick_preset(pp),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)
        cp = self.coach_preset(self.selected)
        # P5 ends at x = -0.1525; the coach button starts at -0.105, so the two can never touch
        self.btn(f"Coach pick: {cp}", 0.03, -0.315, 0.27, 0.05, lambda c=cp: self.pick_preset(c), col=PANEL2, tcol=WARN)
        label(self.ui, f"{int(d['options']['duration_s'])} s"
              + ("  |  tracking: do not shoot, keep the crosshair on the target" if not d["options"]["player_can_shoot"]
                 else "  |  click to shoot"), -0.80, -0.37, 0.8, MUTED, origin=(-0.5, 0))
        self.btn("PLAY", 0.62, -0.315, 0.34, 0.1, lambda: self.start_drill(self.selected, self.selected_preset),
                 col=GOOD, tcol="#05210f", size=1.2)

    def pick(self, did):
        self.selected = did
        self.show("select")

    def pick_preset(self, p):
        self.selected_preset = p
        self.show("select")

    # ---------------------------------------------------------------- play
    def start_drill(self, drill_id, preset_id):
        pl = self.store.active
        st = self.store.settings()
        d = drillmod.resolve(self.drills[drill_id], preset_id)
        sid = str(uuid.uuid4())
        seed = random.SystemRandom().randrange(2 ** 31)
        path = log_path(paths.logs_dir(), pl["player_id"], sid)
        header = make_header(pl, st, d, sid, pl["player_id"], rng_seed=seed)
        self.session = Session(d, SessionLogger(path), header=header, seed=seed)
        self.cur = (drill_id, preset_id)
        self.live = live_ai.LiveAI(self.session, ghost=self._load_ghost(drill_id, preset_id))
        self.yaw = self.pitch = 0.0
        self.paused = False
        self.seen_timeouts = 0
        self.last_count = None
        self.perf = perf.PerfMonitor(keep=1200)
        camera.fov = st["fov_h"]
        camera.position = (0, 0, 0)
        camera.rotation = (0, 0, 0)
        self.build_room(d)
        self.show("play")
        self.capture(True)

    def _load_ghost(self, drill_id, preset_id):
        """Score-over-time curve of your best earlier run of this drill and preset, or None."""
        try:
            runs = [x for x in history.list_sessions(self.store.active_id)
                    if x["meta"].get("drill_id") == drill_id and x["meta"].get("preset_id") == preset_id and x["footer"]
                    and (x["footer"].get("shots") or 0) >= 8]
            if not runs:
                return None
            best = max(runs, key=lambda x: x["footer"]["score"])
            shots = insights.read_shots(best["path"])
            return live_ai.ghost_curve(shots) if shots else None
        except (OSError, KeyError, ValueError):
            return None

    def build_room(self, d):
        if self.room is not None:
            destroy(self.room)
        sp = d["spawner"]
        accent = FAMILY_COLORS[d["skill_tag"]]
        zb = sp["distance_m"] + 0.8
        hx, hy, front = 20.0, 9.0, -6.0
        length = zb - front
        zc = (zb + front) / 2
        self.room = Entity()
        tex = "white_cube"
        Entity(parent=self.room, model="quad", texture=tex, texture_scale=(hx, hy), color=C("#1b2636"),
               scale=(2 * hx, 2 * hy), position=(0, 0, zb))
        Entity(parent=self.room, model="quad", texture=tex, texture_scale=(hx, length / 2), color=C("#141d2b"),
               scale=(2 * hx, length), position=(0, -hy, zc), rotation_x=90)
        Entity(parent=self.room, model="quad", texture=tex, texture_scale=(hx, length / 2), color=C("#121a27"),
               scale=(2 * hx, length), position=(0, hy, zc), rotation_x=-90)
        for sgn in (-1, 1):
            Entity(parent=self.room, model="quad", texture=tex, texture_scale=(length / 2, hy), color=C("#182232"),
                   scale=(length, 2 * hy), position=(sgn * hx, 0, zc), rotation_y=-sgn * 90)
        # a soft glow behind the target area and a bright frame around it
        if self.fancy:
            Entity(parent=self.room, model="quad", texture=T.glow(), color=C(accent, 0.20),
                   scale=(sp["width_m"] * 2.2, sp["height_m"] * 2.6), position=(0, 0, zb - 0.03))
        Entity(parent=self.room, model="quad", color=C("#2a3a52", 0.55),
               scale=(sp["width_m"], sp["height_m"]), position=(0, 0, zb - 0.04))
        w, h, th = sp["width_m"], sp["height_m"], 0.05
        for (sx, sy, px, py) in ((w + th, th, 0, h / 2), (w + th, th, 0, -h / 2), (th, h + th, w / 2, 0),
                                 (th, h + th, -w / 2, 0)):
            Entity(parent=self.room, model="quad", color=C(accent, 0.85), scale=(sx, sy), position=(px, py, zb - 0.05))
        # light strips on the ceiling and walls give a sense of depth
        for xoff in (-4.0, 0.0, 4.0):
            Entity(parent=self.room, model="quad", color=C(accent, 0.45), scale=(0.08, length),
                   position=(xoff, hy - 0.02, zc), rotation_x=-90)
        for sgn in (-1, 1):
            Entity(parent=self.room, model="quad", color=C(accent, 0.30), scale=(length, 0.08),
                   position=(sgn * (hx - 0.02), 2.5, zc), rotation_y=-sgn * 90)
        self.room.enabled = True

    def set_room_visible(self, on):
        if self.room is not None:
            self.room.enabled = on

    def clear_targets(self):
        for e in self.ents.values():
            destroy(e)
        self.ents = {}

    def draw_crosshair(self, parent, cfg, x=0.0, y=0.0, z=-3):
        unit = 1.0 / max(1, base.win.get_y_size())  # noqa: F821
        col = C(T.CROSSHAIR_COLORS.get(cfg["color"], "#00e5ff"), cfg["opacity"])
        root = Entity(parent=parent, position=(x, y, z))
        ln, gap, th = cfg["length"] * unit, cfg["gap"] * unit, max(1, cfg["thickness"]) * unit
        kind = cfg["type"]
        if kind == "default":
            for dx, dy, w, h in ((-(gap + ln / 2), 0, ln, th), ((gap + ln / 2), 0, ln, th),
                                 (0, (gap + ln / 2), th, ln), (0, -(gap + ln / 2), th, ln)):
                Entity(parent=root, model="quad", color=col, scale=(w, h), position=(dx, dy, 0))
        elif kind == "circle":
            r = gap + ln / 2
            for i in range(28):
                a = i / 28 * 2 * math.pi
                Entity(parent=root, model="quad", color=col, scale=(th * 1.6, th * 1.6),
                       position=(math.cos(a) * r, math.sin(a) * r, 0))
        Entity(parent=root, model="quad", color=col, scale=(th * 1.6, th * 1.6), position=(0, 0, 0))
        return root

    def s_play(self):
        s = self.session
        st = self.store.settings()
        d = s.drill
        accent = FAMILY_COLORS[d["skill_tag"]]
        self.set_room_visible(True)
        if self.fancy:
            Entity(parent=self.ui, model="quad", texture=T.vignette(strength=150), scale=(2.4, 1.4), z=6)
        flat(self.ui, 0, 0.455, 2.0, 0.09, "#000000", 0.38, z=2)
        self.xh = self.draw_crosshair(self.ui, st["crosshair"])
        marker = Entity(parent=self.ui, position=(0, 0, -3), enabled=False)
        for ang in (45, 135):
            Entity(parent=marker, model="quad", rotation_z=ang, color=C("#ffffff"), scale=(0.05, 0.004))
        self.hud["marker"] = marker
        label(self.ui, d["name"], -0.86, 0.468, 1.0, accent, origin=(-0.5, 0), z=-2)
        label(self.ui, f"{d['preset_id']}", -0.86, 0.43, 0.8, MUTED, origin=(-0.5, 0), z=-2)
        self.hud["time"] = label(self.ui, "", 0, 0.458, 2.4, TEXT, z=-2)
        self.hud["score"] = label(self.ui, "", 0.86, 0.468, 1.5, TEXT, origin=(0.5, 0), z=-2)
        self.hud["acc"] = label(self.ui, "", 0.86, 0.43, 0.85, MUTED, origin=(0.5, 0), z=-2)
        self.hud["combo"] = label(self.ui, "", 0.86, 0.395, 1.1, accent, origin=(0.5, 0), z=-2)
        self.hud["fps"] = label(self.ui, "", -0.86, -0.475, 0.65, MUTED, origin=(-0.5, 0), z=-2)
        self.hud["count"] = label(self.ui, "", 0, 0.14, 6.0, accent, z=-2)
        self.hud["hint"] = label(self.ui, "", 0, -0.3, 1.1, TEXT, z=-2)
        flat(self.ui, 0, 0.405, 0.5, 0.008, "#0c121b", 0.8, z=-1.9, radius=0.004)
        self.hud["bar"] = flat(self.ui, 0, 0.405, 0.5, 0.008, accent, 1.0, z=-2, radius=0.004)
        self.hud["_last"] = {}
        self.ai_hud = aih.AiHud(self.ui, self.cfg.get("ai_hud", "full"), accent, s.can_shoot,
                                bool(self.live and self.live.ghost))

    def _set(self, key, txt):
        w = self.hud.get(key)
        if w is not None and self.hud["_last"].get(key) != txt:
            w.text = txt
            self.hud["_last"][key] = txt

    def _read_mouse(self):
        w = base.win  # noqa: F821
        cx, cy = w.get_x_size() // 2, w.get_y_size() // 2
        ptr = w.get_pointer(0)
        if self.skip_mouse:
            self.skip_mouse = False
        elif ptr.get_in_window():
            self.apply_counts(ptr.get_x() - cx, ptr.get_y() - cy)
        w.move_pointer(0, cx, cy)

    def apply_counts(self, dx, dy):
        """Turn raw mouse counts into view rotation: degrees = counts x sensitivity x 0.022."""
        dpc = deg_per_count(self.store.settings()["sensitivity"])
        self.yaw += dx * dpc
        self.pitch = max(-89.0, min(89.0, self.pitch - dy * dpc))

    # ---------------------------------------------------------------- per frame
    def tick(self, dt):
        self.clock += dt
        if dt > 0:
            self.perf.add(dt)
        self.fx.update(dt)
        if self.bg is not None and self.bg.enabled:
            self.animate_backdrop()
        if self.show_perf:
            self.update_perf_text()
        if self.anim is not None:
            self.anim(dt)
        if self.screen != "play" or self.session is None:
            return
        s = self.session
        if not self.paused:
            if self.captured and not self.scripted:
                self._read_mouse()
            if self.autoplayer is not None and s.phase == "running":
                self.yaw, self.pitch = self.autoplayer.step(s, dt)
            s.update(dt, self.yaw, self.pitch)
            if self.live is not None:
                self.live.update(dt, self.yaw, self.pitch)
            self._sync_targets()
            self._update_hud(dt)
            if s.timeouts > self.seen_timeouts:
                self.seen_timeouts = s.timeouts
                self.sounds.play("timeout", volume=0.7)
            if s.phase == "finished":
                self.finish()
                return
        camera.rotation = (-self.pitch, self.yaw, 0)

    def _sync_targets(self):
        s = self.session
        alive = {t.id: t for t in s.targets}
        for tid in list(self.ents):
            if tid not in alive:
                destroy(self.ents.pop(tid))
        skill = s.drill["skill_tag"]
        sequence = s.order_mode == "sequence"
        now = pytime.perf_counter()
        for tid, t in alive.items():
            e = self.ents.get(tid)
            if e is None:
                col = self._target_color(skill, t, s)
                e = Entity(model="quad", texture=T.sphere(t.seq if sequence else None), billboard=True, color=C(col))
                if self.fancy:
                    e.glow = Entity(parent=e, model="quad", texture=T.glow(), scale=2.3, z=0.02, color=C(col, 0.33))
                e.born = now
                e.flag = t.correct
                self.ents[tid] = e
            elif e.flag != t.correct:
                e.flag = t.correct
                col = C(self._target_color(skill, t, s))
                e.color = col
                if hasattr(e, "glow"):
                    e.glow.color = Color(col.r, col.g, col.b, 0.33)
            k = min(1.0, (now - e.born) / 0.09)
            pop = 1.0 + 2.2 * (k - 1) ** 3 + 1.2 * (k - 1) ** 2 if k < 1.0 else 1.0  # quick overshoot pop-in
            e.position = (t.x, t.y, t.z)
            e.scale = t.size * max(0.01, pop)

    @staticmethod
    def _target_color(skill, t, s):
        if s.drill["drill_id"] == "color_pick":
            return GOOD if t.correct else "#7d8794"
        if s.order_mode == "sequence":
            return GOOD if t.correct else "#6f7f95"
        return FAMILY_COLORS[skill]

    def _update_hud(self, dt):
        s = self.session
        sm = self.perf.summary()
        self._set("fps", f"{sm['fps']:.0f} fps")
        total = s.drill["options"]["duration_s"]
        self._set("time", f"{s.time_left_s:4.1f}" if s.phase == "running" else f"{int(total)}.0")
        frac = s.time_left_s / total if s.phase == "running" else 1.0
        self.hud["bar"].scale_x = max(0.001, 0.5 * frac)
        self.hud["bar"].x = -0.25 * (1 - frac)
        self._set("score", f"{int(s.score):,}")
        acc = s.accuracy
        if s.can_shoot:
            self._set("acc", f"accuracy {acc * 100:.0f}%   kills {s.kills}" if acc is not None else "accuracy -   kills 0")
        else:
            self._set("acc", "keep the crosshair on the target")
        if s.streak > 1:
            self._set("combo", f"COMBO {s.streak}   x{1.0 + 0.05 * min(s.streak - 1, 20):.2f}")
        else:
            self._set("combo", "")
        if s.phase == "countdown":
            n = max(1, math.ceil(s.countdown))
            self.hud["count"].scale = 6.0 * (1.0 + 0.35 * (s.countdown - math.floor(s.countdown)))
            self._set("count", str(n))
            self._set("hint", "get ready")
            if self.last_count != n:
                self.last_count = n
                self.sounds.play("tick", volume=0.7)
        else:
            if self.last_count is not None:
                self.last_count = None
                self.go_flash = 0.5
                self.sounds.play("go", volume=0.8)
            if self.go_flash > 0:
                self.go_flash -= dt
                self.hud["count"].scale = 6.0 * (1.0 + (0.5 - self.go_flash))
                self._set("count", "GO")
                if self.go_flash <= 0:
                    self._set("count", "")
            self._set("hint", "")
        if self.ai_hud is not None and self.live is not None and s.phase == "running":
            self.ai_hud.update(self.live, dt)
        if self.hit_flash > 0:
            self.hit_flash -= dt
            if self.hit_flash <= 0 and "marker" in self.hud:
                self.hud["marker"].enabled = False
        if self.kick > 0 and self.xh is not None:
            self.kick = max(0.0, self.kick - dt * 6.0)
            self.xh.scale = 1.0 + 0.45 * self.kick

    def fire(self):
        s = self.session
        if s is None or self.paused or not self.captured or s.phase != "running":
            return
        res = s.shoot(self.yaw, self.pitch)
        if self.live is not None:
            self.live.on_shot(res)
        if res is None:
            return
        self.kick = 1.0
        if res["hit"]:
            self.hud["marker"].enabled = True
            self.hit_flash = 0.09
            self.sounds.play("hit", streak=res["streak"])
            col = FAMILY_COLORS[s.drill["skill_tag"]]
            self.fx.burst(res["pos"], res["size"], col, strong=bool(res["streak"] and res["streak"] % 10 == 0))
            big = res["streak"] >= 10
            self.fx.popup(self.ui, f"+{int(res['points'])}", 0.0, 0.06, "#ffe97a" if big else TEXT, 1.5 if big else 1.2)
        else:
            self.sounds.play("miss", volume=0.8)

    def on_key(self, key):
        if key == "f11":
            window.fullscreen = not window.fullscreen
        elif key == "f4" and self.screen == "play" and self.ai_hud is not None:
            modes = aih.MODES
            self.cfg["ai_hud"] = modes[(modes.index(self.ai_hud.mode) + 1) % len(modes)]
            config.save(self.cfg)
            self.ai_hud.set_mode(self.cfg["ai_hud"])
        elif key == "f3":
            self.show_perf = not self.show_perf
            self.perf_text.enabled = self.show_perf
        if self.screen == "play":
            if key == "left mouse down":
                self.fire()
            elif key == "escape":
                self.toggle_pause()
        elif self.screen == "results":
            if key in ("enter", "r"):
                self.start_drill(*self.cur)
            elif key == "escape":
                self.show("menu")
        elif key == "escape" and self.screen not in ("menu",) and not (
                self.screen == "profile" and self.store.needs_first_run()):
            self.show("menu")

    def update_perf_text(self):
        sm = self.perf.summary()
        self.perf_text.text = (f"{sm['fps']:.0f} fps   avg {sm['avg_ms']:.1f} ms   99%: {sm['p99_ms']:.1f} ms\n"
                               f"{self.renderer[1]}\nvsync {'on' if self.cfg['vsync'] else 'off'}   "
                               f"cap {self.cfg['fps_cap'] or 'none'}")

    def toggle_pause(self):
        s = self.session
        if s is None or s.phase == "finished":
            return
        if not s.paused:
            s.pause()
            self.paused = True
            self.capture(False)
            self.sounds.play("pause")
            ui = Entity(parent=self.ui)
            flat(ui, 0, 0, 3, 1.4, "#000000", 0.6, z=-4)
            card(ui, 0, 0, 0.52, 0.44, border=ACCENT, z=-4.5)
            label(ui, "PAUSED", 0, 0.145, 2.4, TEXT, z=-6)
            hint = self.coach.live_hint(s)
            if hint:
                label(ui, "COACH", 0, 0.10, 0.9, ACCENT, z=-6)
                label(ui, hint, 0, 0.08, 1.0, TEXT, z=-6, wrap=90)
            for i, (txt, fn, col, tc) in enumerate((("Resume", self.toggle_pause, ACCENT, DARK_ON_ACCENT),
                                                    ("Restart", lambda: self.start_drill(*self.cur), PANEL2, TEXT),
                                                    ("Quit to menu", lambda: self.show("menu"), PANEL2, TEXT))):
                ui_button(ui, txt, 0, 0.05 - i * 0.085, 0.38, 0.065, fn, col=col, tcol=tc, z=-6, sounds=self.sounds)
            self.pause_ui = ui
        else:
            s.resume()
            self.paused = False
            self.sounds.play("resume")
            if self.pause_ui is not None:
                destroy(self.pause_ui)
                self.pause_ui = None
            self.capture(True)

    def finish(self):
        s = self.session
        r = s.result
        pl = self.store.active
        did, preset = s.drill["drill_id"], s.drill["preset_id"]
        sid = os.path.basename(s.log.path or "")
        prev = [x["footer"]["score"] for x in history.list_sessions(self.store.active_id)
                if x["meta"]["drill_id"] == did and x["meta"]["preset_id"] == preset
                and os.path.basename(x["path"]) != sid]
        prev_best = max(prev) if prev else 0
        new_best = prev_best > 0 and r["score"] > prev_best
        gain = progress.apply_session(pl, r["score"], new_best, did == self.daily_id())
        self.store.save()
        perf.write_report(os.path.join(paths.data_dir(), "perf_report.txt"), self.renderer, self.perf.summary(), self.cfg)
        self.last = {"drill": s.drill, "preset": preset, "result": r, "kill_times": list(s.kill_times),
                     "shot_map": list(s.shot_map), "new_best": new_best, "prev_best": prev_best, "gain": gain,
                     "live": ({"timeline": list(self.live.timeline), "events": list(self.live.events),
                               "moments": self.live.moments()} if self.live is not None else None),
                     "log": s.log.path, "meta": {"skill_tag": s.drill["skill_tag"], "preset_id": preset,
                                                 "drill_id": did, "player_id": self.store.active_id}}
        self.show("results")

    # ---------------------------------------------------------------- results
    def s_results(self):
        L = self.last
        r, d, gain = L["result"], L["drill"], L["gain"]
        skill = d["skill_tag"]
        accent = FAMILY_COLORS[skill]
        self.header(f"Results: {d['name']} ({L['preset']})", back=False)
        rating = rules.session_rating(skill, r, L["preset"])
        tier = rules.tier_from_rating(rating)
        LX, RX, PW = -0.455, 0.455, 0.84
        card(self.ui, LX, 0.135, PW, 0.43, border=accent)
        score_lbl = label(self.ui, "0", LX, 0.275, 4.0, accent)
        label(self.ui, "SCORE", LX, 0.205, 0.9, MUTED)
        if L["new_best"]:
            flat(self.ui, LX, 0.335, 0.30, 0.04, WARN, 1.0, z=0.3, radius=0.012)
            label(self.ui, "NEW PERSONAL BEST", LX, 0.335, 0.85, "#2b1a00", z=-0.1)
        rows = []
        if d["options"]["player_can_shoot"]:
            rows += [("Accuracy", f"{r['accuracy'] * 100:.0f}%" if r["accuracy"] is not None else "-"),
                     ("Kills", f"{r['kills']}   (best streak {r.get('best_streak', 0)})"),
                     ("Shots", f"{r['shots']}  ({r['misses']} missed)"),
                     ("Kills per second", f"{r['kills_per_second']:.2f}"),
                     ("Avg reaction", f"{r['mean_reaction_ms']:.0f} ms" if r["mean_reaction_ms"] else "-")]
        else:
            rows += [("Time on target", f"{r['tracking_time_on_target_pct']:.0f}%"
                      if r["tracking_time_on_target_pct"] is not None else "-"),
                     ("Avg tracking error", f"{r['mean_angular_error_deg']:.2f} deg"
                      if r["mean_angular_error_deg"] is not None else "-")]
        for i, (k, v) in enumerate(rows):
            label(self.ui, k, LX - PW / 2 + 0.04, 0.155 - i * 0.04, 0.9, MUTED, origin=(-0.5, 0))
            label(self.ui, v, LX + PW / 2 - 0.04, 0.155 - i * 0.04, 1.0, TEXT, origin=(0.5, 0))
        rx0 = RX - PW / 2 + 0.04
        card(self.ui, RX, 0.135, PW, 0.43, border=ACCENT)
        fb = self.coach.feedback_after(L["log"], L["meta"], r)
        src = "model" if fb["tier_source"] == "model" else "rule-based"
        label(self.ui, f"Skill rating ({src})", rx0, 0.315, 0.9, MUTED, origin=(-0.5, 0))
        label(self.ui, f"{rating:.0f}", rx0, 0.235, 3.4, ACCENT, origin=(-0.5, 0))
        label(self.ui, fb["tier"], rx0 + 0.2, 0.23, 1.3, TEXT, origin=(-0.5, 0))
        nxt = fb["step"]
        txt = ("Coach: step up to " + nxt) if nxt > L["preset"] else (
            "Coach: step down to " + nxt) if nxt < L["preset"] else "Coach: stay on " + nxt
        if fb["why"] and fb["why"] != "stay":
            txt += f" - {fb['why']}"
        label(self.ui, txt, rx0, 0.155, 1.1, WARN, origin=(-0.5, 0))
        if fb["forecast"] is not None:
            label(self.ui, f"Model forecast for your next session: about {fb['forecast'] * 100:.0f}% accuracy",
                  rx0, 0.12, 0.85, MUTED, origin=(-0.5, 0))
        label(self.ui, f"+{gain['gain']} XP" + ("   daily bonus!" if gain["daily_bonus"] else ""), rx0, 0.085, 1.2, GOOD,
              origin=(-0.5, 0))
        bar(self.ui, rx0 + 0.25, 0.04, 0.5, 0.018, gain["xp_into"] / gain["xp_needed"], ACCENT)
        label(self.ui, f"level {gain['level_after']}  {gain['rank']}   |   day streak {gain['day_streak']}", rx0, 0.0,
              0.85, MUTED, origin=(-0.5, 0))
        if gain["leveled_up"]:
            flat(self.ui, RX + 0.25, 0.085, 0.2, 0.04, ACCENT, 1.0, z=0.3, radius=0.012)
            label(self.ui, "LEVEL UP!", RX + 0.25, 0.085, 0.95, DARK_ON_ACCENT, z=-0.1)
        card(self.ui, LX, -0.23, PW, 0.27)
        card(self.ui, RX, -0.23, PW, 0.27)
        dur = max(5.0, r["duration_s"])
        nb = int(math.ceil(dur / 5.0))
        lx0 = LX - PW / 2 + 0.04
        if d["options"]["player_can_shoot"]:
            counts = [0] * nb
            for tm in L["kill_times"]:
                counts[min(nb - 1, int(tm / 5000.0))] += 1
            label(self.ui, "Kills per 5 seconds", lx0, -0.115, 0.9, MUTED, origin=(-0.5, 0))
            mx = max(counts) or 1
            bw = min(0.07, (PW - 0.1) / nb)
            x0 = LX - (bw * nb) / 2
            for i, c in enumerate(counts):
                h = 0.14 * c / mx
                flat(self.ui, x0 + (i + 0.5) * bw, -0.335 + h / 2, bw * 0.8, max(h, 0.002), accent, 1.0, z=0,
                     radius=min(0.006, h / 2))
        else:
            label(self.ui, "Tracking drill: no shots to chart", LX, -0.215, 0.9, MUTED)
        label(self.ui, "Where your shots landed (centre = target)", rx0, -0.115, 0.9, MUTED, origin=(-0.5, 0))
        half = 0.11
        mx_, my_ = RX, -0.24
        flat(self.ui, mx_, my_, half * 2, half * 2, "#0a0f16", 1.0, z=0.5, radius=0.01)
        rad_deg = math.degrees(math.atan2(d["targets"][0]["size_m"] / 2, d["spawner"]["distance_m"]))
        scale = half / 4.0  # the box shows +/- 4 degrees
        Entity(parent=self.ui, model="circle", position=(mx_, my_, 0.2), scale=max(0.01, rad_deg * scale * 2),
               color=C("#ffffff", 0.22))
        for ye, pe, hit in L["shot_map"][-300:]:
            x = max(-half, min(half, -ye * scale))
            y = max(-half, min(half, -pe * scale))
            Entity(parent=self.ui, model="quad", position=(mx_ + x, my_ + y, 0), scale=0.006,
                   color=C(GOOD if hit else BAD))
        has_tl = bool(L.get("live") and len(L["live"]["timeline"]) >= 5)
        n_btn = 5 if has_tl else 4
        x0 = -0.30 * (n_btn - 1) / 2
        self.btn("Retry (Enter)", x0, -0.44, 0.28, 0.07, lambda: self.start_drill(*self.cur), col=GOOD, tcol="#05210f")
        self.btn("Next drill", x0 + 0.30, -0.44, 0.28, 0.07, self.next_drill)
        self.btn("Drill list", x0 + 0.60, -0.44, 0.28, 0.07, lambda: self.show("select"))
        self.btn("Dashboard", x0 + 0.90, -0.44, 0.28, 0.07, lambda: self.show("dashboard"))
        if has_tl:
            self.btn("AI timeline", x0 + 1.20, -0.44, 0.28, 0.07, lambda: self.show("timeline"), col=T.PURPLE, tcol="#1a0b33")
        label(self.ui, "One session is a noisy measure of skill. Play several before trusting a rating.", -0.87, -0.385,
              0.6, MUTED, origin=(-0.5, 0))
        label(self.ui, f"log: {L['log']}", 0.87, -0.49, 0.5, MUTED, origin=(0.5, 0))
        fps = r.get("avg_fps")
        if fps and fps < 50:
            label(self.ui, f"Low frame rate ({fps:.0f} fps). Settings > Graphics & sound: Effects low, V-Sync off, "
                  "and check the graphics tips.", -0.87, -0.49, 0.65, WARN, origin=(-0.5, 0))
        target = int(r["score"])
        state = {"t": 0.0}
        self.sounds.play("finish")
        if L["new_best"]:
            invoke(lambda: self.sounds.play("best"), delay=0.5)
        if gain["leveled_up"]:
            invoke(lambda: self.sounds.play("levelup"), delay=1.0)

        def run(dt):
            state["t"] += dt
            k = min(1.0, state["t"] / 0.9)
            score_lbl.text = f"{int(target * (1 - (1 - k) ** 3)):,}"
            if k >= 1.0:
                self.anim = None
        self.anim = run

    def next_drill(self):
        ids = list(self.drills)
        nxt = ids[(ids.index(self.cur[0]) + 1) % len(ids)]
        self.selected = nxt
        self.start_drill(nxt, self.coach_preset(nxt))

    # ---------------------------------------------------------------- dashboard
    def s_dashboard(self):
        self.header("Dashboard")
        sess = history.list_sessions(self.store.active_id)
        ratings = rules.skill_ratings(sess)
        ov = rules.overall(ratings)
        LX, RX, PW, CY, CH = -0.43, 0.43, 0.83, -0.035, 0.77
        top = CY + CH / 2
        lx0 = LX - PW / 2 + 0.04
        card(self.ui, LX, CY, PW, CH, border=ACCENT)
        label(self.ui, "Skill ratings (last 5 sessions per skill)", lx0, top - 0.045, 0.9, MUTED, origin=(-0.5, 0))
        for i, skill in enumerate(drillmod.SKILLS):
            y = 0.20 - i * 0.095
            label(self.ui, skill, lx0, y, 1.05, TEXT, origin=(-0.5, 0))
            if skill in ratings:
                bar(self.ui, LX + 0.04, y, 0.40, 0.026, ratings[skill] / 100.0, FAMILY_COLORS[skill])
                label(self.ui, f"{ratings[skill]:.0f}", LX + PW / 2 - 0.04, y, 1.05, TEXT, origin=(0.5, 0))
            else:
                bar(self.ui, LX + 0.04, y, 0.40, 0.026, 0.0, FAMILY_COLORS[skill])
                label(self.ui, "not played", LX + PW / 2 - 0.04, y, 0.8, MUTED, origin=(0.5, 0))
        flat(self.ui, LX, -0.145, PW - 0.08, 0.002, "#3a4d68", 0.8, z=0.5)
        if ov is not None:
            label(self.ui, f"Overall {ov:.0f}", lx0, -0.235, 2.6, ACCENT, origin=(-0.5, 0))
            label(self.ui, rules.tier_from_rating(ov), LX + PW / 2 - 0.04, -0.235, 1.5, TEXT, origin=(0.5, 0))
        else:
            label(self.ui, "Play a few drills to get a rating.", lx0, -0.235, 1.1, MUTED, origin=(-0.5, 0))
        label(self.ui, "Rating blends accuracy, speed and the difficulty you played (0 to 100).", lx0, -0.345, 0.7, MUTED,
              origin=(-0.5, 0))

        rx0 = RX - PW / 2 + 0.04
        card(self.ui, RX, CY, PW, CH, border=T.PURPLE)
        label(self.ui, "Improvement: rating per session", rx0, top - 0.045, 0.9, MUTED, origin=(-0.5, 0))
        for i, f in enumerate(("all",) + drillmod.SKILLS):
            sel = f == self.dash_filter
            self.btn(f, rx0 + 0.07 + i * 0.150, 0.245, 0.142, 0.04, lambda ff=f: self.set_filter(ff),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT, size=0.9)
        pts = [(s, rules.session_rating(s["meta"]["skill_tag"], s["footer"], s["meta"]["preset_id"]))
               for s in sess if self.dash_filter in ("all", s["meta"]["skill_tag"])][-20:]
        y0, hmax = -0.335, 0.46
        if pts:
            x0 = rx0 + 0.07
            span = PW - 0.17
            bw = span / 20
            for frac, txt in ((0.0, "0"), (0.5, "50"), (1.0, "100")):
                flat(self.ui, x0 + span / 2, y0 + hmax * frac, span, 0.002, "#3a4d68", 0.45 if frac else 0.8, z=0.6)
                label(self.ui, txt, x0 - 0.012, y0 + hmax * frac, 0.6, MUTED, origin=(0.5, 0))
            tip = self._chart_tip()
            bars = []
            for i, (s, rt) in enumerate(pts):
                h = hmax * rt / 100.0
                cx = x0 + (i + 0.5) * bw
                col = FAMILY_COLORS[s["meta"]["skill_tag"]]
                b = flat(self.ui, cx, y0 + h / 2, bw * 0.78, max(h, 0.003), col, 1.0, z=0.2, radius=min(0.006, h / 2))
                bars.append((b, col))
                m, f_ = s["meta"], s["footer"]
                nm = self.drills.get(m["drill_id"], {}).get("name", m["drill_id"])
                acc = (f"{f_['accuracy'] * 100:.0f}%" if f_.get("accuracy") is not None else
                       f"{f_['tracking_time_on_target_pct']:.0f}% on target"
                       if f_.get("tracking_time_on_target_pct") is not None else "-")
                head = f"Rating {rt:.0f}"
                sub = f"{nm} {m['preset_id']}   score {int(f_['score']):,}   {acc}   {m['date_utc'][:16].replace('T', ' ')}"
                # a tall invisible strip over each bar makes even a very short bar easy to point at
                hot = Entity(parent=self.ui, model="quad", collider="box", color=Color(1, 1, 1, 0.0),
                             scale=(bw, hmax + 0.03), position=(cx, y0 + hmax / 2, -0.5))
                hot.on_mouse_enter = (lambda i=i, cx=cx, h=h, head=head, sub=sub:
                                      tip["show"](cx, y0 + h, head, sub, bars[i], True))
                hot.on_mouse_exit = (lambda i=i: tip["hide"](bars[i]))
            self.chart_hot = bars
        else:
            label(self.ui, "No sessions yet.", RX, 0.0, 1.0, MUTED)

    def _chart_tip(self):
        """The hover tooltip of the improvement chart. Returns {'show': fn, 'hide': fn}."""
        W, H = 0.62, 0.09
        lo, hi = 0.43 - 0.83 / 2 + W / 2 + 0.01, 0.43 + 0.83 / 2 - W / 2 - 0.01
        root = Entity(parent=self.ui, z=-6, enabled=False)
        card(root, 0, 0, W, H, border=ACCENT, z=0, alpha=1.0, radius=0.014)
        l1 = label(root, "", 0, 0.02, 1.4, TEXT, z=-0.1)
        l2 = label(root, "", 0, -0.02, 0.72, MUTED, z=-0.1)

        def show(cx, bar_top, head, sub, bar, _on):
            l1.text, l2.text = head, sub
            root.x = max(lo, min(hi, cx))
            root.y = min(0.17, bar_top + 0.075)
            root.enabled = True
            bar[0].color = C(bar[1]).tint(0.3)

        def hide(bar):
            root.enabled = False
            bar[0].color = C(bar[1])
        return {"show": show, "hide": hide}

    def set_filter(self, f):
        self.dash_filter = f
        self.show("dashboard")

    # ---------------------------------------------------------------- settings
    def adjust(self, key, delta, sub=None, lo=None, hi=None, nd=2, choices=None):
        self.commit_fields(silent=True)
        s = self.store.settings()
        cur = s[sub][key] if sub else s[key]
        if choices:
            new = choices[(choices.index(cur) + (1 if delta > 0 else -1)) % len(choices)] if cur in choices else choices[0]
        else:
            new = round(cur + delta, nd)
            if lo is not None:
                new = max(lo, new)
            if hi is not None:
                new = min(hi, new)
        self.store.update_setting(key, new, sub)
        self.show("settings")

    def cfg_change(self, key, delta=0, choices=None, lo=None, hi=None, nd=2, toggle=False, value=None):
        self.commit_fields(silent=True)
        cur = self.cfg[key]
        if value is not None:
            new = value
        elif toggle:
            new = not cur
        elif choices:
            new = choices[(choices.index(cur) + (1 if delta > 0 else -1)) % len(choices)] if cur in choices else choices[0]
        else:
            new = round(cur + delta, nd)
            if lo is not None:
                new = max(lo, new)
            if hi is not None:
                new = min(hi, new)
        self.cfg[key] = new
        config.save(self.cfg)
        if key in ("fps_cap", "vsync"):
            self.apply_fps_cap()
        if key == "sound":
            self.sounds.enabled = new
        if key == "volume":
            self.sounds.volume = new
        if key == "effects":
            self.fx.level = EFFECT_LEVEL[new]
        self.show("settings")

    def _row(self, y, name, value, minus, plus, x0=-0.82, xm=-0.22):
        label(self.ui, name, x0, y, 0.95, TEXT, origin=(-0.5, 0))
        self.btn("-", xm, y, 0.05, 0.042, minus)
        label(self.ui, value, xm + 0.12, y, 0.95, TEXT)
        self.btn("+", xm + 0.24, y, 0.05, 0.042, plus)

    def _field(self, key, x, y, w, text, chars, limit=8):
        """A themed box the player can type a number into. Enter applies it."""
        f = InputField(parent=self.ui, position=(x, y, 0), scale=(w, 0.045), default_value=str(text),
                       character_limit=limit, color=C("#0a111b"), model=T.rquad(w, 0.045, 0.012))
        f.highlight_color = C("#12304a")
        f.limit_content_to = chars
        f.submit_on = ["enter", "tab"]
        f.on_submit = self.commit_fields
        try:
            f.text_field.text_entity.color = C(ACCENT)
        except Exception:
            pass
        self.fields[key] = f
        return f

    def _num_row(self, y, name, key, text, chars, minus, plus, x0=-0.82, xm=-0.22, w=0.17):
        label(self.ui, name, x0, y, 0.95, TEXT, origin=(-0.5, 0))
        self.btn("-", xm, y, 0.05, 0.042, minus)
        self._field(key, xm + 0.12, y, w, text, chars)
        self.btn("+", xm + 0.24, y, 0.05, 0.042, plus)

    def commit_fields(self, silent=False):
        """Read the typed boxes on the settings screen, validate them and save the good ones.
        silent=True is used when leaving the screen: nothing is shown, bad text is just dropped."""
        if not self.fields or self.screen != "settings":
            return
        errs, saved = [], []

        def num(key, lo, hi, cast, nice):
            f = self.fields.get(key)
            if f is None:
                return None
            try:
                v = cast(float(f.text.strip().replace(",", ".")))
                if not lo <= v <= hi:
                    raise ValueError
                return v
            except ValueError:
                errs.append(f"{nice} must be a number from {lo:g} to {hi:g}")
                return None
        if self.settings_tab == "mouse":
            st = self.store.settings()
            for key, nice, lo, hi, cast in (("dpi", "DPI", 100, 32000, lambda x: int(round(x))),
                                            ("sensitivity", "Sensitivity", 0.01, 100, lambda x: round(x, 3)),
                                            ("fov_h", "Field of view", 60, 130, lambda x: int(round(x)))):
                v = num(key, lo, hi, cast, nice)
                if v is not None and v != st[key]:
                    self.store.update_setting(key, v)
                    saved.append(nice)
        elif self.settings_tab == "graphics":
            f = self.fields.get("fps_cap")
            if f is not None:
                try:
                    v = int(f.text.strip() or "0")
                    if v != 0 and not config.FPS_MIN <= v <= config.FPS_MAX:
                        raise ValueError
                    if v != self.cfg["fps_cap"]:
                        self.cfg["fps_cap"] = v
                        config.save(self.cfg)
                        self.apply_fps_cap()
                        saved.append("Frame rate cap")
                except ValueError:
                    errs.append(f"Frame rate cap must be 0 (unlimited) or {config.FPS_MIN} to {config.FPS_MAX}")
        if silent:
            return
        if errs:
            self.status, self.status_col = "  |  ".join(errs), BAD
        elif saved:
            self.status, self.status_col = "Saved: " + ", ".join(saved), GOOD
        else:
            self.status, self.status_col = "Nothing changed.", MUTED
        self.show("settings")

    def s_settings(self):
        self.header("Settings")
        st = self.store.settings()
        ch = st["crosshair"]
        msg, mcol = self.status, self.status_col
        self.status = ""
        for i, (key, name) in enumerate((("mouse", "Mouse"), ("crosshair", "Crosshair"), ("graphics", "Graphics & sound"))):
            sel = key == self.settings_tab
            self.btn(name, -0.62 + i * 0.30, 0.33, 0.28, 0.05, lambda k=key: self.set_tab(k),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)
        card(self.ui, -0.34, -0.07, 1.06, 0.74, border=ACCENT)
        if self.settings_tab == "mouse":
            self._num_row(0.20, "DPI", "dpi", st["dpi"], "0123456789",
                          lambda: self.adjust("dpi", -50, lo=100, hi=32000, nd=0),
                          lambda: self.adjust("dpi", 50, lo=100, hi=32000, nd=0))
            self._num_row(0.125, "In-game sensitivity", "sensitivity", sens_ai.fmt_sens(st["sensitivity"]), "0123456789.",
                          lambda: self.adjust("sensitivity", -0.05, lo=0.01, hi=100, nd=3),
                          lambda: self.adjust("sensitivity", 0.05, lo=0.01, hi=100, nd=3))
            self._num_row(0.05, "Field of view (horizontal)", "fov_h", st["fov_h"], "0123456789",
                          lambda: self.adjust("fov_h", -5, lo=60, hi=130, nd=0),
                          lambda: self.adjust("fov_h", 5, lo=60, hi=130, nd=0))
            self.btn("Apply values", -0.10, -0.035, 0.26, 0.05, self.commit_fields, col=GOOD, tcol="#05210f")
            label(self.ui, f"eDPI {edpi(st['dpi'], st['sensitivity']):.0f}   |   "
                  f"{cm_per_360(st['dpi'], st['sensitivity']):.1f} cm per 360", -0.82, -0.115, 1.0, WARN, origin=(-0.5, 0))
            label(self.ui, msg or "Click a box, type a number and press Enter.", -0.82, -0.165, 0.8,
                  mcol if msg else MUTED, origin=(-0.5, 0))
            label(self.ui, "Enter your real mouse DPI and the sensitivity you use in your game.\n"
                  "Turn off Windows 'Enhance pointer precision' for accurate aim data.", -0.82, -0.235, 0.75, MUTED,
                  origin=(-0.5, 0.5))
        elif self.settings_tab == "crosshair":
            crows = [("Style", ch["type"], "type", list(prof.CROSSHAIR_TYPES), None),
                     ("Color", ch["color"], "color", list(prof.CROSSHAIR_COLORS), None),
                     ("Length", str(ch["length"]), "length", None, (2, 40, 1, 0)),
                     ("Gap", str(ch["gap"]), "gap", None, (0, 30, 1, 0)),
                     ("Thickness", str(ch["thickness"]), "thickness", None, (1, 8, 1, 0)),
                     ("Opacity", f"{ch['opacity']:.1f}", "opacity", None, (0.2, 1.0, 0.1, 1))]
            for i, (k, v, key, choices, rng) in enumerate(crows):
                if choices:
                    m_ = lambda key=key, c=choices: self.adjust(key, -1, "crosshair", choices=c)
                    p_ = lambda key=key, c=choices: self.adjust(key, 1, "crosshair", choices=c)
                else:
                    lo, hi, step, nd = rng
                    m_ = lambda key=key, lo=lo, hi=hi, step=step, nd=nd: self.adjust(key, -step, "crosshair", lo=lo, hi=hi, nd=nd)
                    p_ = lambda key=key, lo=lo, hi=hi, step=step, nd=nd: self.adjust(key, step, "crosshair", lo=lo, hi=hi, nd=nd)
                self._row(0.21 - i * 0.075, k, v, m_, p_)
            label(self.ui, "Presets", -0.82, -0.225, 0.85, MUTED, origin=(-0.5, 0))
            for i, name in enumerate(crosshair_code.PRESETS):
                self.btn(name, -0.74 + i * 0.185, -0.27, 0.172, 0.045, lambda n=name: self.apply_crosshair(crosshair_code.PRESETS[n]),
                         size=0.85)
            label(self.ui, "Code", -0.82, -0.345, 0.85, MUTED, origin=(-0.5, 0))
            self._field("xh_code", -0.47, -0.345, 0.44, self.xh_code or crosshair_code.encode(ch), None, limit=48)
            self.btn("Show mine", -0.12, -0.345, 0.16, 0.045, self.show_xh_code, size=0.85)
            self.btn("Apply code", 0.07, -0.345, 0.16, 0.045, self.apply_xh_code, col=GOOD, tcol="#05210f", size=0.85)
            label(self.ui, msg or "Share the code with a friend, or paste theirs and press Apply code.", -0.82, -0.40, 0.7,
                  mcol if msg else MUTED, origin=(-0.5, 0))
        else:
            c = self.cfg
            xm = -0.14
            self._row(0.21, "V-Sync (restart to apply)", "on" if c["vsync"] else "off",
                      lambda: self.cfg_change("vsync", toggle=True), lambda: self.cfg_change("vsync", toggle=True), xm=xm)

            def fps_step(sign):
                cur = int(c["fps_cap"])
                new = (1000 if sign < 0 else 0) if cur == 0 else cur + 10 * sign
                new = 0 if new > config.FPS_MAX else max(config.FPS_MIN, new) if new else 0
                self.cfg_change("fps_cap", value=new)
            self._num_row(0.14, "Max FPS (0 = unlimited)", "fps_cap", str(int(c["fps_cap"])), "0123456789",
                          lambda: fps_step(-1), lambda: fps_step(1), xm=xm, w=0.15)
            label(self.ui, "Effects", -0.82, 0.07, 0.95, TEXT, origin=(-0.5, 0))
            for j, lv in enumerate(config.EFFECTS):
                sel = c["effects"] == lv
                self.btn(lv.capitalize(), xm + j * 0.125, 0.07, 0.115, 0.042, lambda l=lv: self.cfg_change("effects", value=l),
                         col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT, size=0.9)
            label(self.ui, "AI HUD in drills (F4)", -0.82, 0.0, 0.95, TEXT, origin=(-0.5, 0))
            for j, lv in enumerate(config.AI_HUD):
                sel = c["ai_hud"] == lv
                self.btn(lv.capitalize(), xm + j * 0.125, 0.0, 0.115, 0.042, lambda l=lv: self.cfg_change("ai_hud", value=l),
                         col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT, size=0.9)
            self._row(-0.07, "Window (restart to apply)", c["window"], lambda: self.cfg_change("window", -1, choices=list(config.WINDOWS)),
                      lambda: self.cfg_change("window", 1, choices=list(config.WINDOWS)), xm=xm)
            self._row(-0.14, "Sound", "on" if c["sound"] else "off", lambda: self.cfg_change("sound", toggle=True),
                      lambda: self.cfg_change("sound", toggle=True), xm=xm)
            self._row(-0.21, "Volume", f"{int(c['volume'] * 100)}%", lambda: self.cfg_change("volume", -0.1, lo=0.0, hi=1.0, nd=1),
                      lambda: self.cfg_change("volume", 0.1, lo=0.0, hi=1.0, nd=1), xm=xm)
            self.btn("Apply values", xm + 0.12, -0.295, 0.26, 0.05, self.commit_fields, col=GOOD, tcol="#05210f")
            label(self.ui, msg or f"Type a frame rate ({config.FPS_MIN} to {config.FPS_MAX}) and press Enter.", -0.82, -0.36, 0.8,
                  mcol if msg else MUTED, origin=(-0.5, 0))
        if self.settings_tab == "graphics":
            card(self.ui, 0.53, -0.07, 0.62, 0.74, border=T.PURPLE)
            sm = self.perf.summary()
            v, r, ver = self.renderer
            label(self.ui, "Graphics check", 0.25, 0.25, 1.1, T.PURPLE, origin=(-0.5, 0))
            label(self.ui, f"Renderer: {r or 'unknown'}", 0.25, 0.19, 0.75, TEXT, origin=(-0.5, 0.5), wrap=44)
            label(self.ui, f"Last drill: {sm['fps']:.0f} fps average, {sm['p99_ms']:.0f} ms worst 1%"
                  if sm["fps"] else "Play a drill to measure your frame rate.", 0.25, 0.11, 0.75, TEXT, origin=(-0.5, 0.5),
                  wrap=44)
            tips = perf.advice(v, r, self.cfg["vsync"], sm["fps"])
            label(self.ui, "\n\n".join(tips) if tips else "No problems detected. Press F3 in a drill to see live frame times.",
                  0.25, 0.03, 0.75, GOOD if not tips else WARN, origin=(-0.5, 0.5), wrap=44)
        else:
            card(self.ui, 0.53, -0.07, 0.62, 0.74, border="#3a4d68")
            label(self.ui, "Preview", 0.25, 0.25, 0.8, MUTED, origin=(-0.5, 0))
            self.draw_crosshair(self.ui, ch, 0.53, 0.05, z=0)
            label(self.ui, "Match the cm per 360 you use in the game you want to improve in.", 0.25, -0.25, 0.75, MUTED,
                  origin=(-0.5, 0.5), wrap=44)
            self.btn("Sensitivity AI", 0.53, -0.36, 0.35, 0.055, lambda: self.show("sens"))

    def apply_crosshair(self, ch):
        for k, v in ch.items():
            self.store.update_setting(k, v, "crosshair")
        self.xh_code = ""
        self.status, self.status_col = "Crosshair preset applied.", GOOD
        self.show("settings")

    def show_xh_code(self):
        self.xh_code = crosshair_code.encode(self.store.settings()["crosshair"])
        self.status, self.status_col = "Select the code, copy it (Ctrl+A, Ctrl+C) and send it.", MUTED
        self.show("settings")

    def apply_xh_code(self):
        f = self.fields.get("xh_code")
        ch = crosshair_code.decode(f.text if f is not None else "")
        if ch is None:
            self.status, self.status_col = "That is not a valid crosshair code.", BAD
        else:
            for k, v in ch.items():
                self.store.update_setting(k, v, "crosshair")
            self.xh_code = ""
            self.status, self.status_col = "Crosshair code applied.", GOOD
        self.show("settings")

    def set_tab(self, k):
        self.commit_fields(silent=True)
        self.settings_tab = k
        self.show("settings")

    # ---------------------------------------------------------------- sensitivity AI
    def _sens_analysis(self):
        st = self.store.settings()
        sess = history.list_sessions(self.store.active_id)
        key = (self.store.active_id, len(sess), st["dpi"], st["sensitivity"], self.coach.mode, self.ai.signature)
        if self._sens_cache.get("key") != key:
            self._sens_cache = {"key": key, "out": sens_ai.analyze(self.coach, sess, self.drills, st["dpi"],
                                                                   st["sensitivity"], ai=self.ai)}
        return self._sens_cache["out"]

    def _brackets(self, cx, cy, w, h, col, arm=0.035, th=0.004, z=-0.2):
        """HUD style corner brackets around a card."""
        for sx in (-1, 1):
            for sy in (-1, 1):
                x, y = cx + sx * w / 2, cy + sy * h / 2
                flat(self.ui, x - sx * arm / 2, y, arm, th, col, 1.0, z=z)
                flat(self.ui, x, y - sy * arm / 2, th, arm, col, 1.0, z=z)

    def _chip(self, parent, x, y, w, txt, col, h=0.05, size=0.72):
        flat(parent, x, y, w + 0.004, h + 0.004, col, 0.55, z=0.5, radius=(h + 0.004) / 2)
        flat(parent, x, y, w, h, "#0b1420", 0.95, z=0.45, radius=h / 2)
        flat(parent, x, y, w, h, col, 0.20, z=0.4, radius=h / 2)
        return label(parent, txt, x, y, size, col, z=-0.1)

    def _gauge(self, cx, cy, r, cm, new_cm=None):
        """A segmented ring that shows cm per 360 on a log scale. The green zone is the common range."""
        n, lo, hi = 54, math.log(8.0), math.log(130.0)

        def frac(v):
            return max(0.0, min(1.0, (math.log(max(v, 1e-3)) - lo) / (hi - lo)))
        segs = []
        for i in range(n):
            k = i / (n - 1)
            a = -135.0 + 270.0 * k
            x, y = cx + r * math.sin(math.radians(a)), cy + r * math.cos(math.radians(a))
            in_range = sensitivity.COMMON_RANGE_CM[0] <= math.exp(lo + (hi - lo) * k) <= sensitivity.COMMON_RANGE_CM[1]
            dim = C(GOOD, 0.30) if in_range else C("#2a3a52", 0.95)
            e = Entity(parent=self.ui, model="quad", scale=(0.0062, 0.021), position=(x, y, 0.1), rotation_z=a, color=dim)
            segs.append((e, k, dim))
        mark = None
        if new_cm:
            a = -135.0 + 270.0 * frac(new_cm)
            mark = Entity(parent=self.ui, model="quad", scale=(0.011, 0.04), color=C(T.PURPLE),
                          position=(cx + (r + 0.004) * math.sin(math.radians(a)), cy + (r + 0.004) * math.cos(math.radians(a)), -0.1),
                          rotation_z=a)
        return segs, frac(cm), mark

    def s_sens(self):
        self.header("Sensitivity AI")
        out = self._sens_analysis()
        st = self.store.settings()
        msg, mcol = self.status, self.status_col
        self.status = ""
        act, rec = out["action"], out["recommended"]
        acol = {"lower": WARN, "raise": GOOD, "keep": ACCENT, "collect": MUTED}[act]
        alabel = {"lower": "LOWER YOUR SENSITIVITY", "raise": "RAISE YOUR SENSITIVITY", "keep": "KEEP YOUR SENSITIVITY",
                  "collect": "CALIBRATING"}[act]
        LX, RX, PW, TY, TH = -0.43, 0.43, 0.83, 0.11, 0.49
        top = TY + TH / 2
        lab = out.get("model_used") == "sens_advisor"
        self._chip(self.ui, -0.25, 0.435, 0.30, "SENS MODEL ONLINE" if lab else ("MODEL ONLINE" if out["model_on"] else "RULES MODE"),
                   GOOD if (lab or out["model_on"]) else WARN, h=0.044, size=0.7)

        # ---------------- left card: the player's current setup
        card(self.ui, LX, TY, PW, TH, border=ACCENT)
        self._brackets(LX, TY, PW, TH, ACCENT)
        lx0 = LX - PW / 2 + 0.04
        label(self.ui, "CURRENT SETUP", lx0, top - 0.04, 0.85, ACCENT, origin=(-0.5, 0))
        gx, gy, gr = LX - 0.215, 0.115, 0.125
        segs, f_cur, mark = self._gauge(gx, gy, gr, out["cm_360"], rec["cm_360"] if rec else None)
        cm_lbl = label(self.ui, "0", gx, gy + 0.012, 2.7, TEXT, z=-0.1)
        label(self.ui, "cm per 360", gx, gy - 0.05, 0.75, MUTED, z=-0.1)
        tx = LX - 0.04
        label(self.ui, f"{out['dpi']} DPI  x  {sens_ai.fmt_sens(out['sensitivity'])} sens", tx, 0.225, 1.0, TEXT, origin=(-0.5, 0))
        label(self.ui, f"eDPI {out['edpi']:.0f}", tx, 0.178, 1.0, WARN, origin=(-0.5, 0))
        label(self.ui, f"FOV {st['fov_h']}", tx, 0.133, 0.85, MUTED, origin=(-0.5, 0))
        label(self.ui, f"{out['n_sessions']} session(s) played at this setting", tx, 0.088, 0.75, MUTED, origin=(-0.5, 0))
        ov = out["overshoot"]
        oc = MUTED if ov is None else BAD if ov > sens_ai.OVER_HIGH else WARN if ov < sens_ai.OVER_LOW else GOOD
        chips = [(f"OVERSHOOT {ov * 100:.0f}%" if ov is not None else "OVERSHOOT --", oc),
                 (f"ACCURACY {out['accuracy'] * 100:.0f}%" if out["accuracy"] is not None else "ACCURACY --", ACCENT),
                 (f"MODEL {out['tier']}" if out["tier"] else "MODEL --", T.PURPLE if out["tier"] else MUTED)]
        for i, (txt, col) in enumerate(chips):
            self._chip(self.ui, LX - 0.27 + i * 0.27, -0.075, 0.25, txt, col, h=0.05, size=0.7)

        # ---------------- right card: the recommendation
        card(self.ui, RX, TY, PW, TH, border=T.PURPLE)
        self._brackets(RX, TY, PW, TH, T.PURPLE)
        rx0 = RX - PW / 2 + 0.04
        label(self.ui, "AI RECOMMENDATION", rx0, top - 0.04, 0.85, T.PURPLE, origin=(-0.5, 0))
        label(self.ui, alabel, rx0, 0.262, 1.15, acol, origin=(-0.5, 0))
        glow = Entity(parent=self.ui, model="quad", texture=T.glow(), scale=(0.5, 0.26), position=(rx0 + 0.16, 0.165, 0.6),
                      color=C(acol, 0.25))
        side_x = rx0 + 0.043 * len(sens_ai.fmt_sens(rec["sensitivity"]) if rec else "00.000") + 0.06
        if act == "collect":
            big_txt = f"{out['n_flicks']}/{out['min_flicks']}"
            side_x = rx0 + 0.043 * len(big_txt) + 0.06
            label(self.ui, "flick samples needed", side_x, 0.19, 0.85, MUTED, origin=(-0.5, 0))
        elif act == "keep":
            big_txt = sens_ai.fmt_sens(out["sensitivity"])
            label(self.ui, "no change needed", side_x, 0.19, 0.85, MUTED, origin=(-0.5, 0))
        else:
            big_txt = sens_ai.fmt_sens(rec["sensitivity"])
            label(self.ui, f"from {sens_ai.fmt_sens(out['sensitivity'])}", side_x, 0.19, 0.85, MUTED, origin=(-0.5, 0))
            self._chip(self.ui, side_x + 0.07, 0.14, 0.15, f"{rec['change_pct']:+.0f}%", acol, h=0.044, size=0.85)
        big = label(self.ui, big_txt, rx0, 0.165, 4.2, acol, origin=(-0.5, 0), z=-0.1)
        fill = None
        if act == "collect":
            flat(self.ui, RX - 0.02, 0.05, 0.55, 0.018, "#0c121b", 0.95, z=0.5, radius=0.009)
            fill = Entity(parent=self.ui, model="quad", color=C(ACCENT), z=0.3, scale=(0.001, 0.018),
                          position=(RX - 0.02 - 0.275, 0.05, 0.3))
            fill_w, fill_k, fill_x0, fill_y = 0.55, out["progress"], RX - 0.02 - 0.275, 0.05
            label(self.ui, "DATA", rx0, 0.05, 0.8, MUTED, origin=(-0.5, 0))
            label(self.ui, msg or "Play " + ", ".join(out["flick_drills"]) + " to unlock a suggestion.", rx0, -0.03, 0.78,
                  mcol if msg else MUTED, origin=(-0.5, 0))
        else:
            tgt = rec or {"cm_360": out["cm_360"], "edpi": out["edpi"]}
            for j, (cap, a, b) in enumerate((("cm per 360", out["cm_360"], tgt["cm_360"]), ("eDPI", out["edpi"], tgt["edpi"]))):
                yy = 0.075 - j * 0.045
                label(self.ui, cap, rx0, yy, 0.85, MUTED, origin=(-0.5, 0))
                label(self.ui, f"{a:.0f}" if cap == "eDPI" else f"{a:.1f}", rx0 + 0.27, yy, 1.05, TEXT)
                label(self.ui, "->", rx0 + 0.37, yy, 0.9, MUTED)
                label(self.ui, f"{b:.0f}" if cap == "eDPI" else f"{b:.1f}", rx0 + 0.47, yy, 1.05, acol)
            fill_w, fill_k, fill_x0, fill_y = 0.34, out["confidence"] or 0.0, RX - 0.02 - 0.17 + 0.03, -0.03
            label(self.ui, "CONFIDENCE", rx0, -0.03, 0.8, MUTED, origin=(-0.5, 0))
            flat(self.ui, fill_x0 + fill_w / 2, -0.03, fill_w, 0.018, "#0c121b", 0.95, z=0.5, radius=0.009)
            fill = Entity(parent=self.ui, model="quad", color=C(acol), z=0.3, scale=(0.001, 0.018),
                          position=(fill_x0, -0.03, 0.3))
            label(self.ui, f"{(out['confidence'] or 0) * 100:.0f}%", fill_x0 + fill_w + 0.04, -0.03, 0.95, TEXT, origin=(-0.5, 0))
            if msg:
                label(self.ui, msg, rx0, -0.06, 0.78, mcol, origin=(-0.5, 0))
        if act in ("lower", "raise"):
            self.btn("Apply to settings", rx0 + 0.19, -0.098, 0.34, 0.05, lambda s=rec["sensitivity"]: self.apply_sens(s),
                     col=GOOD, tcol="#05210f")
            self.btn("Open settings", rx0 + 0.52, -0.098, 0.25, 0.05, lambda: self.show("settings"))
        elif act == "keep":
            self.btn("Open settings", rx0 + 0.13, -0.098, 0.25, 0.05, lambda: self.show("settings"))
        else:
            self.btn("Choose a drill", rx0 + 0.13, -0.098, 0.25, 0.05, lambda: self.show("select"), col=ACCENT,
                     tcol=DARK_ON_ACCENT)

        # ---------------- bottom card: why
        BY, BH = -0.3075, 0.31
        card(self.ui, 0, BY, 1.70, BH, border="#3a4d68")
        self._brackets(0, BY, 1.70, BH, "#3a4d68")
        label(self.ui, "WHY THE AI SUGGESTS THIS", -0.80, BY + BH / 2 - 0.035, 0.85, ACCENT, origin=(-0.5, 0))
        eq = out.get("equivalents") or {}
        if eq and act != "collect":
            label(self.ui, "same feel:  " + "   |   ".join(f"{d} DPI -> {sens_ai.fmt_sens(v)}" for d, v in sorted(eq.items())),
                  0.80, BY + BH / 2 - 0.035, 0.72, MUTED, origin=(0.5, 0))
        groups = []
        tone_col = {"good": GOOD, "warn": WARN, "bad": BAD, "info": ACCENT}
        reasons = [r for r in out["reasons"] if r[1] != "NOTE"][:4]
        for i, (tone, tag, text) in enumerate(reasons):
            yy = BY + BH / 2 - 0.09 - i * 0.054
            g = Entity(parent=self.ui, enabled=False)
            self._chip(g, -0.735, yy, 0.13, tag, tone_col[tone], h=0.036, size=0.6)
            label(g, text, -0.655, yy, 0.74, TEXT, origin=(-0.5, 0))
            groups.append(g)
        label(self.ui, "A suggestion is a starting point to test for a few sessions, not an optimal value. "
              "Preference varies a lot.", -0.80, BY - BH / 2 + 0.022, 0.62, MUTED, origin=(-0.5, 0))

        # ---------------- scan-in animation
        scan = Entity(parent=self.ui, model="quad", scale=(1.72, 0.006), position=(0, top, -0.3), color=C(ACCENT, 0.7))
        state = {"t": 0.0}
        cm_target = out["cm_360"]

        def ease(k):
            return 1 - (1 - max(0.0, min(1.0, k))) ** 3

        def run(dt):
            state["t"] += dt
            t = state["t"]
            kg = ease(t / 1.0)
            lit_to = f_cur * kg
            for e, k, dim in segs:
                e.color = (C(ACCENT) if k <= lit_to else dim)
            cm_lbl.text = f"{cm_target * ease(t / 1.0):.0f}"
            if fill is not None:
                w = max(0.001, fill_w * fill_k * ease((t - 0.2) / 0.9))
                fill.scale_x = w
                fill.x = fill_x0 + w / 2
            glow.color = C(acol, 0.22 + 0.08 * math.sin(t * 3.0))
            if mark is not None:
                mark.alpha = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(t * 5.0))
            sk = t / 0.9
            if sk <= 1.0:
                scan.y = top - TH * sk
                scan.color = C(ACCENT, 0.7 * (1 - sk * 0.6))
            else:
                scan.enabled = False
            for i, g in enumerate(groups):
                if not g.enabled and t > 0.7 + 0.22 * i:
                    g.enabled = True
        self.anim = run

    def apply_sens(self, new):
        self.store.update_setting("sensitivity", new)
        self.status, self.status_col = (f"Applied sensitivity {sens_ai.fmt_sens(new)}. Play flick drills, then scan again.", GOOD)
        self.show("sens")

    # ---------------------------------------------------------------- profile
    def s_profile(self, creating=False):
        first_run = self.store.needs_first_run()
        creating = creating or first_run
        self.header("Welcome" if first_run else ("New player" if creating else "Profile"), back=not first_run)
        if creating:
            f = self.form
            label(self.ui, "Create your player. Your name stays on this computer and is never written to logs.",
                  0, 0.30, 0.95, MUTED)
            card(self.ui, 0, 0.0, 1.2, 0.46, border=ACCENT)
            label(self.ui, "Name (or a nickname)", -0.54, 0.14, 0.95, TEXT, origin=(-0.5, 0))
            self.name_field = InputField(parent=self.ui, position=(0.14, 0.14, 0), scale=(0.62, 0.05),
                                         default_value=f["name"], character_limit=20, color=C("#0a111b"),
                                         model=T.rquad(0.62, 0.05, 0.012))
            self.name_field.highlight_color = C("#12304a")
            label(self.ui, "Your experience", -0.54, 0.04, 0.95, TEXT, origin=(-0.5, 0))
            for i, lv in enumerate(prof.LEVELS):
                sel = lv == f["level"]
                self.btn(lv, -0.20 + i * 0.27, 0.04, 0.25, 0.05, lambda l=lv: self._form_set("level", l),
                         col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)
            self.btn("Create player", 0, -0.11, 0.4, 0.075, self.create_player, col=GOOD, tcol="#05210f", size=1.1)
            return
        pl = self.store.active
        card(self.ui, 0, 0.04, 1.3, 0.56, border=ACCENT)
        lvl, into, need, rank = self.player_level()
        left = -0.60
        label(self.ui, f"Active: {pl['display_name']}", left, 0.22, 1.4, TEXT, origin=(-0.5, 0))
        label(self.ui, f"level {lvl} {rank}   |   experience: {pl['level']}", left, 0.165, 0.9, MUTED, origin=(-0.5, 0))
        bar(self.ui, left + 0.45, 0.108, 0.9, 0.014, into / need, ACCENT)
        label(self.ui, f"{into} / {need} XP", left + 0.90, 0.15, 0.7, MUTED, origin=(0.5, 0))
        label(self.ui, "Players on this computer", left, 0.055, 0.9, MUTED, origin=(-0.5, 0))
        for i, (pid, p) in enumerate(list(self.store.players.items())[:6]):
            sel = pid == self.store.active_id
            self.btn(p["display_name"], left + 0.14 + (i % 3) * 0.28, 0.0 - (i // 3) * 0.06, 0.26, 0.05,
                     lambda x=pid: (self.store.set_active(x), self.show("profile")),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)
        self.btn("+ New player", left + 1.0, 0.0, 0.28, 0.05, self.new_player_form)
        label(self.ui, "Change experience", left, -0.1, 0.9, MUTED, origin=(-0.5, 0))
        for i, lv in enumerate(prof.LEVELS):
            sel = lv == pl["level"]
            self.btn(lv, left + 0.14 + i * 0.28, -0.155, 0.26, 0.05,
                     lambda l=lv: (self.store.set_level(pl["player_id"], l), self.show("profile")),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)

    def new_player_form(self):
        self.form = {"level": "beginner", "name": "Player"}
        self.show("profile", True)

    def _form_set(self, key, value):
        try:
            self.form["name"] = self.name_field.text
        except Exception:
            pass
        self.form[key] = value
        self.show("profile", True)

    def create_player(self):
        try:
            self.form["name"] = self.name_field.text
        except Exception:
            pass
        f = self.form
        self.store.create_player(f.get("name") or "Player", f["level"], False)
        self.form = {"level": "beginner", "name": "Player"}
        if not self.store.data.get("first_run_notice_seen"):
            self.show("notice")
        else:
            self.show("menu")

    def s_notice(self):
        card(self.ui, 0, 0, 1.3, 0.62, border=WARN, z=4)
        label(self.ui, "One setting to check before you play", 0, 0.22, 1.6, TEXT, z=3)
        label(self.ui, "Turn OFF Windows 'Enhance pointer precision':\n"
              "Windows Settings > Bluetooth & devices > Mouse > Additional mouse settings > Pointer Options.\n\n"
              "With it on, the same hand movement turns the view a different amount each time,\n"
              "which makes your aim data less accurate. Also enter your real mouse DPI in Settings.",
              0, 0.04, 0.95, MUTED, z=3)
        self.btn("Got it", 0, -0.2, 0.3, 0.07, lambda: (self.store.mark_notice_seen(), self.show("menu")),
                 col=GOOD, tcol="#05210f", z=3)

    # ---------------------------------------------------------------- test and tooling hooks
    def screenshot(self, path):
        base.graphicsEngine.render_frame()  # noqa: F821
        base.graphicsEngine.render_frame()  # noqa: F821
        base.win.save_screenshot(Filename.from_os_specific(path))  # noqa: F821


def main(argv=None):
    argv = argv or []
    cfg = config.load()
    if "--novsync" in argv:
        cfg["vsync"] = False
    size, fullscreen = config.window_size(cfg)
    cap = int(cfg.get("fps_cap", 0) or 0)
    if not cfg["vsync"]:
        loadPrcFileData("", "sync-video 0")
        if cap > 0:
            loadPrcFileData("", "clock-mode limited")
            loadPrcFileData("", f"clock-frame-rate {cap}")
    kw = {"size": size} if size else {}
    app = Ursina(title="Aim Coach", borderless=False, fullscreen=fullscreen, vsync=cfg["vsync"],
                 development_mode=False, editor_ui_enabled=False, **kw)
    game = AimCoachApp(cfg)
    game.build()
    if "--selftest" in argv:
        def done():
            ok = game.screen in ("profile", "menu") and len(game.drills) == 20
            msg = ("SELFTEST " + ("OK" if ok else "FAILED") + f" screen={game.screen} drills={len(game.drills)} "
                   f"renderer={game.renderer[1]} coach={game.coach.mode} "
                   f"ai_lab={len([n for n in game.ai.models if n != 'style_scaler'])}")
            try:
                print(msg, flush=True)  # a windowed build has no console, so also write a file
            except Exception:
                pass
            try:
                with open(os.path.join(paths.data_dir(), "selftest.txt"), "w", encoding="utf-8") as f:
                    f.write(msg + "\n")
            except OSError:
                pass
            application.quit()
            os._exit(0 if ok else 1)
        invoke(done, delay=2.0)
    app.run()


if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
