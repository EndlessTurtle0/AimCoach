"""Small UI building blocks: cards, buttons, labels, bars. Rounded, gradient, with hover feedback."""
from ursina import Button, Entity, Text, camera, destroy

from . import theme as T
from .theme import C, rquad


def label(parent, txt, x, y, size=1.0, col=T.TEXT, origin=(0, 0), z=0, wrap=0):
    kw = {"wordwrap": wrap} if wrap else {}
    return Text(text=txt, parent=parent, position=(x, y, z), origin=origin, scale=size, color=C(col), **kw)


def card(parent, x, y, w, h, border=None, z=1, alpha=0.93, radius=0.022):
    """A rounded gradient panel with a thin glowing border."""
    root = Entity(parent=parent, position=(x, y, z))
    Entity(parent=root, model=rquad(w + 0.006, h + 0.006, radius + 0.003), scale=(w + 0.006, h + 0.006),
           color=C(border or "#3a4d68", 0.65 if border else 0.45), z=0.02)
    Entity(parent=root, model=rquad(w, h, radius), scale=(w, h),
           texture=T.gradient(T.PANEL_TOP, T.PANEL_BOT, int(255 * alpha), int(255 * alpha)), z=0.01)
    return root


def flat(parent, x, y, w, h, col, alpha=1.0, z=1, radius=0.0):
    model = rquad(w, h, radius) if radius > 0 else "quad"
    return Entity(parent=parent, model=model, scale=(w, h), position=(x, y, z), color=C(col, alpha))


class UIButton(Button):
    """Rounded button with a brighter hover colour and a small grow effect."""


def button(parent, txt, x, y, w, h, fn, col=T.PANEL2, tcol=T.TEXT, z=0, sounds=None, radius=0.016, size=1.0):
    base = C(col)
    b = UIButton(text=txt, parent=parent, position=(x, y, z), scale=(w, h), model=rquad(w, h, radius), color=base,
                 highlight_color=base.tint(0.22), pressed_color=base.tint(-0.18), highlight_scale=1.035,
                 pressed_scale=0.97, text_size=size)
    b.text_color = C(tcol)

    def click():
        if sounds is not None:
            sounds.play("ui_click", volume=0.8)
        fn()

    b.on_click = click
    if sounds is not None:
        hv = sounds._get("ui_hover")
        if hv is not None:
            hv.volume = 0.35 * sounds.volume
            b.highlight_sound = hv
    return b


def bar(parent, x, y, w, h, frac, col, bg="#0c121b", z=0.5):
    """A horizontal progress bar, left to right, centred on (x, y)."""
    flat(parent, x, y, w, h, bg, 0.95, z=z + 0.1, radius=h / 2)
    frac = max(0.0, min(1.0, frac))
    if frac > 0.002:
        fw = max(h, w * frac)
        flat(parent, x - w / 2 + fw / 2, y, fw, h, col, 1.0, z=z, radius=h / 2)
