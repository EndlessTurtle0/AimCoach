"""Sound effects. Short synthesized sounds are written to assets/sfx the first time (or by tools/make_sfx.py),
so there are no audio files to download or license. Playback never raises: no sound device means silence."""
import math
import os
import random
import struct
import wave

from . import paths

SR = 22050


def _env(i, n, attack=0.004, decay=7.0):
    t = i / SR
    a = min(1.0, t / attack) if attack > 0 else 1.0
    return a * math.exp(-decay * (i / max(n, 1)))


def synth(notes, dur, vol=0.5, decay=7.0, harmonics=((1, 1.0), (2, 0.3), (3, 0.12)), sweep=0.0, noise=0.0, seed=1):
    """notes: list of (start_fraction, freq). Returns int16 samples."""
    rng = random.Random(seed)
    n = int(SR * dur)
    out = [0.0] * n
    for start, f0 in notes:
        s0 = int(start * n)
        for i in range(s0, n):
            j = i - s0
            f = f0 * (1.0 + sweep * j / n)
            v = sum(a * math.sin(2 * math.pi * f * h * j / SR) for h, a in harmonics)
            out[i] += v * _env(j, n - s0, decay=decay)
    if noise:
        for i in range(min(n, int(SR * 0.012))):
            out[i] += (rng.random() * 2 - 1) * noise * (1 - i / (SR * 0.012))
    peak = max(1e-6, max(abs(x) for x in out))
    return [int(32767 * vol * x / peak) for x in out]


def write_wav(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", s) for s in samples))


def build_all(folder):
    os.makedirs(folder, exist_ok=True)
    semitone = lambda base, k: base * 2 ** (k / 12.0)
    sounds = {}
    for i in range(8):  # hit sounds climb in pitch with the combo
        sounds[f"hit_{i}"] = synth([(0, semitone(880, i * 1.5))], 0.11, 0.55, decay=9, noise=0.35, seed=i)
    sounds["miss"] = synth([(0, 150)], 0.13, 0.4, decay=10, harmonics=((1, 1.0), (2, 0.5)), sweep=-0.35)
    sounds["spawn"] = synth([(0, 520)], 0.05, 0.18, decay=9)
    sounds["tick"] = synth([(0, 660)], 0.07, 0.4, decay=8)
    sounds["go"] = synth([(0, 990), (0.0, 1485)], 0.25, 0.5, decay=6)
    sounds["ui_hover"] = synth([(0, 1500)], 0.025, 0.12, decay=10)
    sounds["ui_click"] = synth([(0, 820)], 0.06, 0.3, decay=9)
    sounds["pause"] = synth([(0, 600), (0.5, 450)], 0.16, 0.35, decay=6)
    sounds["resume"] = synth([(0, 450), (0.5, 600)], 0.16, 0.35, decay=6)
    sounds["timeout"] = synth([(0, 110)], 0.2, 0.35, decay=6, harmonics=((1, 1.0), (1.5, 0.6)))
    sounds["finish"] = synth([(0, 523), (0.25, 659), (0.5, 784)], 0.7, 0.55, decay=4)
    sounds["best"] = synth([(0, 784), (0.2, 988), (0.4, 1175), (0.6, 1568)], 0.95, 0.55, decay=3.5)
    sounds["levelup"] = synth([(0, 392), (0.18, 523), (0.36, 659), (0.54, 784), (0.72, 1047)], 1.1, 0.55, decay=3)
    for name, samples in sounds.items():
        write_wav(os.path.join(folder, name + ".wav"), samples)
    return list(sounds)


def sfx_folder():
    return os.path.join(paths.assets_dir(), "sfx")


def ensure():
    d = sfx_folder()
    if not os.path.exists(os.path.join(d, "hit_0.wav")):
        try:
            build_all(d)
        except OSError:
            d = os.path.join(paths.data_dir(), "sfx")
            build_all(d)
    return d


class Sounds:
    """Lazy loader and player. Call play('hit', streak) and the right sound plays."""

    def __init__(self, enabled=True, volume=0.7):
        self.enabled = enabled
        self.volume = volume
        self.audio = {}
        self.folder = None
        self.broken = False

    def _get(self, name):
        if self.broken:
            return None
        try:
            if self.folder is None:
                self.folder = ensure()
            a = self.audio.get(name)
            if a is None:
                from ursina import Audio
                from pathlib import Path
                a = Audio(Path(os.path.join(self.folder, name + ".wav")), autoplay=False, loop=False)
                self.audio[name] = a
            return a
        except Exception:
            self.broken = True
            return None

    def play(self, name, streak=0, volume=1.0):
        if not self.enabled or self.volume <= 0:
            return
        if name == "hit":
            name = f"hit_{min(7, max(0, streak - 1) // 2)}"
        a = self._get(name)
        if a is not None:
            try:
                a.volume = max(0.0, min(1.0, self.volume * volume))
                a.play()
            except Exception:
                self.broken = True
