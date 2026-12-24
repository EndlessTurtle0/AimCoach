"""Share a crosshair as a short text code, for example AC1|default|cyan|10|4|2|1.0 (paste it into the box on the
Crosshair tab). Decoding never trusts the text: every field is checked and clamped."""
from . import profile as prof

PREFIX = "AC1"
LIMITS = {"length": (2, 40), "gap": (0, 30), "thickness": (1, 8), "opacity": (0.2, 1.0)}
PRESETS = {
    "Classic": {"type": "default", "color": "cyan", "length": 10, "gap": 4, "thickness": 2, "opacity": 1.0},
    "Gap cross": {"type": "default", "color": "green", "length": 8, "gap": 9, "thickness": 2, "opacity": 1.0},
    "Tiny": {"type": "default", "color": "white", "length": 4, "gap": 2, "thickness": 1, "opacity": 0.9},
    "Dot": {"type": "dot", "color": "red", "length": 4, "gap": 0, "thickness": 3, "opacity": 1.0},
    "Ring": {"type": "circle", "color": "yellow", "length": 8, "gap": 0, "thickness": 2, "opacity": 0.9},
}


def encode(ch):
    return "|".join([PREFIX, str(ch["type"]), str(ch["color"]), str(int(ch["length"])), str(int(ch["gap"])),
                     str(int(ch["thickness"])), f"{float(ch['opacity']):.1f}"])


def decode(text):
    """Return a crosshair dict, or None when the text is not a valid code."""
    try:
        parts = [p.strip() for p in str(text).strip().split("|")]
        if len(parts) != 7 or parts[0] != PREFIX:
            return None
        typ, color = parts[1], parts[2]
        if typ not in prof.CROSSHAIR_TYPES or color not in prof.CROSSHAIR_COLORS:
            return None
        out = {"type": typ, "color": color}
        for key, raw in zip(("length", "gap", "thickness", "opacity"), parts[3:]):
            lo, hi = LIMITS[key]
            v = float(raw)
            out[key] = round(max(lo, min(hi, v)), 1) if key == "opacity" else int(max(lo, min(hi, round(v))))
        return out
    except (ValueError, TypeError, KeyError):
        return None
