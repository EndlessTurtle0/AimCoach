"""Automated playtest. Runs the REAL game window, walks through every screen, plays drills with a
simulated player, takes screenshots and checks the logs. Run it under a virtual display on Linux:

    xvfb-run -a -s "-screen 0 1280x720x24" python tools/playtest.py [out_dir]

It never touches your real data: everything goes to a temporary folder.
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "playtest_out")
os.makedirs(OUT, exist_ok=True)
TMP = tempfile.mkdtemp(prefix="aimcoach_test_")
os.environ["AIMCOACH_DATA"] = TMP
os.environ["AIMCOACH_KEEP_EFFECTS"] = "1"

from ursina import Ursina, Entity, application, time  # noqa: E402
from aim_coach import paths, history  # noqa: E402
from aim_coach.app import AimCoachApp  # noqa: E402
from aim_coach.bot import Bot, play  # noqa: E402
import validate_log  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


class Script(Entity):
    def __init__(self, gen):
        super().__init__()
        self.gen = gen
        self.wait = 0.2

    def update(self):
        self.wait -= time.dt
        if self.wait > 0:
            return
        try:
            self.wait = next(self.gen) or 0.0
        except StopIteration:
            self.finish()
        except Exception:
            import traceback
            traceback.print_exc()
            check("script ran without exception", False)
            self.finish()

    def finish(self):
        bad = [r for r in results if not r[1]]
        print(f"\n{len(results) - len(bad)} passed, {len(bad)} failed")
        with open(os.path.join(OUT, "result.txt"), "w") as f:
            f.write("\n".join(("PASS " if ok else "FAIL ") + n + (f" [{d}]" if d else "") for n, ok, d in results))
        application.quit()
        os._exit(1 if bad else 0)


def shot(game, name):
    game.screenshot(os.path.join(OUT, name))


APP = {}


def scenario(game):
    # 1. first run
    check("first run shows the welcome screen", game.screen == "profile" and game.store.needs_first_run())
    yield 0.4
    shot(game, "01_welcome.png")
    game.form.update({"name": "Test Person", "level": "intermediate"})
    game.name_field.text = "Test Person"
    game.create_player()
    check("player created", game.store.active is not None and game.store.active["display_name"] == "Test Person")
    yield 0.4
    shot(game, "02_notice.png")
    game.store.mark_notice_seen()
    game.show("menu")
    yield 0.4
    shot(game, "03_menu.png")

    # 2. seed some history with simulated sessions so dashboard and ratings have data
    import random
    from tests.helpers import make_session
    pid = game.store.active_id
    from aim_coach import logger as lg
    for k, (did, preset, skill) in enumerate([
            ("grid_burst", "P2", 0.3), ("grid_burst", "P3", 0.45), ("grid_burst", "P3", 0.6), ("reflex_flash", "P2", 0.4),
            ("reflex_flash", "P3", 0.55), ("smooth_follow", "P2", 0.5), ("smooth_follow", "P3", 0.6),
            ("strafe_chase", "P2", 0.4), ("strafe_chase", "P3", 0.5), ("six_pack", "P3", 0.6)]):
        d = __import__("aim_coach.drills", fromlist=["x"]).resolve(game.drills[did], preset)
        d["options"]["duration_s"] = 15
        sid = f"{k:08d}-0000-0000-0000-000000000000"
        path = lg.log_path(paths.logs_dir(), pid, sid)
        hdr = lg.make_header(game.store.active, game.store.settings(), d, sid, pid)
        hdr["date_utc"] = f"2026-12-0{1 + k // 3}T1{k % 10}:00:00Z"
        from aim_coach.engine import Session
        s = Session(d, lg.SessionLogger(path), header=hdr, rng=random.Random(k), countdown_s=0)
        play(s, Bot(skill, seed=k))
    check("seeded sessions readable", len(history.list_sessions(pid)) == 10)

    # 3. every static screen renders
    for name in ("select", "dashboard", "settings", "sens", "profile", "insights"):
        game.show(name)
        yield 0.4
        shot(game, f"04_{name}.png")
        check(f"screen '{name}' builds", game.screen == name)
    for tab in ("crosshair", "graphics"):
        game.set_tab(tab)
        yield 0.3
        shot(game, f"04_settings_{tab}.png")
        check(f"settings tab '{tab}' builds", game.screen == "settings")
    game.set_tab("mouse")
    game.show("menu")
    yield 0.3
    shot(game, "03_menu_after_play.png")
    game.pick("strafe_chase")
    yield 0.3
    shot(game, "04_select_strafe.png")

    # 4. a real drill: simulated player, pause and resume, results
    d = game.drills["grid_burst"]
    d["options"]["duration_s"] = 8
    game.scripted = True
    game.autoplayer = Bot(0.7, seed=5)
    game.start_drill("grid_burst", "P3")
    check("play screen starts", game.screen == "play" and game.session is not None)
    yield 1.0
    shot(game, "05_countdown.png")
    yield 3.4
    shot(game, "06_playing.png")
    check("targets are on screen", len(game.ents) >= 1, f"{len(game.ents)} entities")
    yield 1.5
    game.toggle_pause()
    check("pause works", game.paused and game.session.paused)
    t_paused = game.session.t
    yield 1.0
    shot(game, "07_paused.png")
    check("clock frozen while paused", abs(game.session.t - t_paused) < 1e-6)
    game.toggle_pause()
    check("resume works", not game.paused and not game.session.paused)
    for _ in range(80):
        if game.screen == "results":
            break
        yield 0.25
    check("results screen appears", game.screen == "results")
    yield 0.4
    shot(game, "08_results.png")
    r = game.last["result"]
    check("session has hits", r["kills"] > 0, f"{r['kills']} kills, acc {r['accuracy']}")
    logs = sorted(os.listdir(paths.logs_dir()))
    newest = os.path.join(paths.logs_dir(), [f for f in logs if "00000000" not in f][-1])
    sess = [s for s in history.list_sessions(pid) if s["footer"]]
    last_log = max(sess, key=lambda s: os.path.getmtime(s["path"]))["path"]
    try:
        st = validate_log.validate(last_log)
        check("real-window session log validates", st == "complete", os.path.basename(last_log))
    except validate_log.Invalid as e:
        check("real-window session log validates", False, str(e))
    n_samples = sum(1 for ln in open(last_log) if '"aim_sample"' in ln)
    check("aim samples at 100 Hz", abs(n_samples - 800) <= 3, f"{n_samples} samples for 8 s")
    check("no player name in log", "Test Person" not in open(last_log).read())
    fps = game.perf.summary()["fps"]
    check("average frame rate reported", fps > 0, f"{fps:.0f} fps (software rendering here)")

    # 4b. the real key and click path through Ursina's input system
    game.autoplayer = None
    game.drills["grid_burst"]["options"]["duration_s"] = 20
    game.start_drill("grid_burst", "P3")
    yield 4.0
    s0 = game.session.shots
    APP["app"].input("left mouse down")
    check("left click through Ursina fires a shot", game.session.shots == s0 + 1, f"{s0} -> {game.session.shots}")
    APP["app"].input("escape")
    check("Escape key pauses", game.paused)
    APP["app"].input("left mouse down")
    check("click is ignored while paused", game.session.shots == s0 + 1)
    APP["app"].input("escape")
    check("Escape key resumes", not game.paused)
    game.session.abandon()
    game.show("menu")

    # 5. tracking drill and color pick draw correctly
    game.drills["smooth_follow"]["options"]["duration_s"] = 8
    game.autoplayer = Bot(0.6, seed=2)
    game.start_drill("smooth_follow", "P3")
    yield 4.5
    shot(game, "09_tracking.png")
    for _ in range(60):
        if game.screen == "results":
            break
        yield 0.25
    check("tracking drill finishes", game.screen == "results")
    yield 0.3
    shot(game, "10_results_tracking.png")
    game.drills["color_pick"]["options"]["duration_s"] = 8
    game.autoplayer = Bot(0.6, seed=2)
    game.start_drill("color_pick", "P3")
    for _ in range(60):
        yield 0.2
        if len(game.ents) >= 3:
            break
    check("color pick shows a wave of targets", len(game.ents) >= 3, f"{len(game.ents)} targets")
    shot(game, "11_color_pick.png")
    game.session.abandon()
    for did in ("sequence_shot", "bounce_shot", "hop_shot", "reactive_follow", "long_range"):
        game.drills[did]["options"]["duration_s"] = 8
        game.autoplayer = Bot(0.6, seed=3)
        game.start_drill(did, "P3")
        yield 4.5
        shot(game, f"13_{did}.png")
        check(f"{did} runs in the real window", game.screen == "play" and game.session.phase == "running")
        game.session.abandon()
    game.show("menu")

    # 6. profile screen
    game.show("profile")
    yield 0.4
    shot(game, "12_profile.png")


def main():
    app = APP['app'] = Ursina(title="Aim Coach playtest", borderless=False, fullscreen=False, size=(1280, 720), vsync=False,
                 development_mode=False, editor_ui_enabled=False)
    game = AimCoachApp()
    game.build()
    Script(scenario(game))
    app.run()


if __name__ == "__main__":
    main()
