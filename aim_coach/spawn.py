"""Fair randomness for spawning.

Plain random numbers clump: the same corner twice in a row, five fast spawns then a long wait, three left
strafes in a row. These helpers keep things unpredictable but evenly spread:

  ShuffledBag      every item is used once per round, in random order (like shuffling a deck of cards)
  DelayPlanner     delays drawn from shuffled quantile bins, so short, medium and long waits all appear
  PositionPlanner  wall positions from a shuffled bag of regions, with a minimum distance from the last spawn,
                   and flick distances drawn from shuffled short/medium/long buckets
"""
import math


class ShuffledBag:
    def __init__(self, items, rng):
        self.items = list(items)
        self.rng = rng
        self.bag = []
        self.last = object()

    def draw(self):
        if not self.bag:
            self.bag = self.items[:]
            self.rng.shuffle(self.bag)
            if len(self.bag) > 1 and self.bag[-1] == self.last:  # never repeat across a round boundary
                self.bag[0], self.bag[-1] = self.bag[-1], self.bag[0]
        self.last = self.bag.pop()
        return self.last


class DelayPlanner:
    """Stratified delays in [lo, hi] seconds: every bin is used once before any repeats."""

    def __init__(self, lo, hi, rng, bins=5):
        self.lo, self.hi = float(lo), max(float(lo), float(hi))
        self.rng = rng
        self.bins = bins
        self.bag = ShuffledBag(range(bins), rng)

    def next(self):
        if self.hi <= self.lo:
            return self.lo
        k = self.bag.draw()
        return self.lo + (self.hi - self.lo) * (k + self.rng.random()) / self.bins


class PositionPlanner:
    """Chooses (x, y) on the target wall. Coordinates are metres from the wall centre."""

    def __init__(self, rng, width, height, dead_zone_pct=0.0, pattern="random", min_jump=0.0, cols=5, rows=3):
        self.rng = rng
        self.hw, self.hh = width / 2.0, height / 2.0
        self.dz = dead_zone_pct
        self.pattern = pattern
        self.min_jump = min_jump
        self.cells = [(c, r) for c in range(cols) for r in range(rows)]
        self.cols, self.rows = cols, rows
        self.cell_bag = ShuffledBag(self.cells, rng)
        self.sector_bag = ShuffledBag(range(8), rng)
        self.ring_idx = 0
        maxd = math.hypot(width, height) * 0.8
        lo = max(0.2, min_jump)
        step = max(0.01, (maxd - lo) / 4.0)
        self.flick_buckets = [(lo + i * step, lo + (i + 1) * step) for i in range(4)]
        self.flick_bag = ShuffledBag(range(4), rng)

    def _limits(self, size):
        return max(0.0, self.hw - size / 2.0), max(0.0, self.hh - size / 2.0)

    def _in_dead_zone(self, x, y):
        return self.dz > 0 and math.hypot(x / max(self.hw, 1e-6), y / max(self.hh, 1e-6)) < self.dz

    def _free(self, x, y, size, others, last, min_gap):
        for o in others:
            if math.hypot(x - o.x, y - o.y) < (size + o.size) * 0.55 + 0.05:
                return False
        return not (last is not None and min_gap > 0 and math.hypot(x - last[0], y - last[1]) < min_gap)

    def next(self, size, others, last, kills=0):
        lim_x, lim_y = self._limits(size)
        pattern = self.pattern
        min_gap = 0.28 * min(self.hw, self.hh) * 2.0  # not right next to the last spawn (when there is room)
        x = y = 0.0
        for attempt in range(60):
            gap = min_gap if attempt < 40 else 0.0
            if pattern == "web":
                k = kills % 4
                frac = 0.0 if k == 0 else (0.35, 0.65, 0.95)[k - 1]
                sector = self.sector_bag.draw()
                ang = (sector + self.rng.random()) / 8.0 * 2 * math.pi
                x, y = frac * lim_x * math.cos(ang), frac * lim_y * math.sin(ang)
                if self._free(x, y, size, others, None, 0):
                    return x, y
                continue
            if pattern == "far_flick" and last is not None:
                lo, hi = self.flick_buckets[self.flick_bag.draw()]
                d = self.rng.uniform(lo, hi)
                ang = self.rng.uniform(0, 2 * math.pi)
                x, y = last[0] + d * math.cos(ang), last[1] + d * math.sin(ang)
                if abs(x) > lim_x or abs(y) > lim_y:
                    continue
                if self._free(x, y, size, others, None, 0):
                    return x, y
                continue
            c, r = self.cell_bag.draw()
            cw, ch = 2 * lim_x / self.cols, 2 * lim_y / self.rows
            x = -lim_x + (c + self.rng.random()) * cw
            y = -lim_y + (r + self.rng.random()) * ch
            if self._in_dead_zone(x, y):
                continue
            if self._free(x, y, size, others, last, gap):
                return x, y
        return max(-lim_x, min(lim_x, x)), max(-lim_y, min(lim_y, y))
