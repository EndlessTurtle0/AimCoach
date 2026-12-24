"""Angle and ray maths.

Conventions (shared with the log format):
  x = right, y = up, z = forward. The eye sits at the origin.
  yaw   in degrees, positive = turn right.
  pitch in degrees, positive = look up.
  Signed errors are TARGET minus CROSSHAIR:
    yaw_err   > 0  target is to the right of the crosshair
    pitch_err > 0  target is above the crosshair
"""
import math

YAW_PER_COUNT = 0.022  # degrees per mouse count at sensitivity 1.0 (common convention)


def dir_from_angles(yaw_deg, pitch_deg):
    y, p = math.radians(yaw_deg), math.radians(pitch_deg)
    return (math.sin(y) * math.cos(p), math.sin(p), math.cos(y) * math.cos(p))


def angles_from_vec(v):
    x, y, z = v
    n = math.sqrt(x * x + y * y + z * z)
    if n == 0:
        return 0.0, 0.0
    return math.degrees(math.atan2(x, z)), math.degrees(math.asin(max(-1.0, min(1.0, y / n))))


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def angle_between_deg(a, b):
    na = math.sqrt(sum(c * c for c in a))
    nb = math.sqrt(sum(c * c for c in b))
    if na == 0 or nb == 0:
        return 0.0
    d = sum(x * y for x, y in zip(a, b)) / (na * nb)
    return math.degrees(math.acos(max(-1.0, min(1.0, d))))


def error_to_target(view_yaw, view_pitch, target_pos):
    """Return (yaw_err, pitch_err, angular_error, distance) from eye to target centre."""
    ty, tp = angles_from_vec(target_pos)
    yaw_err = wrap180(ty - view_yaw)
    pitch_err = tp - view_pitch
    ang = angle_between_deg(dir_from_angles(view_yaw, view_pitch), target_pos)
    dist = math.sqrt(sum(c * c for c in target_pos))
    return yaw_err, pitch_err, ang, dist


def ray_hits_sphere(view_yaw, view_pitch, center, radius):
    """Distance along the view ray to a sphere, or None if the ray misses."""
    d = dir_from_angles(view_yaw, view_pitch)
    t_closest = sum(c * dd for c, dd in zip(center, d))
    if t_closest <= 0:
        return None
    cc = sum(c * c for c in center)
    dist2 = cc - t_closest * t_closest
    if dist2 > radius * radius:
        return None
    return t_closest - math.sqrt(max(0.0, radius * radius - dist2))


def deg_per_count(sensitivity):
    return sensitivity * YAW_PER_COUNT


def edpi(dpi, sensitivity):
    return dpi * sensitivity


def cm_per_360(dpi, sensitivity):
    return 360.0 / (dpi * deg_per_count(sensitivity)) * 2.54
