"""Generate the 15 drill files from compact specs. Edit values here, then re-run:  python tools/build_drills.py

Each drill has five presets P1 (very easy) .. P5 (very hard). A ramp is (P1 value, P5 value);
P2..P4 are interpolated. Presets only override numbers, never structure.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "drills")

INT_KEYS = {"max_alive", "wave_size", "grid_cols", "grid_rows"}


def ramp(spec, i):
    out = {}
    for k, (a, b) in spec.items():
        v = a + (b - a) * (i / 4.0)
        out[k] = int(round(v)) if k in INT_KEYS else round(v, 3)
    return out


def drill(order, drill_id, name, skill, desc, duration, can_shoot, target, spawner, ramps):
    return {
        "drill_id": drill_id, "name": name, "order": order, "skill_tag": skill, "description": desc,
        "options": {"duration_s": duration, "player_can_shoot": can_shoot},
        "targets": [target],
        "spawner": spawner,
        "presets": {f"P{i + 1}": ramp(ramps, i) for i in range(5)},
    }


def tgt(size, maneuver, kill=100, lifetime=0, **score):
    s = {"kill": kill, "miss": 0}
    s.update(score)
    return {"body": "sphere", "size_m": size, "lifetime_s": lifetime, "maneuver": maneuver, "score": s}


def sp(mode, w=8, h=4.5, dist=10, **kw):
    d = {"mode": mode, "pattern": "random", "max_alive": 1, "distance_m": dist, "width_m": w, "height_m": h,
         "center_dead_zone_pct": 0.1, "delay_min_s": 0.0, "delay_max_s": 0.1}
    d.update(kw)
    return d


DRILLS = [
    # ---- accuracy ----
    drill(1, "grid_burst", "Grid Burst", "accuracy",
          "Three targets on the wall at once. Hit one and a new one appears. Be fast and clean.",
          60, True, tgt(0.5, {"type": "static"}), sp("on_kill_chain", max_alive=3),
          {"size_m": (0.8, 0.3), "delay_max_s": (0.3, 0.0)}),
    drill(2, "six_pack", "Six Pack", "accuracy",
          "Six targets fill the wall. Clear all six to get a fresh set.",
          60, True, tgt(0.5, {"type": "static"}), sp("grid", w=6, h=3.2, grid_cols=3, grid_rows=2,
                                                      center_dead_zone_pct=0.0, delay_max_s=0.3),
          {"size_m": (0.8, 0.3), "delay_min_s": (0.3, 0.05), "delay_max_s": (0.5, 0.15)}),
    drill(3, "web_shot", "Web Shot", "accuracy",
          "One target at a time, starting near the centre and moving out in a web pattern.",
          60, True, tgt(0.5, {"type": "static"}), sp("on_kill_chain", pattern="web", center_dead_zone_pct=0.0),
          {"size_m": (0.8, 0.3), "delay_max_s": (0.3, 0.0)}),
    drill(4, "micro_targets", "Micro Targets", "accuracy",
          "Very small targets that test precision more than speed.",
          60, True, tgt(0.2, {"type": "static"}, kill=150), sp("on_kill_chain", w=4.5, h=2.6, max_alive=3),
          {"size_m": (0.35, 0.12), "delay_max_s": (0.3, 0.0)}),
    # ---- reaction ----
    drill(6, "reflex_flash", "Reflex Flash", "reaction",
          "A target flashes up after a random wait and vanishes fast. React the moment you see it.",
          60, True, tgt(0.5, {"type": "static"}, lifetime=1.0, timeout_penalty=20),
          sp("on_kill_chain", delay_min_s=0.6, delay_max_s=2.0),
          {"size_m": (0.8, 0.35), "lifetime_s": (1.4, 0.55), "delay_min_s": (0.7, 0.4), "delay_max_s": (2.2, 1.2)}),
    drill(7, "wide_flick", "Wide Flick", "reaction",
          "Targets pop up far from your crosshair. Flick across the wall and land the shot.",
          60, True, tgt(0.6, {"type": "static"}), sp("on_kill_chain", w=14, h=6, pattern="far_flick", min_jump_m=5.0,
                                                      center_dead_zone_pct=0.0, delay_max_s=0.15),
          {"size_m": (0.9, 0.4), "min_jump_m": (3.0, 8.0)}),
    drill(8, "color_pick", "Color Pick", "reaction",
          "Several targets appear but only the bright green one counts. Hitting grey decoys costs points.",
          60, True, tgt(0.5, {"type": "static"}, lifetime=4.0, miss=-25, timeout_penalty=20),
          sp("wave", wave_size=4, delay_min_s=0.2, delay_max_s=0.5),
          {"size_m": (0.8, 0.4), "wave_size": (3, 6), "lifetime_s": (4.0, 1.8)}),
    drill(9, "blink_shot", "Blink Shot", "reaction",
          "The target teleports to a new spot every moment. Hit it before it jumps again.",
          60, True, tgt(0.5, {"type": "blink", "blink_interval_s": 1.4}),
          sp("on_kill_chain", delay_max_s=0.1),
          {"size_m": (0.8, 0.35), "blink_interval_s": (1.6, 0.7)}),
    # ---- tracking ----
    drill(11, "smooth_follow", "Smooth Follow", "tracking",
          "Keep your crosshair on a target that glides along a smooth path. You do not shoot.",
          45, False, tgt(0.7, {"type": "path", "speed_mps": 2.0, "amplitude_x_m": 3.2, "amplitude_y_m": 1.4}, kill=0,
                         track_per_s=100),
          sp("on_kill_chain", center_dead_zone_pct=0.0),
          {"size_m": (0.9, 0.5), "speed_mps": (1.5, 5.0)}),
    drill(12, "orbit_follow", "Orbit Follow", "tracking",
          "The target circles around a point and keeps changing speed. Stay on it.",
          45, False, tgt(0.7, {"type": "orbit", "speed_mps": 2.0, "speed_var": 0.3, "radius_m": 1.8}, kill=0,
                         track_per_s=100),
          sp("on_kill_chain", center_dead_zone_pct=0.0),
          {"size_m": (0.9, 0.5), "speed_mps": (1.5, 5.0), "speed_var": (0.2, 0.6)}),
    drill(13, "speed_shift_follow", "Speed Shift Follow", "tracking",
          "A target walks side to side and keeps changing speed. Match every change.",
          45, False, tgt(0.7, {"type": "patrol", "axis": "x", "speed_mps": 2.5, "speed_var": 0.4,
                               "amplitude_x_m": 3.2}, kill=0, track_per_s=100),
          sp("on_kill_chain", center_dead_zone_pct=0.0),
          {"size_m": (0.9, 0.5), "speed_mps": (2.0, 6.0), "speed_var": (0.2, 0.7)}),
    drill(14, "line_trace", "Line Trace", "tracking",
          "A target moves back and forth along a straight diagonal line at a steady speed.",
          45, False, tgt(0.7, {"type": "patrol", "axis": "diag", "speed_mps": 2.5, "speed_var": 0.0,
                               "amplitude_x_m": 3.2}, kill=0, track_per_s=100),
          sp("on_kill_chain", center_dead_zone_pct=0.0),
          {"size_m": (0.9, 0.5), "speed_mps": (2.0, 6.5)}),
    # ---- strafing ----
    drill(16, "strafe_chase", "Strafe Chase", "strafing",
          "A target strafes left and right and changes direction at random. Hit it on the move.",
          60, True, tgt(0.6, {"type": "strafe", "speed_mps": 3.0, "turn_min_s": 0.8, "turn_max_s": 1.6}),
          sp("on_kill_chain", delay_max_s=0.1),
          {"size_m": (0.9, 0.4), "speed_mps": (2.0, 8.0), "turn_min_s": (1.0, 0.25), "turn_max_s": (2.0, 0.6)}),
    drill(17, "strafe_switch", "Strafe Switch", "strafing",
          "Three strafing targets at once. Switch between them quickly and keep hitting.",
          60, True, tgt(0.6, {"type": "strafe", "speed_mps": 2.5, "turn_min_s": 0.8, "turn_max_s": 1.6}),
          sp("on_kill_chain", max_alive=3, delay_max_s=0.1),
          {"size_m": (0.9, 0.4), "speed_mps": (1.5, 6.0), "turn_min_s": (1.0, 0.3), "turn_max_s": (2.0, 0.7)}),
    drill(18, "dodge_shot", "Dodge Shot", "strafing",
          "The target sidesteps when your crosshair gets close. Aim ahead and catch it.",
          60, True, tgt(0.6, {"type": "dodge", "dodge_trigger_deg": 2.0, "dodge_distance_m": 1.2,
                              "dodge_cooldown_s": 1.2}),
          sp("on_kill_chain", delay_max_s=0.1),
          {"size_m": (0.9, 0.4), "dodge_trigger_deg": (2.0, 4.5), "dodge_distance_m": (1.0, 2.2),
           "dodge_cooldown_s": (1.4, 0.5)}),
    # ---- new drills
    drill(5, "long_range", "Long Range", "accuracy",
          "Small targets far down the range. Steady hands beat fast hands here.",
          60, True, tgt(0.8, {"type": "static"}, kill=150),
          sp("on_kill_chain", w=20, h=10, dist=25, max_alive=2, center_dead_zone_pct=0.05),
          {"size_m": (1.6, 0.6), "delay_max_s": (0.3, 0.0)}),
    drill(10, "sequence_shot", "Sequence Shot", "reaction",
          "Numbered targets appear. Shoot them in order, 1, 2, 3 and so on. Out of order costs points.",
          60, True, tgt(0.6, {"type": "static"}, lifetime=6.0, miss=-25, timeout_penalty=25),
          sp("wave", w=7, h=4, wave_size=3, order_mode="sequence", center_dead_zone_pct=0.0,
             delay_min_s=0.2, delay_max_s=0.5),
          {"size_m": (0.9, 0.45), "wave_size": (3, 5), "lifetime_s": (7.0, 3.5)}),
    drill(15, "reactive_follow", "Reactive Follow", "tracking",
          "A target that fights back. Stay on it too long and it bursts away in a new direction.",
          45, False, tgt(0.7, {"type": "reactive", "speed_mps": 2.0, "amplitude_x_m": 3.2, "amplitude_y_m": 1.4,
                               "react_after_s": 0.8, "react_boost": 2.2}, kill=0, track_per_s=100),
          sp("on_kill_chain", center_dead_zone_pct=0.0),
          {"size_m": (0.9, 0.5), "speed_mps": (1.5, 4.5), "react_after_s": (1.0, 0.35), "react_boost": (1.8, 2.6)}),
    drill(19, "bounce_shot", "Bounce Shot", "strafing",
          "A target ricochets around the wall like a ball and changes heading without warning.",
          60, True, tgt(0.6, {"type": "bounce", "speed_mps": 4.0, "turn_min_s": 1.5, "turn_max_s": 3.0}),
          sp("on_kill_chain", delay_max_s=0.1),
          {"size_m": (0.9, 0.4), "speed_mps": (2.5, 9.0), "turn_min_s": (2.0, 0.8), "turn_max_s": (3.5, 1.6)}),
    drill(20, "hop_shot", "Hop Shot", "strafing",
          "A target strafes and hops. Time your shot for the top of the jump or the landing.",
          60, True, tgt(0.6, {"type": "hop", "speed_mps": 3.0, "hop_height_m": 1.0, "hop_period_s": 1.2,
                              "turn_min_s": 0.8, "turn_max_s": 1.6}),
          sp("on_kill_chain", delay_max_s=0.1),
          {"size_m": (0.9, 0.45), "speed_mps": (2.0, 6.0), "hop_height_m": (0.8, 1.8), "hop_period_s": (1.6, 0.8),
           "turn_min_s": (1.2, 0.4), "turn_max_s": (2.2, 0.9)}),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    for d in DRILLS:
        with open(os.path.join(OUT, f"{d['drill_id']}.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    print(f"wrote {len(DRILLS)} drills to {OUT}")


if __name__ == "__main__":
    main()
