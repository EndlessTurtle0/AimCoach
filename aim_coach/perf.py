"""Frame-rate monitor and graphics diagnostics."""
SOFTWARE_HINTS = ("llvmpipe", "gdi generic", "microsoft basic", "swiftshader", "software", "softpipe")


class PerfMonitor:
    def __init__(self, keep=600):
        self.keep = keep
        self.dts = []

    def add(self, dt):
        if dt > 0:
            self.dts.append(dt)
            if len(self.dts) > self.keep:
                self.dts.pop(0)

    def summary(self):
        if not self.dts:
            return {"fps": 0.0, "avg_ms": 0.0, "p99_ms": 0.0, "low1_fps": 0.0}
        s = sorted(self.dts)
        avg = sum(s) / len(s)
        p99 = s[min(len(s) - 1, int(0.99 * len(s)))]
        return {"fps": 1.0 / avg, "avg_ms": avg * 1000.0, "p99_ms": p99 * 1000.0, "low1_fps": 1.0 / p99}


def renderer_info(win):
    """(vendor, renderer, version) of the graphics driver, or empty strings."""
    try:
        gsg = win.get_gsg()
        return gsg.get_driver_vendor() or "", gsg.get_driver_renderer() or "", gsg.get_driver_version() or ""
    except Exception:
        return "", "", ""


def is_software(vendor, renderer):
    r = (vendor + " " + renderer).lower()
    return any(h in r for h in SOFTWARE_HINTS)


def advice(vendor, renderer, vsync, fps):
    """Plain-language hints about low frame rates."""
    r = (vendor + " " + renderer).lower()
    tips = []
    if any(h in r for h in SOFTWARE_HINTS):
        tips.append("The game is being drawn by the CPU (software rendering). Install or update your graphics "
                    "driver, and do not run it through Remote Desktop.")
    elif "intel" in r:
        tips.append("The game is running on Intel graphics. If your laptop also has an NVIDIA or AMD GPU: Windows "
                    "Settings > System > Display > Graphics > add AimCoach (or python) > Options > High performance.")
    if vsync and 0 < fps < 50:
        tips.append("V-Sync is on and the frame rate is low. V-Sync can lock the game to half your refresh rate. "
                    "Turn it off in Settings and restart.")
    return tips


def write_report(path, info, summary, cfg):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("Aim Coach performance report (send this file to the team if the frame rate is low)\n")
            f.write(f"renderer: {info[1]}\nvendor: {info[0]}\ndriver: {info[2]}\n")
            f.write(f"vsync: {cfg.get('vsync')}   fps_cap: {cfg.get('fps_cap')}   effects: {cfg.get('effects')}   "
                    f"window: {cfg.get('window')}\n")
            f.write(f"average fps: {summary['fps']:.1f}   average frame: {summary['avg_ms']:.1f} ms   "
                    f"99th percentile frame: {summary['p99_ms']:.1f} ms   1% low: {summary['low1_fps']:.1f} fps\n")
    except OSError:
        pass
