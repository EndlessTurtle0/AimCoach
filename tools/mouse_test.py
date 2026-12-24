"""30-second mouse check. Run:  python tools/mouse_test.py

Click once to capture the mouse, then move it. The numbers show raw counts and the resulting turn.
Slide your mouse about 10 cm to the right: yaw should change by (counts x sensitivity x 0.022) degrees.
Press ESC to quit. If the numbers jump around, stutter or stay at 0, tell the team what you see.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ursina import Ursina, Entity, Text, camera, application, window, time, color  # noqa: E402
from panda3d.core import WindowProperties  # noqa: E402

from aim_coach.geometry import deg_per_count, cm_per_360  # noqa: E402

SENS, DPI = 1.0, 800
app = Ursina(title="Aim Coach mouse test", borderless=False, size=(1100, 650), vsync=True, development_mode=False)
window.exit_button.visible = False
txt = Text(text="", parent=camera.ui, position=(-0.8, 0.4), scale=1.3, color=color.white)
hint = Text(text="Click to capture the mouse. ESC to quit.", parent=camera.ui, position=(-0.8, -0.4), scale=1.1)
state = {"cap": False, "yaw": 0.0, "pitch": 0.0, "dx": 0, "dy": 0, "tot_x": 0, "skip": True, "fps": 60.0}


def capture(on):
    p = WindowProperties()
    p.set_cursor_hidden(on)
    p.set_mouse_mode(WindowProperties.M_confined if on else WindowProperties.M_absolute)
    base.win.request_properties(p)
    state["cap"], state["skip"] = on, True


class C(Entity):
    def update(self):
        s = state
        s["fps"] = s["fps"] * 0.95 + 0.05 / max(time.dt, 1e-4)
        if s["cap"]:
            w = base.win
            cx, cy = w.get_x_size() // 2, w.get_y_size() // 2
            ptr = w.get_pointer(0)
            if s["skip"]:
                s["skip"] = False
                s["dx"] = s["dy"] = 0
            else:
                s["dx"], s["dy"] = ptr.get_x() - cx, ptr.get_y() - cy
            w.move_pointer(0, cx, cy)
            dpc = deg_per_count(SENS)
            s["yaw"] += s["dx"] * dpc
            s["pitch"] = max(-89, min(89, s["pitch"] - s["dy"] * dpc))
            s["tot_x"] += s["dx"]
        txt.text = (f"captured: {s['cap']}   fps: {s['fps']:.0f}\ncounts this frame: dx={s['dx']} dy={s['dy']}\n"
                    f"total x counts: {s['tot_x']}\nyaw: {s['yaw']:.2f} deg   pitch: {s['pitch']:.2f} deg\n"
                    f"settings: {DPI} DPI, sensitivity {SENS} -> {cm_per_360(DPI, SENS):.1f} cm per 360")

    def input(self, key):
        if key == "left mouse down" and not state["cap"]:
            capture(True)
        elif key == "escape":
            application.quit()


C()
app.run()
