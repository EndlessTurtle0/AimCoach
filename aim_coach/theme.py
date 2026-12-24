"""Colours and generated textures (gradients, glows, rings, numbered spheres). Everything is drawn in code, so
there are no image files to ship and no licences to worry about. Needs a running Ursina app."""
import math

from PIL import Image
from ursina import Color, Texture, color
from ursina.models.procedural.quad import Quad

BG = "#080c13"
BG2 = "#101a2b"
PANEL_TOP = "#27354a"
PANEL_BOT = "#121b29"
PANEL2 = "#26344a"
ACCENT = "#19c6e6"
TEXT = "#eef3f9"
MUTED = "#8fa0b5"
GOOD = "#3ddc84"
BAD = "#ff5d6c"
WARN = "#ffb020"
PURPLE = "#b57bff"
FAMILY_COLORS = {"accuracy": "#19c6e6", "reaction": "#ff8a3d", "tracking": "#3ddc84", "strafing": "#b57bff"}
CROSSHAIR_COLORS = {"cyan": "#00e5ff", "green": "#39ff14", "white": "#ffffff", "red": "#ff3b3b",
                    "yellow": "#ffe600", "magenta": "#ff2bd6"}


def C(hexstr, alpha=1.0):
    c = color.hex(hexstr)
    return Color(c.r, c.g, c.b, alpha)


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


_cache = {}


def _cached(key, make):
    if key not in _cache:
        _cache[key] = make()
    return _cache[key]


def gradient(top, bottom, a_top=255, a_bottom=255):
    def make():
        h = 128
        img = Image.new("RGBA", (2, h))
        px = img.load()
        t, b = _rgb(top), _rgb(bottom)
        for y in range(h):
            k = y / (h - 1)
            c = tuple(int(t[i] + (b[i] - t[i]) * k) for i in range(3)) + (int(a_top + (a_bottom - a_top) * k),)
            px[0, y] = px[1, y] = c
        return Texture(img)
    return _cached(("grad", top, bottom, a_top, a_bottom), make)


def glow(size=128, power=2.0):
    def make():
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        px = img.load()
        for y in range(size):
            for x in range(size):
                d = math.hypot((x - size / 2) / (size / 2), (y - size / 2) / (size / 2))
                px[x, y] = (255, 255, 255, int(255 * max(0.0, 1 - d) ** power))
        return Texture(img)
    return _cached(("glow", size, power), make)


def ring(size=128, thickness=0.12):
    def make():
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        px = img.load()
        for y in range(size):
            for x in range(size):
                d = math.hypot((x - size / 2) / (size / 2), (y - size / 2) / (size / 2))
                a = max(0.0, 1 - abs(d - (1 - thickness)) / thickness) if d <= 1.0 else 0.0
                px[x, y] = (255, 255, 255, int(255 * a))
        return Texture(img)
    return _cached(("ring", size, thickness), make)


def vignette(size=256, strength=190):
    def make():
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        px = img.load()
        for y in range(size):
            for x in range(size):
                d = math.hypot((x - size / 2) / (size / 2), (y - size / 2) / (size / 2)) / 1.2
                px[x, y] = (0, 0, 0, int(strength * min(1.0, max(0.0, d - 0.55) / 0.6) ** 1.6))
        return Texture(img)
    return _cached(("vig", size, strength), make)


def sphere(number=None, size=192):
    """A shaded ball. Tint it with the entity colour. `number` draws a digit on it."""
    def make():
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        px = img.load()
        c, r = size / 2.0, size / 2.0 - 2
        for yy in range(size):
            for xx in range(size):
                dx, dy = (xx - c) / r, (yy - c) / r
                d2 = dx * dx + dy * dy
                if d2 <= 1.0:
                    nz = math.sqrt(1.0 - d2)
                    light = max(0.0, dx * -0.40 + dy * -0.50 + nz * 0.77)
                    v = min(255, int(255 * (0.40 + 0.60 * light) + 140 * light ** 18))
                    a = 255 if d2 < 0.96 else int(255 * (1.0 - d2) / 0.04)
                    px[xx, yy] = (v, v, v, max(0, a))
        if number is not None:
            try:
                from PIL import ImageDraw, ImageFont
                font = ImageFont.load_default(size=int(size * 0.62))
                dr = ImageDraw.Draw(img)
                box = dr.textbbox((0, 0), str(number), font=font)
                dr.text((c - (box[0] + box[2]) / 2, c - (box[1] + box[3]) / 2), str(number), font=font,
                        fill=(20, 24, 32, 235))
            except Exception:
                pass
        return Texture(img)
    return _cached(("sphere", number, size), make)


def rquad(w, h, radius=0.02):
    """A rounded rectangle model for a (w, h) widget. radius is in screen units.

    A new mesh every time: Ursina moves a mesh object to the entity that uses it, so sharing one mesh between
    several widgets leaves only the last widget with a shape."""
    return Quad(radius=min(0.5, radius / max(h, 1e-4)), aspect=w / h, segments=6)
