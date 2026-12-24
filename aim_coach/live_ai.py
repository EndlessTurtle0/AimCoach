"""Live analysis during a drill. Cheap statistics on the last seconds of play, refreshed twice a second.

Nothing here runs a model. The numbers are heuristics (focus score, live rating, pace) and are labelled that way
on screen. `timeline` keeps one sample per second so the results screen can replay the run afterwards.
"""
import math
from collections import deque

from . import rules

WINDOW_MS = 10_000
TICK_MS = 500
FOCUS_BAD, FOCUS_OK = 40.0, 65.0


def _cv(vals):
    if len(vals) < 3:
        return None
    m = sum(vals) / len(vals)
    if m <= 0:
        return None
    return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals)) / m


def ghost_curve(shots):
    """[(t_ms, score)] from a finished session's shot events (see insights.read_shots)."""
    return [(0.0, 0.0)] + [(x["t"], x["score"]) for x in shots]


def ghost_at(curve, t):
    if not curve:
        return None
    if t >= curve[-1][0]:
        return curve[-1][1]
    lo = 0
    for i, (ct, _) in enumerate(curve):
        if ct > t:
            break
        lo = i
    (t0, s0), (t1, s1) = curve[lo], curve[min(lo + 1, len(curve) - 1)]
    return s0 if t1 == t0 else s0 + (s1 - s0) * (t - t0) / (t1 - t0)


class LiveAI:
    def __init__(self, session, ghost=None):
        self.s = session
        self.ghost = ghost
        self.shots = deque()       # (t, hit, miss_dx, miss_dy)
        self.kills = deque()       # kill times
        self.timeline = []         # one dict per second
        self.events = []           # {"t", "kind", "text"}
        self.speed = 0.0           # smoothed view speed in degrees per second
        self._last_view = None
        self._next = TICK_MS
        self._next_tl = 1000
        self._rating_hist = []     # (t, live rating)
        self._track_prev = (0.0, 0.0)
        self._track_recent = deque()
        self._alert_until = 0
        self.m = {"focus": None, "acc": None, "rhythm": None, "rating": None, "trend": 0, "pace": None,
                  "proj": None, "compass": None, "alert": "", "alert_kind": "", "kps": None, "ghost": None}
        self._last_event_t = {}

    # ---------------------------------------------------------------- feeding
    def on_shot(self, info):
        if not info:
            return
        t = self.s.t
        if info.get("hit"):
            self.kills.append(t)
        dx = dy = None
        if not info.get("hit") and info.get("yaw_err") is not None:
            dx, dy = -info["yaw_err"], -info["pitch_err"]  # a miss lands opposite to the target's error
        self.shots.append((t, bool(info.get("hit")), dx, dy))
        if info.get("streak") == 10:
            self._event("streak", "10 hit streak")

    def update(self, dt, yaw, pitch):
        """Call every frame (cheap): tracks view speed and refreshes the metrics on a timer."""
        if self._last_view is not None and dt > 0:
            d = math.hypot(yaw - self._last_view[0], pitch - self._last_view[1]) / dt
            self.speed += (min(d, 2000.0) - self.speed) * min(1.0, dt * 10.0)
        self._last_view = (yaw, pitch)
        t = self.s.t
        if self.s.phase != "running" or self.s.paused:
            return
        if t >= self._next:
            self._next = t + TICK_MS
            self._refresh(t)
        if t >= self._next_tl:
            self._next_tl = t + 1000
            m = self.m
            self.timeline.append({"t": t, "focus": m["focus"], "acc": m["acc"], "score": self.s.score,
                                  "ghost": m["ghost"], "rating": m["rating"], "kps": m["kps"]})

    # ---------------------------------------------------------------- metrics
    def _trim(self, t):
        while self.shots and self.shots[0][0] < t - WINDOW_MS:
            self.shots.popleft()
        while self.kills and self.kills[0] < t - WINDOW_MS:
            self.kills.popleft()

    def _refresh(self, t):
        s, m = self.s, self.m
        self._trim(t)
        shots = list(self.shots)
        span = max(1.0, min(WINDOW_MS, t)) / 1000.0
        kps_w = len(self.kills) / span
        kps_all = s.kills / max(1.0, t / 1000.0)
        m["kps"] = kps_w
        # accuracy in the window (tracking drills use time on target instead)
        if s.can_shoot:
            m["acc"] = (sum(1 for x in shots if x[1]) / len(shots)) if len(shots) >= 3 else None
        else:
            on, alive = s.track_on_s, s.track_alive_s
            d_on, d_al = on - self._track_prev[0], alive - self._track_prev[1]
            self._track_prev = (on, alive)
            self._track_recent.append((d_on, d_al))
            while len(self._track_recent) > 20:
                self._track_recent.popleft()
            tot_al = sum(a for _, a in self._track_recent)
            m["acc"] = (sum(o for o, _ in self._track_recent) / tot_al) if tot_al > 0.5 else None
        # rhythm: how even the time between kills is
        ks = list(self.kills)
        gaps = [b - a for a, b in zip(ks, ks[1:])]
        cv = _cv(gaps[-8:])
        m["rhythm"] = None if cv is None else max(0.0, min(1.0, 1.0 - cv / 1.2))
        # focus score: a heuristic blend of window accuracy, rhythm and speed against your own session pace
        parts, weights = [], []
        if m["acc"] is not None:
            parts.append(m["acc"]), weights.append(0.5)
        if m["rhythm"] is not None:
            parts.append(m["rhythm"]), weights.append(0.25)
        if kps_all > 0 and t > 8000:
            parts.append(max(0.0, min(1.0, kps_w / (kps_all * 1.2)))), weights.append(0.25)
        m["focus"] = (100.0 * sum(p * w for p, w in zip(parts, weights)) / sum(weights)) if weights and t > 4000 else None
        # live rating (rule-based) and its trend over the last 10 seconds
        m["rating"] = self._live_rating(t)
        if m["rating"] is not None:
            self._rating_hist.append((t, m["rating"]))
            old = [r for tt, r in self._rating_hist if tt <= t - 10000]
            m["trend"] = 0 if not old else (1 if m["rating"] - old[-1] > 2 else -1 if m["rating"] - old[-1] < -2 else 0)
        # pace against the best earlier run, and the final-score projection
        if self.ghost:
            g = ghost_at(self.ghost, t)
            m["ghost"] = g
            m["pace"] = None if g is None else s.score - g
        rate_all = s.score / max(1.0, t / 1000.0)
        remaining = max(0.0, s.duration_ms - t) / 1000.0
        m["proj"] = s.score + rate_all * remaining if t > 6000 else None
        m["compass"] = self._compass(shots)
        self._alerts(t, shots, kps_w, kps_all)

    def _live_rating(self, t):
        s = self.s
        if t < 8000:
            return None
        footer = {"accuracy": (s.hits / s.shots) if s.shots else None, "kills_per_second": s.kills / (t / 1000.0),
                  "mean_reaction_ms": (s.reaction_sum / s.kills) if s.kills else None,
                  "tracking_time_on_target_pct": (100.0 * s.track_on_s / s.track_alive_s)
                  if not s.can_shoot and s.track_alive_s > 0 else None}
        try:
            return rules.session_rating(s.drill["skill_tag"], footer, s.drill.get("preset_id", "P3"))
        except (KeyError, TypeError, ValueError, AttributeError):
            return None

    def _compass(self, shots):
        miss = [x for x in shots if not x[1] and x[2] is not None][-6:]
        if len(miss) < 3:
            return None
        dx, dy = sum(x[2] for x in miss) / len(miss), sum(x[3] for x in miss) / len(miss)
        mag = math.hypot(dx, dy)
        if mag < 0.5:
            return None
        parts = []
        if abs(dy) >= 0.4:
            parts.append("high" if dy > 0 else "low")
        if abs(dx) >= 0.4:
            parts.append("right" if dx > 0 else "left")
        return {"dx": dx, "dy": dy, "mag": mag, "text": "-".join(parts) or "centre",
                "angle": math.degrees(math.atan2(dx, dy))}

    def _event(self, kind, text, gap_ms=8000):
        t = self.s.t
        if t - self._last_event_t.get(kind, -1e9) < gap_ms:
            return False
        self._last_event_t[kind] = t
        self.events.append({"t": t, "kind": kind, "text": text})
        return True

    def _alerts(self, t, shots, kps_w, kps_all):
        m = self.m
        if t > self._alert_until:
            m["alert"], m["alert_kind"] = "", ""
        recent = shots[-3:]
        if len(recent) == 3 and not any(x[1] for x in recent) and recent[-1][0] - recent[0][0] < 1800:
            if self._event("tilt", "Three fast misses in a row"):
                m["alert"], m["alert_kind"], self._alert_until = "Slow down and reset", "warn", t + 3000
        elif t > 30000 and self.s.kills >= 8 and kps_w < 0.65 * kps_all:
            if self._event("fatigue", "Pace dropped well below your average", gap_ms=15000):
                m["alert"], m["alert_kind"], self._alert_until = "Focus dipping, breathe", "warn", t + 3500
        elif m.get("pace") is not None and m["pace"] > 0 and t > 10000:
            self._event("ahead", "Ahead of your best run", gap_ms=20000)

    # ---------------------------------------------------------------- summary for the results screen
    def moments(self):
        """Best and worst 10 second stretch by focus, from the per-second timeline."""
        tl = [x for x in self.timeline if x["focus"] is not None]
        if len(tl) < 12:
            return None
        win = 10
        best = worst = None
        for i in range(len(tl) - win + 1):
            avg = sum(x["focus"] for x in tl[i:i + win]) / win
            if best is None or avg > best[0]:
                best = (avg, tl[i]["t"])
            if worst is None or avg < worst[0]:
                worst = (avg, tl[i]["t"])
        return {"best": best, "worst": worst}
