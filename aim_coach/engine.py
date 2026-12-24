"""The drill engine. Pure Python (no graphics), so it can be tested without a window.

A Session runs one drill: countdown, spawning, target movement, shooting, scoring, pause and logging.
The graphics layer only calls update(dt, yaw, pitch) every frame and shoot(yaw, pitch) on click.

Time: self.t is the DRILL clock in milliseconds. It stops while paused, so every logged `t` excludes
paused time. Aim samples are written at exactly 100 Hz of drill time (every 10 ms).
"""
import math
import random
import time as _time

from .geometry import error_to_target, ray_hits_sphere
from .spawn import DelayPlanner, PositionPlanner, ShuffledBag

SAMPLE_MS = 10.0
COUNTDOWN_S = 3.0
MAX_DT = 0.1  # a frame longer than this is treated as 0.1 s so targets never teleport after a hitch


class Target:
    def __init__(self, tid, x, y, z, size, spawn_t, lifetime_ms, man, correct=True):
        self.id = tid
        self.x, self.y, self.z = x, y, z
        self.px, self.py = x, y  # position at the start of the frame, for sample interpolation
        self.size = size
        self.spawn_t = spawn_t
        self.lifetime_ms = lifetime_ms
        self.man = man
        self.correct = correct
        self.state = {}
        self.despawn_t = None
        self.seq = None

    @property
    def pos(self):
        return (self.x, self.y, self.z)


def _r(v, n=3):
    return round(float(v), n)


class Session:
    def __init__(self, drill, logger, header=None, rng=None, countdown_s=COUNTDOWN_S, seed=None):
        self.drill = drill
        self.log = logger
        self.seed = seed
        self.rng = rng or random.Random(seed)
        o = drill["options"]
        self.duration_ms = float(o["duration_s"]) * 1000.0
        self.max_kills = int(o.get("max_kills", 0) or 0)
        self.can_shoot = bool(o["player_can_shoot"])
        self.tcfg = drill["targets"][0]
        self.sp = drill["spawner"]
        self.hw = self.sp["width_m"] / 2.0
        self.hh = self.sp["height_m"] / 2.0
        self.dist = float(self.sp["distance_m"])
        self.mode = self.sp["mode"]
        self.order_mode = self.sp.get("order_mode")
        self.next_seq = 1
        self.planner = PositionPlanner(self.rng, self.sp["width_m"], self.sp["height_m"],
                                       self.sp.get("center_dead_zone_pct", 0.0), self.sp.get("pattern", "random"),
                                       self.sp.get("min_jump_m", 0.0))
        lo = float(self.sp.get("delay_min_s", 0.0))
        self.delays = DelayPlanner(lo, max(lo, float(self.sp.get("delay_max_s", lo))), self.rng)
        self.dir_bag = ShuffledBag([-1, 1, -1, 1], self.rng)
        self.streak = 0
        self.best_streak = 0
        self.frame_ms = []

        self.phase = "countdown"  # countdown -> running -> finished
        self.paused = False
        self.countdown = countdown_s
        self.t = 0.0
        self.targets = []
        self.pending = []  # drill-clock times (ms) at which a spawn (or a wave) is due
        self.next_id = 1
        self.next_sample = SAMPLE_MS
        self.prev_view = None
        self.last_pos = None

        self.score = 0.0
        self.shots = self.hits = self.misses = self.kills = self.timeouts = 0
        self.reaction_sum = 0.0
        self.shot_err_sum = 0.0
        self.shot_err_n = 0
        self.samp_err_sum = 0.0
        self.samp_err_n = 0
        self.track_on_s = 0.0
        self.track_alive_s = 0.0
        self.pause_total_s = 0.0
        self.kill_times = []
        self.shot_map = []  # (yaw_err, pitch_err, hit): where the shot was relative to the target
        self.result = None
        self._buf = []
        self._removed_frame = []
        self._pause_wall = None
        self._begin_wall = None
        self.rating_hint = None

        if header is not None:
            self.log.write(header, force_flush=True)

    # ------------------------------------------------------------------ public API
    def update(self, dt, yaw, pitch):
        if self.phase == "finished":
            return
        if self.paused:
            self.prev_view = None
            return
        if self.phase == "countdown":
            self.countdown -= dt
            self.prev_view = (yaw, pitch)
            if self.countdown <= 0:
                self._begin(yaw, pitch)
            return
        if len(self.frame_ms) < 60000:
            self.frame_ms.append(dt * 1000.0)
        self._run_frame(min(dt, MAX_DT), yaw, pitch)

    def pause(self):
        if self.phase == "finished" or self.paused:
            return
        self.paused = True
        self._pause_wall = _time.monotonic()
        if self.phase == "running":
            self.log.write({"type": "session_paused", "t": _r(self.t, 1)}, force_flush=True)

    def resume(self, wall_delta_s=None):
        if not self.paused:
            return
        self.paused = False
        delta = wall_delta_s if wall_delta_s is not None else _time.monotonic() - (self._pause_wall or 0)
        if self.phase == "running":
            self.pause_total_s += delta
            self.log.write({"type": "session_resumed", "t": _r(self.t, 1), "wall_delta_ms": _r(delta * 1000, 1)},
                           force_flush=True)
        self.prev_view = None

    def abandon(self):
        """Leave the drill early. The log stays valid but has no session_end line."""
        if self.phase != "finished":
            self.phase = "finished"
            self.log.close()

    def shoot(self, yaw, pitch):
        """Fire at the current view. Returns a small dict (hit, target_id) or None if nothing happened."""
        if self.phase != "running" or self.paused or not self.can_shoot:
            return None
        hit_t, hit_d = None, None
        for tg in self.targets:
            d = ray_hits_sphere(yaw, pitch, tg.pos, tg.size / 2.0)
            if d is not None and (hit_d is None or d < hit_d):
                hit_t, hit_d = tg, d
        self.shots += 1
        sc = self.tcfg["score"]
        delta = 0.0
        killed = False
        ref = hit_t if hit_t is not None else self._nearest(yaw, pitch, self.t)
        err = None
        if ref is not None:
            ye, pe, ang, dist = error_to_target(yaw, pitch, ref.pos)
            err = (ye, pe, ang, dist)
            self.shot_err_sum += ang
            self.shot_err_n += 1
        mult = 1.0
        if hit_t is not None and hit_t.correct:
            self.hits += 1
            killed = True
            reaction = self.t - hit_t.spawn_t
            self.reaction_sum += reaction
            self.kills += 1
            self.kill_times.append(self.t)
            self.streak += 1
            self.best_streak = max(self.best_streak, self.streak)
            mult = 1.0 + 0.05 * min(self.streak - 1, 20)  # combo: up to x2.0 for score only
            delta = (sc["kill"] + sc["kill"] * 0.5 * max(0.0, 1.0 - reaction / 1500.0)) * mult
        else:
            self.misses += 1
            self.streak = 0
            delta = sc.get("miss", 0)
        self.score += delta
        if err is not None:
            self.shot_map.append((err[0], err[1], killed))
        self._write({
            "type": "shot", "t": _r(self.t, 1), "hit": killed,
            "target_id": hit_t.id if killed else None,
            "hit_decoy": bool(hit_t is not None and not hit_t.correct),
            "nearest_target_id": ref.id if ref is not None else None,
            "angular_error_deg": _r(err[2]) if err else None,
            "yaw_err_deg": _r(err[0]) if err else None,
            "pitch_err_deg": _r(err[1]) if err else None,
            "distance_m": _r(err[3], 2) if err else None,
            "view_yaw_deg": _r(yaw), "view_pitch_deg": _r(pitch),
            "score_delta": _r(delta, 1), "score_total": _r(self.score, 1),
            "streak": self.streak, "multiplier": _r(mult, 2),
        })
        info = {"hit": killed, "target_id": hit_t.id if killed else None, "points": delta, "streak": self.streak,
                "decoy": bool(hit_t is not None and not hit_t.correct),
                "yaw_err": err[0] if err else None, "pitch_err": err[1] if err else None,
                "dist": err[3] if err else None}
        if hit_t is not None:
            info["pos"] = hit_t.pos
            info["size"] = hit_t.size
        if killed:
            self._remove(hit_t, "killed", self.t, reaction_ms=reaction)
            self._flush()
            if self.max_kills and self.kills >= self.max_kills:
                self._finish()
        return info

    # ------------------------------------------------------------------ live read-outs for the HUD
    @property
    def time_left_s(self):
        return max(0.0, (self.duration_ms - self.t) / 1000.0)

    @property
    def accuracy(self):
        return (self.hits / self.shots) if self.shots else None

    # ------------------------------------------------------------------ internals
    def _begin(self, yaw, pitch):
        self.phase = "running"
        self.t = 0.0
        self.prev_view = (yaw, pitch)
        self._begin_wall = _time.monotonic()
        if self.mode == "on_kill_chain":
            for _ in range(int(self.sp.get("max_alive", 1))):
                self.pending.append(self._schedule(0.0))
        else:
            self.pending.append(self._schedule(0.0))

    def _schedule(self, t_from):
        return t_from + 1000.0 * self.delays.next()

    def _write(self, ev):
        self.log.write(ev)

    def _flush(self):
        """Write this frame's buffered events in time order."""
        if self._buf:
            self._buf.sort(key=lambda e: e["t"])
            for ev in self._buf:
                self.log.write(ev)
            self._buf = []

    def _buffer(self, ev):
        self._buf.append(ev)

    def _run_frame(self, dt, yaw, pitch):
        t0 = self.t
        new_t = min(t0 + dt * 1000.0, self.duration_ms)
        dt_s = (new_t - t0) / 1000.0
        if self.prev_view is None:
            self.prev_view = (yaw, pitch)
        self._removed_frame = []
        for tg in self.targets:
            tg.px, tg.py = tg.x, tg.y

        self._spawn_due(new_t)
        for tg in list(self.targets):
            eff = min(dt_s, max(0.0, (new_t - tg.spawn_t) / 1000.0))
            self._man_step(tg, eff, new_t, yaw, pitch)
        for tg in list(self.targets):
            if tg.lifetime_ms > 0 and new_t - tg.spawn_t >= tg.lifetime_ms:
                when = min(max(tg.spawn_t + tg.lifetime_ms, t0), new_t)
                self._remove(tg, "timeout", when)

        if not self.can_shoot:
            for tg in self.targets:
                self.track_alive_s += dt_s
                if ray_hits_sphere(yaw, pitch, tg.pos, tg.size / 2.0) is not None:
                    self.track_on_s += dt_s
                    self.score += self.tcfg["score"].get("track_per_s", 0.0) * dt_s

        self._emit_samples(t0, new_t, yaw, pitch)
        self.t = new_t
        self.prev_view = (yaw, pitch)
        self._flush()
        if new_t >= self.duration_ms:
            self._finish()

    def _emit_samples(self, t0, new_t, yaw, pitch):
        py, pp = self.prev_view
        span = new_t - t0
        cands = self.targets + self._removed_frame
        while self.next_sample <= new_t + 1e-6:
            ts = self.next_sample
            a = (ts - t0) / span if span > 0 else 1.0
            vy, vp = py + (yaw - py) * a, pp + (pitch - pp) * a
            ev = {"type": "aim_sample", "t": _r(ts, 1), "yaw_deg": _r(vy), "pitch_deg": _r(vp)}
            best, best_pos, best_err = None, None, None
            for tg in cands:
                # Liveness on the log's 0.1 ms grid: raw times can differ from the written
                # (rounded) times by a float hair, and the validator reads the written order.
                # A sample may reference a target from its rounded spawn time up to (not
                # including) its rounded despawn time.
                if not tg.correct or _r(tg.spawn_t, 1) > ts:
                    continue
                if tg.despawn_t is not None and _r(tg.despawn_t, 1) <= ts:
                    continue
                x, y = tg.px + (tg.x - tg.px) * a, tg.py + (tg.y - tg.py) * a
                e = error_to_target(vy, vp, (x, y, tg.z))
                if best is None or e[2] < best_err[2]:
                    best, best_pos, best_err = tg, (x, y, tg.z), e
            if best is not None:
                ev.update({
                    "target_id": best.id,
                    "target_yaw_deg": _r(vy + best_err[0]), "target_pitch_deg": _r(vp + best_err[1]),
                    "yaw_err_deg": _r(best_err[0]), "pitch_err_deg": _r(best_err[1]),
                    "angular_error_deg": _r(best_err[2]), "distance_m": _r(best_err[3], 2),
                })
                self.samp_err_sum += best_err[2]
                self.samp_err_n += 1
            self._buffer(ev)
            self.next_sample += SAMPLE_MS

    # ---- spawning
    def _spawn_due(self, new_t):
        while self.pending:
            due = min(self.pending)
            if due > new_t:
                break
            self.pending.remove(due)
            if self.mode == "on_kill_chain":
                if len(self.targets) < int(self.sp.get("max_alive", 1)):
                    self._spawn_one(due)
            elif self.mode == "interval":
                if len(self.targets) < int(self.sp.get("max_alive", 1)):
                    self._spawn_one(due)
                self.pending.append(self._schedule(due))
            elif self.mode == "grid":
                self._spawn_grid(due)
            elif self.mode == "wave":
                self._spawn_wave(due)

    def _choose_pos(self, size, others=None):
        return self.planner.next(size, self.targets if others is None else others, self.last_pos, self.kills)

    def _new_target(self, t, x, y, correct=True, seq=None):
        c = self.tcfg
        tg = Target(f"target-{self.next_id:06d}", x, y, self.dist, c["size_m"], t,
                    c["lifetime_s"] * 1000.0, dict(c["maneuver"]), correct)
        self.next_id += 1
        tg.seq = seq
        self.last_pos = (x, y)
        self._man_init(tg, t)
        self.targets.append(tg)
        self._buffer({
            "type": "target_spawn", "t": _r(t, 1), "target_id": tg.id,
            "x": _r(tg.x), "y": _r(tg.y), "z": _r(tg.z), "size_m": _r(tg.size),
            "maneuver": tg.man["type"], "speed_mps": tg.man.get("speed_mps", 0.0),
            "lifetime_s": c["lifetime_s"], "correct": correct,
            **({"seq": seq} if seq is not None else {}),
        })
        return tg

    def _spawn_one(self, t):
        size = self.tcfg["size_m"]
        mtype = self.tcfg["maneuver"]["type"]
        if mtype in ("path", "orbit", "patrol", "reactive"):
            x = y = 0.0
        else:
            x, y = self._choose_pos(size)
        self._new_target(t, x, y)

    def _spawn_grid(self, t):
        cols, rows = int(self.sp.get("grid_cols", 3)), int(self.sp.get("grid_rows", 2))
        size = self.tcfg["size_m"]
        lim_x, lim_y = max(0.0, self.hw - size / 2), max(0.0, self.hh - size / 2)
        for r in range(rows):
            for c in range(cols):
                x = -self.hw + (c + 0.5) * (2 * self.hw / cols)
                y = -self.hh + (r + 0.5) * (2 * self.hh / rows)
                self._new_target(t, max(-lim_x, min(lim_x, x)), max(-lim_y, min(lim_y, y)))

    def _spawn_wave(self, t):
        n = int(self.sp.get("wave_size", 4))
        size = self.tcfg["size_m"]
        if self.order_mode == "sequence":
            self.next_seq = 1
            placed = []
            for i in range(n):
                x, y = self.planner.next(size, placed, self.last_pos, self.kills)
                tg = self._new_target(t, x, y, correct=(i == 0), seq=i + 1)
                tg.px, tg.py = x, y
                placed = list(self.targets)
            return
        good = self.rng.randrange(n)
        placed = []
        for i in range(n):
            x, y = self.planner.next(size, placed, self.last_pos, self.kills)
            tg = self._new_target(t, x, y, correct=(i == good))
            tg.px, tg.py = x, y
            placed = list(self.targets)

    # ---- removal
    def _remove(self, tg, reason, t_ev, reaction_ms=None):
        if tg not in self.targets:
            return
        self.targets.remove(tg)
        tg.despawn_t = t_ev
        self._removed_frame.append(tg)
        self.last_pos = (tg.x, tg.y)
        ev = {"type": "target_despawn", "t": _r(t_ev, 1), "target_id": tg.id, "reason": reason}
        if reaction_ms is not None:
            ev["reaction_ms"] = _r(reaction_ms, 1)
        if self.phase == "running" and reason != "killed":
            self._buffer(ev)
        else:
            self._write(ev)
        if reason == "timeout" and tg.correct:
            self.timeouts += 1
            self.streak = 0
            self.score -= self.tcfg["score"].get("timeout_penalty", 0.0)
        if reason in ("ended", "cleared"):
            return
        if self.mode == "on_kill_chain":
            self.pending.append(self._schedule(t_ev))
        elif self.mode == "grid":
            if not self.targets:
                self.pending.append(self._schedule(t_ev))
        elif self.mode == "wave":
            if self.order_mode == "sequence":
                if reason == "killed":
                    self.next_seq += 1
                    for o in self.targets:
                        o.correct = (o.seq == self.next_seq)
                    if not self.targets:
                        self.pending.append(self._schedule(t_ev))
                elif tg.correct:
                    for other in list(self.targets):
                        self._remove(other, "cleared", t_ev)
                    self.pending.append(self._schedule(t_ev))
            elif tg.correct:
                for other in list(self.targets):
                    self._remove(other, "cleared", t_ev)
                self.pending.append(self._schedule(t_ev))

    # ---- movement
    def _man_init(self, tg, t):
        m, st, rng = tg.man, tg.state, self.rng
        typ = m["type"]
        if typ in ("strafe", "hop"):
            st["dir"] = self.dir_bag.draw()
            st["turns"] = DelayPlanner(m.get("turn_min_s", 0.8), m.get("turn_max_s", 1.6), rng)
            st["next_turn"] = t + 1000 * st["turns"].next()
            if typ == "hop":
                st["y0"] = -0.3 * self.hh
                st["hop_t"] = rng.uniform(0.0, m.get("hop_period_s", 1.2))
                tg.y = st["y0"]
        elif typ == "bounce":
            st["sectors"] = ShuffledBag(range(8), rng)
            st["turns"] = DelayPlanner(m.get("turn_min_s", 1.5), m.get("turn_max_s", 3.0), rng, bins=4)
            st["next_turn"] = t + 1000 * st["turns"].next()
            self._bounce_heading(tg)
        elif typ == "blink":
            st["next_blink"] = t + 1000 * m.get("blink_interval_s", 1.4)
        elif typ == "dodge":
            st["cool_until"] = t
            st["dodge_left"] = 0.0
            st["dodge_dir"] = 1
        elif typ == "orbit":
            st["phase"] = rng.uniform(0, 2 * math.pi)
        elif typ == "path":
            st["a"], st["b"] = rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi)
        elif typ == "reactive":
            st["a"], st["b"] = rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi)
            st["on"], st["burst"], st["sign"] = 0.0, 0.0, 1
        elif typ == "patrol":
            st["dir"] = self.dir_bag.draw()
            st["s"] = rng.uniform(-0.5, 0.5) * m.get("amplitude_x_m", 3.0)
            st["mult"] = 1.0
            st["changes"] = DelayPlanner(0.8, 2.0, rng)
            st["next_change"] = t + 1000 * st["changes"].next()
            st["y0"] = rng.uniform(-0.25, 0.25) * self.hh
        if typ in ("path", "orbit", "patrol", "reactive"):
            self._man_step(tg, 0.0, t, 0.0, 0.0)

    def _bounce_heading(self, tg):
        m, st = tg.man, tg.state
        sector = st["sectors"].draw()
        ang = (sector + self.rng.uniform(0.15, 0.85)) / 8.0 * 2 * math.pi
        sp = m.get("speed_mps", 4.0)
        st["vx"], st["vy"] = sp * math.cos(ang), sp * math.sin(ang)

    def _clamp(self, tg):
        lim_x = max(0.0, self.hw - tg.size / 2.0)
        lim_y = max(0.0, self.hh - tg.size / 2.0)
        tg.x = max(-lim_x, min(lim_x, tg.x))
        tg.y = max(-lim_y, min(lim_y, tg.y))

    def _man_step(self, tg, dt, t, yaw, pitch):
        m, st, rng = tg.man, tg.state, self.rng
        typ = m["type"]
        if typ == "static":
            return
        lim_x = max(0.0, self.hw - tg.size / 2.0)
        lim_y = max(0.0, self.hh - tg.size / 2.0)
        if typ in ("strafe", "hop"):
            tg.x += st["dir"] * m.get("speed_mps", 3.0) * dt
            if abs(tg.x) >= lim_x:
                tg.x = math.copysign(lim_x, tg.x)
                st["dir"] = -1 if tg.x > 0 else 1
            if t >= st["next_turn"]:
                st["dir"] = -st["dir"]
                st["next_turn"] = t + 1000 * st["turns"].next()
            if typ == "hop":
                period = max(0.2, m.get("hop_period_s", 1.2))
                st["hop_t"] += dt
                ph = (st["hop_t"] % period) / period
                tg.y = st["y0"] + m.get("hop_height_m", 1.0) * 4.0 * ph * (1.0 - ph)
        elif typ == "bounce":
            tg.x += st["vx"] * dt
            tg.y += st["vy"] * dt
            if abs(tg.x) >= lim_x:
                tg.x = math.copysign(lim_x, tg.x)
                st["vx"] = -abs(st["vx"]) if tg.x > 0 else abs(st["vx"])
            if abs(tg.y) >= lim_y:
                tg.y = math.copysign(lim_y, tg.y)
                st["vy"] = -abs(st["vy"]) if tg.y > 0 else abs(st["vy"])
            if t >= st["next_turn"]:
                self._bounce_heading(tg)
                st["next_turn"] = t + 1000 * st["turns"].next()
        elif typ == "blink":
            if t >= st["next_blink"]:
                others = [o for o in self.targets if o is not tg]
                tg.x, tg.y = self.planner.next(tg.size, others, self.last_pos, self.kills)
                self.last_pos = (tg.x, tg.y)
                tg.px, tg.py = tg.x, tg.y
                st["next_blink"] = t + 1000 * m.get("blink_interval_s", 1.4)
        elif typ == "dodge":
            if st["dodge_left"] > 0:
                step = min(st["dodge_left"], dt)
                tg.x += st["dodge_dir"] * (m.get("dodge_distance_m", 1.2) / 0.15) * step
                st["dodge_left"] -= step
                if abs(tg.x) >= lim_x:
                    st["dodge_dir"] = -st["dodge_dir"]
            elif t >= st["cool_until"]:
                ye, _, ang, _ = error_to_target(yaw, pitch, tg.pos)
                if ang < m.get("dodge_trigger_deg", 2.0):
                    d = -1 if ye > 0 else 1
                    far = tg.x + d * m.get("dodge_distance_m", 1.2)
                    if far > lim_x or far < -lim_x:
                        d = -d
                    st["dodge_dir"] = d
                    st["dodge_left"] = 0.15
                    st["cool_until"] = t + 1000 * m.get("dodge_cooldown_s", 1.2)
        elif typ == "orbit":
            r = m.get("radius_m", 1.8)
            var = m.get("speed_var", 0.0)
            omega = (m.get("speed_mps", 2.0) / max(r, 0.1)) * (1.0 + var * math.sin(0.8 * t / 1000.0))
            st["phase"] += omega * dt
            tg.x = r * math.cos(st["phase"])
            tg.y = r * 0.6 * math.sin(st["phase"])
        elif typ in ("path", "reactive"):
            ax, ay = m.get("amplitude_x_m", 3.0), m.get("amplitude_y_m", 1.3)
            w = m.get("speed_mps", 2.0) / max(ax, 0.1)
            k = 1.0
            if typ == "reactive":
                radius_deg = math.degrees(math.atan2(tg.size / 2.0, tg.z))
                on_target = error_to_target(yaw, pitch, tg.pos)[2] < radius_deg
                if st["burst"] > 0:
                    st["burst"] -= dt
                    k = m.get("react_boost", 2.2)
                elif on_target and dt > 0:
                    st["on"] += dt
                    if st["on"] >= m.get("react_after_s", 0.8):
                        st["burst"], st["on"], st["sign"] = 0.6, 0.0, -st["sign"]
                else:
                    st["on"] = max(0.0, st["on"] - dt * 0.5)
                k *= st["sign"]
            st["a"] += w * dt * k
            st["b"] += w * 1.31 * dt * k
            tg.x = ax * math.sin(st["a"])
            tg.y = ay * math.sin(st["b"])
        elif typ == "patrol":
            amp = m.get("amplitude_x_m", 3.0)
            var = m.get("speed_var", 0.0)
            if var > 0 and t >= st["next_change"]:
                st["mult"] = rng.uniform(1 - var, 1 + var)
                st["next_change"] = t + 1000 * st["changes"].next()
            st["s"] += st["dir"] * m.get("speed_mps", 2.5) * st["mult"] * dt
            if abs(st["s"]) >= amp:
                st["s"] = math.copysign(amp, st["s"])
                st["dir"] = -1 if st["s"] > 0 else 1
            tg.x = st["s"]
            tg.y = st["y0"] if m.get("axis", "x") == "x" else 0.45 * st["s"]
        self._clamp(tg)

    # ---- nearest target to the crosshair (the reference for error on a miss)
    def _nearest(self, yaw, pitch, t):
        best, best_a = None, None
        for tg in self.targets:
            if not tg.correct:
                continue
            a = error_to_target(yaw, pitch, tg.pos)[2]
            if best is None or a < best_a:
                best, best_a = tg, a
        return best

    def _frame_stats(self):
        """Frame-time summary. Low frame rates make aim data noisy, so Phase 2 can filter on these."""
        f = sorted(self.frame_ms)
        if not f:
            return {}
        mean = sum(f) / len(f)
        return {"avg_fps": _r(1000.0 / mean, 1), "p99_frame_ms": _r(f[min(len(f) - 1, int(0.99 * len(f)))], 1),
                "max_frame_ms": _r(f[-1], 1)}

    # ---- finish
    def _finish(self):
        if self.phase == "finished":
            return
        self._flush()
        end_t = min(self.t, self.duration_ms)
        for tg in list(self.targets):
            self._remove(tg, "ended", end_t)
        self._flush()
        wall = (_time.monotonic() - self._begin_wall) if self._begin_wall else 0.0
        dur_s = end_t / 1000.0
        foot = {
            "type": "session_end", "t": _r(end_t, 1),
            "shots": self.shots, "hits": self.hits, "misses": self.misses,
            "kills": self.kills, "timeouts": self.timeouts,
            "accuracy": _r(self.hits / self.shots, 4) if self.shots else None,
            "score": _r(self.score, 1),
            "kills_per_second": _r(self.kills / dur_s, 4) if dur_s > 0 else 0.0,
            "mean_reaction_ms": _r(self.reaction_sum / self.kills, 1) if self.kills else None,
            "tracking_time_on_target_pct": _r(100.0 * self.track_on_s / self.track_alive_s, 2)
            if self.track_alive_s > 0 else None,
            "mean_angular_error_deg": _r(self.samp_err_sum / self.samp_err_n) if self.samp_err_n else None,
            "mean_shot_error_deg": _r(self.shot_err_sum / self.shot_err_n) if self.shot_err_n else None,
            "duration_s": _r(dur_s, 2), "wall_duration_s": _r(wall, 2),
            "pause_total_s": _r(self.pause_total_s, 2),
            "best_streak": self.best_streak,
            **self._frame_stats(),
        }
        self.log.write(foot, force_flush=True)
        self.log.close()
        self.result = foot
        self.phase = "finished"
