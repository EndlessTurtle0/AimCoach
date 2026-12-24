"""Screens for the AI insights: Insights (overview, weak spots, badges), the post-drill AI timeline, and the
animated extras on the main menu (coach orb, tips, rotating ring). Mixed into AimCoachApp."""
import math

from ursina import Entity, Mesh, Vec3, application  # noqa: F401

from . import history, insights, report, rules
from . import drills as drillmod
from . import theme as T
from .theme import ACCENT, BAD, C, FAMILY_COLORS, GOOD, MUTED, PURPLE, TEXT, WARN
from .ui import bar, card, flat, label

DARK_ON_ACCENT = "#06222a"
PANEL2 = "#26344a"
RADAR_AXES = ("accuracy", "reaction", "tracking", "strafing")  # top, right, bottom, left


def _ease(k):
    k = max(0.0, min(1.0, k))
    return 1 - (1 - k) ** 3


class InsightScreens:
    # ------------------------------------------------------------------ shared drawing helpers
    def _line(self, parent, x1, y1, x2, y2, col, alpha=1.0, th=0.004, z=0.0):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        e = Entity(parent=parent, model="quad", color=C(col, alpha), scale=(max(ln, 1e-4), th),
                   position=((x1 + x2) / 2, (y1 + y2) / 2, z), rotation_z=-math.degrees(math.atan2(dy, dx)))
        return e

    def _poly_fill(self, parent, pts, col, alpha, z=0.0):
        """Filled convex polygon as a triangle fan (points in order)."""
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        verts = [Vec3(cx, cy, 0)] + [Vec3(p[0], p[1], 0) for p in pts]
        tris = [(0, i + 1, (i + 1) % len(pts) + 1) for i in range(len(pts))]
        e = Entity(parent=parent, model=Mesh(vertices=verts, triangles=tris, mode="triangle"), color=C(col, alpha), z=z)
        e.double_sided = True
        return e

    def _polyline(self, parent, pts, col, alpha=1.0, th=0.004, z=0.0, dashed=False):
        for i in range(len(pts) - 1):
            if dashed and i % 2:
                continue
            self._line(parent, *pts[i], *pts[i + 1], col, alpha, th, z)

    def _insights(self):
        sess = history.list_sessions(self.store.active_id)
        key = (self.store.active_id, len(sess), self.coach.mode, self.ai.signature)
        if self._insight_cache.get("key") != key:
            self._insight_cache = {"key": key, "data": insights.build_all(self.coach, sess, self.drills, self.store.active,
                                                                        ai=self.ai)}
        return self._insight_cache["data"]

    def _train(self, drill_id):
        if drill_id:
            try:
                self.start_drill(drill_id, self.coach_preset(drill_id))
            except Exception:  # never crash the menu because of a hint button
                self.start_drill(drill_id, "P3")

    # ------------------------------------------------------------------ radar chart
    def _radar(self, cx, cy, r, ratings, earlier):
        """Spider chart of the four skills. Returns the root entity so the caller can animate its scale."""
        root = Entity(parent=self.ui, position=(cx, cy, -0.2))
        ang = {k: math.radians(90 - 90 * i) for i, k in enumerate(RADAR_AXES)}  # top, right, bottom, left

        def pt(k, v):
            return (math.cos(ang[k]) * r * v / 100.0, math.sin(ang[k]) * r * v / 100.0)
        for ring in (25, 50, 75, 100):
            pts = [pt(k, ring) for k in RADAR_AXES]
            self._polyline(root, pts + [pts[0]], "#3a4d68", 0.8 if ring == 100 else 0.45, 0.003 if ring < 100 else 0.004)
        for k in RADAR_AXES:
            self._line(root, 0, 0, *pt(k, 100), "#3a4d68", 0.5, 0.003)
        if earlier and len(earlier) == 4:
            pts = [pt(k, earlier[k]) for k in RADAR_AXES]
            self._polyline(root, pts + [pts[0]], MUTED, 0.9, 0.003, dashed=True)
        if ratings:
            vals = {k: ratings.get(k, 0.0) for k in RADAR_AXES}
            pts = [pt(k, max(vals[k], 3.0)) for k in RADAR_AXES]
            self._poly_fill(root, pts, ACCENT, 0.30, z=0.05)
            self._polyline(root, pts + [pts[0]], ACCENT, 1.0, 0.006, z=-0.05)
            for k, p in zip(RADAR_AXES, pts):
                Entity(parent=root, model="circle", scale=0.016, position=(p[0], p[1], -0.1), color=C(FAMILY_COLORS[k]))
        return root

    # ------------------------------------------------------------------ Insights screen
    def s_insights(self):
        self.header("Insights")
        data = self._insights()
        tab = self.insight_tab
        for i, (key, name) in enumerate((("overview", "Overview"), ("weak", "Weak spots"), ("badges", "Badges"))):
            sel = key == tab
            self.btn(name, -0.62 + i * 0.30, 0.325, 0.28, 0.05, lambda k=key: self._set_insight_tab(k),
                     col=ACCENT if sel else PANEL2, tcol=DARK_ON_ACCENT if sel else TEXT)
        self.btn("Export report", 0.66, 0.325, 0.30, 0.05, self.export_report, col=PANEL2, tcol=WARN)
        msg, mcol = self.status, self.status_col
        self.status = ""
        if msg:
            label(self.ui, msg, 0.5, 0.272, 0.72, mcol, origin=(0.5, 0))
        if tab == "overview":
            self._tab_overview(data)
        elif tab == "weak":
            self._tab_weak(data)
        else:
            self._tab_badges(data)

    def _set_insight_tab(self, k):
        self.insight_tab = k
        self.show("insights")

    # ---- overview
    def _tab_overview(self, d):
        LX, RX, PW = -0.43, 0.43, 0.83
        card(self.ui, LX, -0.09, PW, 0.70, border=ACCENT)
        label(self.ui, "SKILL RADAR", LX - PW / 2 + 0.04, 0.22, 0.85, ACCENT, origin=(-0.5, 0))
        st_ = d.get("style")
        if st_:
            self._chip(self.ui, LX + PW / 2 - 0.15, 0.22, 0.26, "STYLE: " + st_["name"].upper(), T.PURPLE, h=0.04, size=0.62)
        label(self.ui, d.get("ai_summary", ""), 0.0, -0.487, 0.55, MUTED)
        r = 0.20
        cy = -0.04
        root = self._radar(LX, cy, r, d["ratings"], d["earlier"])
        for k, (dx, dy, org) in zip(RADAR_AXES, ((0, 1.18, (0, 0)), (1.22, 0, (-0.5, 0)), (0, -1.2, (0, 0)),
                                                 (-1.22, 0, (0.5, 0)))):
            v = d["ratings"].get(k)
            label(self.ui, f"{k}  {v:.0f}" if v is not None else f"{k}  -", LX + dx * r, cy + dy * r, 0.85,
                  FAMILY_COLORS[k], origin=org, z=-0.3)
        flat(self.ui, LX - 0.30, -0.335, 0.03, 0.006, ACCENT, 1.0, z=-0.2)
        label(self.ui, "now", LX - 0.275, -0.335, 0.7, MUTED, origin=(-0.5, 0))
        flat(self.ui, LX - 0.20, -0.335, 0.03, 0.004, MUTED, 0.9, z=-0.2)
        label(self.ui, "before your last 5 sessions", LX - 0.175, -0.335, 0.7, MUTED, origin=(-0.5, 0))
        ov = d["overall"]
        ovl = label(self.ui, "Overall -" if ov is None else "Overall 0", LX - PW / 2 + 0.04, -0.395, 1.5, ACCENT,
                    origin=(-0.5, 0))
        if ov is not None:
            label(self.ui, rules.tier_from_rating(ov), LX + PW / 2 - 0.04, -0.395, 1.1, TEXT, origin=(0.5, 0))
        # forecast card
        card(self.ui, RX, 0.09, PW, 0.34, border=PURPLE)
        rx0 = RX - PW / 2 + 0.04
        label(self.ui, "PROGRESS FORECAST", rx0, 0.235, 0.85, PURPLE, origin=(-0.5, 0))
        plat = d["plateau"]
        pc = {"rising": GOOD, "plateau": WARN, "declining": BAD, "unknown": MUTED}[plat["state"]]
        self._chip(self.ui, RX + PW / 2 - 0.12, 0.235, 0.18, plat["state"].upper(), pc, h=0.04, size=0.65)
        fc = d["forecast"]
        line_els = []
        if fc is None:
            label(self.ui, f"Play at least 5 sessions to unlock the forecast ({d['n_sessions']} so far).", RX, 0.10, 0.9,
                  MUTED, wrap=70)
        else:
            x0, w, y0, h = RX - 0.36, 0.72, 0.0, 0.17
            ser = fc["series"]
            n = len(ser)
            total = n + fc["horizon"]
            X = lambda i: x0 + w * i / max(1, total - 1)
            Y = lambda v: y0 + h * v / 100.0
            for v in (0, 50, 100):
                flat(self.ui, RX, Y(v), w, 0.002, "#3a4d68", 0.5, z=0.6)
                label(self.ui, str(v), x0 - 0.015, Y(v), 0.55, MUTED, origin=(0.5, 0))
            pts = [(X(i), Y(v)) for i, v in enumerate(ser)]
            self._polyline(self.ui, pts, ACCENT, 1.0, 0.005, z=0.3)
            ex, ey = X(n - 1 + fc["horizon"]), Y(fc["projected"])
            band = [(pts[-1][0], pts[-1][1]), (ex, Y(fc["high"])), (ex, Y(fc["low"]))]
            self._poly_fill(self.ui, band, PURPLE, 0.28, z=0.4)
            self._polyline(self.ui, [pts[-1], (ex, ey)], PURPLE, 1.0, 0.005, z=0.3, dashed=False)
            Entity(parent=self.ui, model="circle", scale=0.014, position=(ex, ey, 0.2), color=C(PURPLE))
            label(self.ui, f"now {fc['now']:.0f}   in {fc['horizon']} sessions about {fc['projected']:.0f} "
                  f"(range {fc['low']:.0f} to {fc['high']:.0f})", rx0, 0.19, 0.8, TEXT, origin=(-0.5, 0))
            label(self.ui, "a straight-line trend of your session ratings, not a promise", rx0, -0.045, 0.62, MUTED,
                  origin=(-0.5, 0))
        # plan card
        card(self.ui, RX, -0.275, PW, 0.34, border=GOOD)
        label(self.ui, "TODAY'S PLAN", rx0, -0.14, 0.85, GOOD, origin=(-0.5, 0))
        plan = d["plan"]
        for i, p in enumerate(plan[:3]):
            yy = -0.205 - i * 0.082
            self._chip(self.ui, rx0 + 0.07, yy, 0.13, p["role"], FAMILY_COLORS[p["skill"]], h=0.036, size=0.6)
            label(self.ui, f"{p['name']}  {p['preset']}", rx0 + 0.15, yy + 0.012, 1.0, FAMILY_COLORS[p["skill"]],
                  origin=(-0.5, 0))
            label(self.ui, p["reason"], rx0 + 0.15, yy - 0.018, 0.62, MUTED, origin=(-0.5, 0))
            ex = p.get("expected")
            if ex:
                label(self.ui, f"expected {ex['pred'] * 100:.0f}%", RX + PW / 2 - 0.205, yy + 0.012, 0.7, T.PURPLE, origin=(0.5, 0))
                label(self.ui, f"+/- {ex['band'] * 100:.0f} (90%)", RX + PW / 2 - 0.205, yy - 0.014, 0.55, MUTED, origin=(0.5, 0))
            self.btn("Start", RX + PW / 2 - 0.10, yy, 0.14, 0.046, lambda did=p["drill_id"], pr=p["preset"]:
                     self.start_drill(did, pr), col=ACCENT, tcol=DARK_ON_ACCENT, size=0.9)
        if not plan:
            label(self.ui, "Play a drill and the coach will build a plan.", RX, -0.275, 0.9, MUTED)
        # animation: radar grows in, overall counts up, orb pulses
        state = {"t": 0.0}
        root.scale = 0.01

        def run(dt):
            state["t"] += dt
            k = _ease(state["t"] / 0.9)
            root.scale = max(0.01, k)
            if ov is not None:
                ovl.text = f"Overall {ov * k:.0f}"
        self.anim = run

    # ---- weak spots
    def _tab_weak(self, d):
        LX, RX, PW = -0.43, 0.43, 0.83
        card(self.ui, LX, -0.09, PW, 0.70, border=WARN)
        lx0 = LX - PW / 2 + 0.04
        label(self.ui, "WEAK SPOTS", lx0, 0.22, 0.85, WARN, origin=(-0.5, 0))
        weak = d["weak"]
        if not weak:
            label(self.ui, "No clear weak spot yet. Keep playing: the coach needs\nabout 8 shooting sessions to see patterns.",
                  lx0, 0.15, 0.9, MUTED, origin=(-0.5, 0.5))
        for i, f in enumerate(weak[:4]):
            yy = 0.15 - i * 0.12
            col = BAD if f["severity"] > 0.66 else WARN if f["severity"] > 0.33 else ACCENT
            flat(self.ui, lx0 + 0.004, yy - 0.02, 0.006, 0.085, col, 1.0, z=0.3)
            label(self.ui, f["title"], lx0 + 0.025, yy + 0.02, 1.0, col, origin=(-0.5, 0))
            label(self.ui, f["detail"], lx0 + 0.025, yy - 0.005, 0.66, TEXT, origin=(-0.5, 0.5), wrap=58)
            if f.get("drill_id"):
                self.btn("Train", LX + PW / 2 - 0.09, yy + 0.005, 0.13, 0.05,
                         lambda did=f["drill_id"]: self._train(did), col=ACCENT, tcol=DARK_ON_ACCENT, size=0.9)
        if len(weak) <= 1:
            label(self.ui, "The coach checks where your misses land, how you do on near and far\ntargets, and which skill is lowest. More shooting sessions give sharper results.",
                  lx0, -0.12, 0.72, MUTED, origin=(-0.5, 0.5))
        flat(self.ui, LX, -0.285, PW - 0.08, 0.002, "#3a4d68", 0.8, z=0.5)
        tr, fa = d["plateau"], d["fatigue"]
        label(self.ui, "TREND", lx0, -0.325, 0.72, MUTED, origin=(-0.5, 0))
        label(self.ui, tr["advice"], lx0 + 0.10, -0.325, 0.72, {"rising": GOOD, "plateau": WARN, "declining": BAD,
                                                              "unknown": MUTED}[tr["state"]], origin=(-0.5, 0))
        label(self.ui, "STAMINA", lx0, -0.375, 0.72, MUTED, origin=(-0.5, 0))
        if fa["ratio"] is None:
            label(self.ui, "Needs 3 sessions of 30 s or longer.", lx0 + 0.10, -0.375, 0.72, MUTED, origin=(-0.5, 0))
        else:
            label(self.ui, f"You get {fa['ratio'] * 100:.0f}% as many kills late in a session as early on"
                  + (" (tiring)." if fa["tired"] else " (steady)."), lx0 + 0.10, -0.375, 0.72,
                  WARN if fa["tired"] else GOOD, origin=(-0.5, 0))
        # what the model looks at
        card(self.ui, RX, -0.09, PW, 0.70, border=ACCENT)
        rx0 = RX - PW / 2 + 0.04
        label(self.ui, "WHAT THE SKILL MODEL LOOKS AT", rx0, 0.22, 0.85, ACCENT, origin=(-0.5, 0))
        ex = d["explain"]
        if ex is None:
            label(self.ui, "The trained model is not loaded, so the coach is using\nits rule-based rating instead.",
                  rx0, 0.15, 0.9, MUTED, origin=(-0.5, 0.5))
        else:
            label(self.ui, f"Latest session read as {ex['tier']}  ({ex['confidence'] * 100:.0f}% sure)", rx0, 0.16, 1.0,
                  TEXT, origin=(-0.5, 0))
            mx = max(r["importance"] for r in ex["rows"]) or 1.0
            label(self.ui, "stat", rx0, 0.105, 0.6, MUTED, origin=(-0.5, 0))
            label(self.ui, "how much the model relies on it", rx0 + 0.27, 0.105, 0.6, MUTED, origin=(-0.5, 0))
            label(self.ui, "effect for you", RX + PW / 2 - 0.04, 0.105, 0.6, MUTED, origin=(0.5, 0))
            for i, r in enumerate(ex["rows"]):
                yy = 0.055 - i * 0.075
                label(self.ui, r["feature"].replace("_", " "), rx0, yy, 0.72, TEXT, origin=(-0.5, 0))
                bar(self.ui, rx0 + 0.43, yy, 0.22, 0.014, r["importance"] / mx, ACCENT)
                p = r["push"]
                txt, col = ("supports", GOOD) if p > 0.01 else ("against", BAD) if p < -0.01 else ("neutral", MUTED)
                label(self.ui, txt, RX + PW / 2 - 0.04, yy, 0.72, col, origin=(0.5, 0))
            label(self.ui, "Effect: how the model's confidence changes if that stat were typical. A model estimate.",
                  rx0, -0.405, 0.6, MUTED, origin=(-0.5, 0))

    # ---- badges
    def _tab_badges(self, d):
        badges = d["badges"]
        done = sum(1 for b in badges if b["unlocked"])
        label(self.ui, f"{done} / {len(badges)} unlocked", -0.85, 0.272, 0.95, GOOD if done else MUTED, origin=(-0.5, 0))
        for i, b in enumerate(badges):
            col, row = i % 4, i // 4
            x, y = -0.645 + col * 0.43, 0.12 - row * 0.235
            card(self.ui, x, y, 0.40, 0.21, border=GOOD if b["unlocked"] else "#3a4d68", alpha=0.95 if b["unlocked"] else 0.7)
            Entity(parent=self.ui, model="circle", scale=0.05, position=(x - 0.145, y + 0.02, -0.1),
                   color=C(GOOD if b["unlocked"] else "#2a3a52"))
            label(self.ui, "OK" if b["unlocked"] else "--", x - 0.145, y + 0.02, 0.9, "#05210f" if b["unlocked"] else MUTED,
                  z=-0.3)
            label(self.ui, b["name"], x - 0.09, y + 0.055, 1.0, TEXT if b["unlocked"] else MUTED, origin=(-0.5, 0))
            label(self.ui, b["desc"], x - 0.09, y + 0.018, 0.6, MUTED, origin=(-0.5, 0.5), wrap=30)
            bar(self.ui, x, y - 0.065, 0.34, 0.014, b["progress"], GOOD if b["unlocked"] else ACCENT)
            label(self.ui, "unlocked" if b["unlocked"] else f"{b['progress'] * 100:.0f}%", x + 0.17, y - 0.088, 0.6,
                  GOOD if b["unlocked"] else MUTED, origin=(0.5, 0))

    def export_report(self):
        try:
            sess = history.list_sessions(self.store.active_id)
            path = report.write_report(self.store.active, sess, self._insights(), self.drills, self.store.settings(),
                                       self._sens_analysis() if hasattr(self, "_sens_analysis") else None)
            self.status, self.status_col = f"Report saved: {path}", GOOD
        except OSError as e:
            self.status, self.status_col = f"Could not save the report ({e.__class__.__name__})", BAD
        self.show("insights")

    # ------------------------------------------------------------------ main-menu extras
    def _menu_extras(self):
        """Rotating ring behind the title, a coach orb and a rotating tip. Insights load on the first frame."""
        ring = Entity(parent=self.ui, model="quad", texture=T.ring(size=256, thickness=0.02), scale=0.62,
                      position=(-0.46, 0.22, 3), color=C(ACCENT, 0.16))
        ring2 = Entity(parent=self.ui, model="quad", texture=T.ring(size=256, thickness=0.01), scale=0.48,
                       position=(-0.46, 0.22, 3), color=C(PURPLE, 0.16))
        glow = Entity(parent=self.ui, model="quad", texture=T.glow(), scale=0.12, position=(-0.64, -0.435, 0.5),
                      color=C(WARN, 0.6))
        orb = Entity(parent=self.ui, model="circle", scale=0.022, position=(-0.64, -0.435, 0.3), color=C(WARN))
        tip = label(self.ui, "coach is scanning your history...", -0.60, -0.435, 0.66, MUTED, origin=(-0.5, 0), wrap=46)
        state = {"t": 0.0, "tips": None, "i": 0, "next": 0.0}

        def run(dt):
            state["t"] += dt
            t = state["t"]
            ring.rotation_z += 6 * dt
            ring2.rotation_z -= 9 * dt
            if state["tips"] is None and t > 0.15:
                d = self._insights()
                state["tips"] = d["tips"]
                col = WARN if d["n_sessions"] == 0 else (PURPLE if d["plateau"]["state"] in ("plateau", "declining")
                                                         else GOOD)
                state["col"] = col
                orb.color, glow.color = C(col), C(col, 0.6)
            pulse = 1.0 + 0.12 * math.sin(t * (6.0 if state["tips"] is None else 2.5))
            orb.scale = 0.022 * pulse
            glow.scale = 0.12 * pulse
            if state["tips"] and t >= state["next"]:
                tip.text = state["tips"][state["i"] % len(state["tips"])]
                tip.color = C(TEXT)
                state["i"] += 1
                state["next"] = t + 9.0
        self.anim = run

    # ------------------------------------------------------------------ AI timeline (after a drill)
    def s_timeline(self):
        L = self.last
        live = (L or {}).get("live")
        d = L["drill"]
        self.header(f"AI timeline: {d['name']} ({L['preset']})", back=False)
        self.btn("Back to results", 0.66, 0.43, 0.3, 0.05, lambda: self.show("results"), col=PANEL2)
        tl = live["timeline"] if live else []
        if len(tl) < 5:
            label(self.ui, "This drill was too short for a timeline.", 0, 0, 1.2, MUTED)
            return
        t_end = max(x["t"] for x in tl) / 1000.0
        events = live["events"]
        ev_col = {"tilt": BAD, "fatigue": WARN, "streak": GOOD, "ahead": ACCENT}

        def chart(cx, cy, w, h, title, series, ymax, unit=""):
            card(self.ui, cx, cy, w, h, border="#3a4d68")
            label(self.ui, title, cx - w / 2 + 0.03, cy + h / 2 - 0.035, 0.85, ACCENT, origin=(-0.5, 0))
            x0, y0 = cx - w / 2 + 0.07, cy - h / 2 + 0.06
            cw, chh = w - 0.12, h - 0.15
            for frac in (0, 0.5, 1.0):
                flat(self.ui, x0 + cw / 2, y0 + chh * frac, cw, 0.002, "#3a4d68", 0.5, z=0.6)
                label(self.ui, f"{ymax * frac:.0f}{unit}", x0 - 0.012, y0 + chh * frac, 0.55, MUTED, origin=(0.5, 0))
            for frac in (0, 0.5, 1.0):
                label(self.ui, f"{t_end * frac:.0f}s", x0 + cw * frac, y0 - 0.025, 0.55, MUTED)
            for name, pts, col in series:
                xy = [(x0 + cw * (t / 1000.0) / t_end, y0 + chh * max(0.0, min(1.0, v / ymax))) for t, v in pts if v is not None]
                if len(xy) > 1:
                    self._polyline(self.ui, xy, col, 1.0, 0.005, z=0.3)
            for e in events:
                ex = x0 + cw * (e["t"] / 1000.0) / t_end
                flat(self.ui, ex, y0 + chh / 2, 0.003, chh, ev_col.get(e["kind"], MUTED), 0.6, z=0.35)
            return x0, cw
        focus = [(x["t"], x["focus"]) for x in tl]
        acc = [(x["t"], None if x["acc"] is None else x["acc"] * 100) for x in tl]
        chart(-0.27, 0.135, 1.20, 0.43, "FOCUS SCORE (cyan) AND RECENT ACCURACY (grey), last 10 s each", [
            ("acc", acc, MUTED), ("focus", focus, ACCENT)], 100)
        has_ghost = any(x["ghost"] is not None for x in tl)
        raw = max(max(x["score"] for x in tl), max([x["ghost"] or 0 for x in tl])) * 1.05 or 1.0
        step = 10 ** (len(str(int(raw))) - 2)
        mx = math.ceil(raw / step) * step  # a round top value keeps the axis labels readable
        series = [("you", [(x["t"], x["score"]) for x in tl], GOOD)]
        if has_ghost:
            series.insert(0, ("best", [(x["t"], x["ghost"]) for x in tl], MUTED))
        chart(-0.27, -0.275, 1.20, 0.33, "SCORE (green)" + (" VS YOUR BEST EARLIER RUN (grey)" if has_ghost else ""),
              series, mx)
        card(self.ui, 0.60, -0.045, 0.48, 0.79, border=PURPLE)
        label(self.ui, "KEY MOMENTS", 0.60 - 0.21, 0.31, 0.85, PURPLE, origin=(-0.5, 0))
        mo = live.get("moments")
        yy = 0.25
        if mo:
            label(self.ui, f"Best stretch: {mo['best'][1] / 1000:.0f}s to {mo['best'][1] / 1000 + 10:.0f}s", 0.39, yy, 0.78,
                  GOOD, origin=(-0.5, 0))
            label(self.ui, f"focus {mo['best'][0]:.0f}", 0.39, yy - 0.03, 0.62, MUTED, origin=(-0.5, 0))
            label(self.ui, f"Toughest stretch: {mo['worst'][1] / 1000:.0f}s to {mo['worst'][1] / 1000 + 10:.0f}s", 0.39,
                  yy - 0.08, 0.78, WARN, origin=(-0.5, 0))
            label(self.ui, f"focus {mo['worst'][0]:.0f}", 0.39, yy - 0.11, 0.62, MUTED, origin=(-0.5, 0))
            yy -= 0.19
        label(self.ui, "EVENTS", 0.39, yy, 0.72, MUTED, origin=(-0.5, 0))
        for e in events[:9]:
            yy -= 0.05
            flat(self.ui, 0.395, yy, 0.012, 0.012, ev_col.get(e["kind"], MUTED), 1.0, z=0.3)
            label(self.ui, f"{e['t'] / 1000:.0f}s  {e['text']}", 0.415, yy, 0.7, TEXT, origin=(-0.5, 0))
        if not events:
            label(self.ui, "No alerts: a steady run.", 0.39, yy - 0.05, 0.72, GOOD, origin=(-0.5, 0))
        label(self.ui, "Focus score is a heuristic: accuracy, rhythm and pace.", 0.39, -0.40, 0.55, MUTED, origin=(-0.5, 0))
