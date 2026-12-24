import os
import tempfile
import unittest
import wave

from aim_coach import config, perf, paths, sfx


class Config(unittest.TestCase):
    def test_defaults_roundtrip_and_ignores_unknown_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["AIMCOACH_DATA"] = tmp
            try:
                self.assertFalse(config.exists())
                c = config.load()
                self.assertFalse(c["vsync"])
                c["fps_cap"] = 144
                c["junk"] = 1
                config.save(c)
                again = config.load()
                self.assertEqual(again["fps_cap"], 144)
                self.assertNotIn("junk", again)
                self.assertEqual(config.window_size({"window": "1600x900"}), ((1600, 900), False))
                self.assertEqual(config.window_size({"window": "fullscreen"}), (None, True))
            finally:
                del os.environ["AIMCOACH_DATA"]


class Perf(unittest.TestCase):
    def test_summary_and_low_percentile(self):
        m = perf.PerfMonitor()
        for _ in range(98):
            m.add(0.005)
        m.add(0.05)
        m.add(0.05)
        s = m.summary()
        self.assertGreater(s["fps"], 100)
        self.assertGreater(s["p99_ms"], 40)

    def test_advice_names_the_likely_causes(self):
        self.assertTrue(perf.advice("Mesa", "llvmpipe (LLVM 20)", False, 30))
        self.assertIn("High performance", perf.advice("Intel", "Intel(R) UHD Graphics", False, 60)[0])
        self.assertTrue(any("V-Sync" in t for t in perf.advice("NVIDIA", "RTX", True, 32)))
        self.assertEqual(perf.advice("NVIDIA", "RTX 4060", False, 240), [])
        self.assertTrue(perf.is_software("", "GDI Generic"))


class Sound(unittest.TestCase):
    def test_all_sounds_are_generated_as_valid_wavs(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = sfx.build_all(tmp)
            self.assertGreaterEqual(len(names), 18)
            for n in names:
                with wave.open(os.path.join(tmp, n + ".wav")) as w:
                    self.assertEqual(w.getframerate(), sfx.SR)
                    self.assertGreater(w.getnframes(), 500)


class Paths(unittest.TestCase):
    def test_data_dir_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["AIMCOACH_DATA"] = tmp
            try:
                self.assertEqual(paths.data_dir(), tmp)
                self.assertTrue(os.path.isdir(paths.logs_dir()))
            finally:
                del os.environ["AIMCOACH_DATA"]


if __name__ == "__main__":
    unittest.main()
