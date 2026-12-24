"""A simulated player used by tests and by tools/make_sample_logs.py.

The bot turns toward the nearest target with a given skill: reaction delay, turn speed, per-target aim
error, lag behind moving targets and hand jitter. Different skill settings give clearly different logs,
so the Phase 2 pipeline can be developed before real classmates have played. It is NOT a stand-in for
real data in the final report.
"""
import math
import random

from .geometry import angles_from_vec, error_to_target


class Bot:
    def __init__(self, skill=0.5, seed=0, overshoot_bias=0.0):
        """skill in 0..1: higher = faster, steadier and more accurate.
        overshoot_bias models a sensitivity mismatch: positive = mouse faster than the
        player's natural speed, so they cross past targets and correct back (the
        evidence the sensitivity advisor acts on); negative = mouse too slow, they
        stop short and take longer to reach targets. 0 = neutral."""
        self.rng = random.Random(seed)
        self.skill = s = max(0.0, min(1.0, skill))
        self.overshoot_bias = max(-0.5, min(0.5, overshoot_bias))
        self.hold_until = -1.0
        self.yaw = 0.0
        self.pitch = 0.0
        self.turn_dps = 220 + 900 * s
        self.react_s = 0.45 - 0.30 * s
        self.lag_s = 0.02 + 0.20 * (1 - s)
        self.sigma = 0.15 + 1.8 * (1 - s)      # degrees of aim error per target
        self.jitter = 0.10 + 1.6 * (1 - s)    # degrees of hand wobble while following
        # a too-fast mouse coarsens fine control
        self.sigma_eff = self.sigma * (1.0 + 1.2 * max(0.0, self.overshoot_bias))
        self.settle_s = 0.04 + 0.20 * (1 - s)
        self.cool = 0.0
        self.seen = {}
        self.offsets = {}
        self.hist = {}
        self.on_since = {}
        self.wobble = (0.0, 0.0)
        self.was_far = True

    def _lagged(self, tid, now):
        h = self.hist.get(tid)
        if not h:
            return None
        want = now - self.lag_s
        for rec in reversed(h):
            if rec[0] <= want:
                return rec[1:]
        return h[0][1:]

    def _velocity(self, tid):
        h = self.hist.get(tid)
        if not h or len(h) < 2:
            return (0.0, 0.0)
        t1, x1, y1, _ = h[-1]
        for rec in reversed(h):
            if t1 - rec[0] >= 0.1:
                dt = t1 - rec[0]
                return ((x1 - rec[1]) / dt, (y1 - rec[2]) / dt)
        return (0.0, 0.0)

    def step(self, session, dt):
        """Move the view and maybe shoot. Returns (yaw, pitch)."""
        now = session.t / 1000.0
        for c in session.targets:
            h = self.hist.setdefault(c.id, [])
            h.append((now, c.x, c.y, c.z))
            while len(h) > 2 and h[1][0] < now - 1.0:
                h.pop(0)
            self.seen.setdefault(c.id, now)
        pick, best = None, None
        for c in session.targets:
            if not c.correct or now - self.seen[c.id] < self.react_s:
                continue
            ang = error_to_target(self.yaw, self.pitch, c.pos)[2]
            if best is None or ang < best:
                pick, best = c, ang
        if pick is not None:
            if pick.id not in self.offsets:
                self.offsets[pick.id] = (self.rng.gauss(0, self.sigma_eff), self.rng.gauss(0, self.sigma_eff))
            lag = self._lagged(pick.id, now) or pick.pos
            vx, vy = self._velocity(pick.id)
            lead = self.lag_s * (0.1 + 0.8 * self.skill)  # skilled players lead moving targets
            lag = (lag[0] + vx * lead, lag[1] + vy * lead, lag[2])
            ty, tp = angles_from_vec(lag)
            wy, wp = self.wobble
            wy = 0.9 * wy + self.rng.gauss(0, self.jitter) * 0.3
            wp = 0.9 * wp + self.rng.gauss(0, self.jitter) * 0.3
            self.wobble = (wy, wp)
            oy, op = self.offsets[pick.id] if session.can_shoot else (0.0, 0.0)
            ws = 1.0 if not session.can_shoot else 0.15
            aim_y, aim_p = ty + oy + wy * ws, tp + op + wp * ws
            ey, ep = aim_y - self.yaw, aim_p - self.pitch
            n = math.hypot(ey, ep)
            if n > 1e-9:
                k = min(1.0, self.turn_dps * dt / n)
                slow = 1.0 - max(0.0, -self.overshoot_bias)  # too-slow mouse approaches sluggishly
                if self.hold_until > now:
                    dy = dp = 0.0        # stopped short of the target: holding position
                else:
                    if self.hold_until >= 0.0:
                        self.hold_until = -1.0
                        self.was_far = False  # regroup finished: approach normally now
                    if k >= 1.0 and self.overshoot_bias < 0 and self.was_far:
                        self.hold_until = now + (-self.overshoot_bias) * 0.6
                        dy = dp = 0.0    # halt at the stop-short point, then regroup
                    else:
                        dy, dp = ey * k * slow, ep * k * slow
                        if k >= 1.0 and self.overshoot_bias > 0 and self.was_far:
                            # too-fast mouse: one clean crossing past the aim point on the
                            # first approach, then correction - the overshoot signature
                            over = self.overshoot_bias * 2.5
                            dy += over if ey > 0 else -over
                            dp += over if ep > 0 else -over
                self.yaw += dy
                self.pitch += dp
                self.was_far = n > 2.0
            self.cool -= dt
            if session.can_shoot:
                if n < 0.4:
                    self.on_since.setdefault(pick.id, now)
                else:
                    self.on_since.pop(pick.id, None)
                if self.cool <= 0 and pick.id in self.on_since and now - self.on_since[pick.id] >= self.settle_s:
                    res = session.shoot(self.yaw, self.pitch)
                    self.cool = 0.10 + 0.25 * (1 - self.skill)
                    if res and not res["hit"]:
                        self.offsets[pick.id] = (self.rng.gauss(0, self.sigma_eff * 0.6), self.rng.gauss(0, self.sigma_eff * 0.6))
                        self.on_since.pop(pick.id, None)
        else:
            self.yaw += self.rng.gauss(0, 0.04)
        self.pitch = max(-89.0, min(89.0, self.pitch))
        return self.yaw, self.pitch


def play(session, bot, fps=120.0, max_seconds=400.0):
    """Run a whole session with a bot at a fixed frame rate. Returns the session."""
    dt = 1.0 / fps
    elapsed = 0.0
    while session.phase != "finished" and elapsed < max_seconds:
        yaw, pitch = bot.step(session, dt) if session.phase == "running" else (bot.yaw, bot.pitch)
        session.update(dt, yaw, pitch)
        elapsed += dt
    return session
