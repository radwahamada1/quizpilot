"""The promo soundtrack, synthesised from scratch: a music bed plus effects timed to the events in video.html."""
import wave

import numpy as np
from scipy.signal import butter, sosfilt

SR, LENGTH, BPM = 48000, 52.0, 120
BEAT = 60 / BPM
rng = np.random.default_rng(7)
N = int(SR * LENGTH)


def hz(note):  # MIDI note number to frequency
    return 440.0 * 2 ** ((note - 69) / 12)


def lp(x, f, order=2):
    return sosfilt(butter(order, f, "low", fs=SR, output="sos"), x)


def hp(x, f, order=2):
    return sosfilt(butter(order, f, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], "band", fs=SR, output="sos"), x)


def env(n, a, r, curve=4.0):
    t = np.arange(n) / SR
    return np.minimum(1, t / max(a, 1e-4)) * np.exp(-curve * t / max(r, 1e-4))


class Track:
    def __init__(self):
        self.l, self.r = np.zeros(N), np.zeros(N)

    def add(self, t, x, gain=1.0, pan=0.0):
        i = int(t * SR)
        if i >= N or i + len(x) <= 0:
            return
        if i < 0:
            x, i = x[-i:], 0
        x = x[: N - i] * gain
        k = min(len(x) // 2, int(0.006 * SR))            # short fades at both ends, so no sound starts or stops with a click
        if k > 1:
            x = x.copy()
            x[:k // 6 + 1] *= np.linspace(0, 1, k // 6 + 1)
            x[-k:] *= np.linspace(1, 0, k)
        self.l[i:i + len(x)] += x * np.sqrt((1 - pan) / 2) * 1.41
        self.r[i:i + len(x)] += x * np.sqrt((1 + pan) / 2) * 1.41


def saw(f, n, detune=0.0):
    t = np.arange(n) / SR
    out = np.zeros(n)
    for d in (-detune, 0, detune):
        out += 2 * ((t * f * (1 + d)) % 1) - 1
    return out / 3


def sine(f, n, phase=0.0):
    return np.sin(2 * np.pi * f * np.arange(n) / SR + phase)


# ---------- instruments ----------
def pad(notes, dur):
    n = int(dur * SR)
    x = sum(saw(hz(m), n, 0.004) for m in notes) / len(notes)
    x = lp(x, 1400)
    a = np.minimum(1, np.arange(n) / (0.6 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.6 * SR))
    return x * a


def pluck(m, dur=0.35):
    n = int(dur * SR)
    x = (saw(hz(m), n) * 0.6 + sine(hz(m) * 2, n) * 0.4) * env(n, 0.003, dur, 5)
    return lp(x, 3200)


def bass(m, dur):
    n = int(dur * SR)
    return lp(sine(hz(m), n) + 0.3 * saw(hz(m), n), 400) * env(n, 0.005, dur * 1.4, 2.5)


def kick():
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 45 + 110 * np.exp(-t * 28)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.45, 7)


def hat(open_=False):
    n = int((0.18 if open_ else 0.05) * SR)
    return hp(rng.standard_normal(n), 7000) * env(n, 0.001, n / SR, 6) * 0.5


def clap():
    n = int(0.25 * SR)
    x = bp(rng.standard_normal(n), 900, 2600)
    e = sum(env(n, 0.001, 0.2, 9) * (np.arange(n) >= int(d * SR)) for d in (0, 0.012, 0.024))
    return x * e * 0.5


# ---------- effects ----------
def whoosh(dur=0.9, rise=True):
    n = int(dur * SR)
    x = rng.standard_normal(n)
    out = np.zeros(n)
    steps = 24
    for k in range(steps):  # a band of noise sweeping up (or down), built from short filtered slices
        a, b = k * n // steps, (k + 1) * n // steps
        fr = k / steps if rise else 1 - k / steps
        c = 300 * (25 ** fr)
        out[a:b] = bp(x[a:b + 200][: b - a], c * 0.7, min(c * 1.4, SR / 2 - 100))
    shape = np.sin(np.pi * np.arange(n) / n) ** 2
    return out * shape * 0.9


def riser(dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 120 * (8 ** (t / dur))
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.3
    noise = bp(rng.standard_normal(n), 1500, 7000) * 0.12
    return lp(tone + noise, 6000) * (t / dur) ** 2


def impact():
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    boom = np.sin(2 * np.pi * np.cumsum(38 + 70 * np.exp(-t * 9)) / SR) * env(n, 0.002, 2.0, 2.2)
    crack = lp(rng.standard_normal(n), 3000) * env(n, 0.001, 0.25, 8) * 0.5
    return boom + crack


def chime(m, dur=2.0):
    n = int(dur * SR)
    x = sum(sine(hz(m) * k, n) * a * env(n, 0.002, dur / (1 + k * 0.6), 3) for k, a in ((1, 1), (2.76, .35), (5.4, .15), (8.9, .06)))
    return x * 0.5


def pop(m=84):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    f = hz(m) * (1 + 1.2 * np.exp(-t * 40))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.001, 0.16, 6) * 0.7


def tick():
    n = int(0.03 * SR)
    return hp(rng.standard_normal(n), 3000) * env(n, 0.0005, 0.03, 10) * 0.6


def key_click():
    n = int(0.04 * SR)
    return (bp(rng.standard_normal(n), 1800, 6000) * 0.5 + sine(2200, n) * 0.15) * env(n, 0.0005, 0.04, 9)


def sparkle(dur=0.8):
    n = int(dur * SR)
    out = np.zeros(n)
    for k in range(14):
        i = int(rng.uniform(0, 0.75) * n)
        g = chime(rng.choice([96, 100, 103, 107, 108]), 0.4)[: n - i] * 0.25
        out[i:i + len(g)] += g
    return out


# ---------- the score ----------
def write(path, footage):
    m = footage["marks"]
    music, fx = Track(), Track()

    # chords: Am  F  C  G, two seconds each
    prog = [(57, 60, 64), (53, 57, 60), (48, 55, 64), (55, 59, 62)]
    roots = [45, 41, 48, 43]
    for bar in range(26):
        t = bar * 2.0
        c = bar % 4
        if t < 5:          # intro: a low drone only
            if bar == 0:
                music.add(0, pad((45, 52), 5.2), 0.35)
            continue
        if t >= 50:
            break
        music.add(t, pad(prog[c], 2.3), 0.28 if t < 16.5 else 0.22)
        if t >= 10:
            for b in range(2):
                music.add(t + b, bass(roots[c], 0.9), 0.5)
        if 16.5 <= t < 37 or 45 <= t < 50:   # the arpeggio carries the demo and the end card
            arp = [prog[c][0] + 12, prog[c][1] + 12, prog[c][2] + 12, prog[c][1] + 24]
            for k in range(8):
                music.add(t + k * BEAT / 2, pluck(arp[k % 4]), 0.16, pan=-0.4 + 0.8 * (k % 2))
    music.add(50, pad((45, 57, 60, 64, 69), 2.0), 0.3)        # last chord

    for b in np.arange(16.5, 37.0, BEAT):                     # drums during the demo
        music.add(b, kick(), 0.55)
        music.add(b + BEAT / 2, hat(), 0.18, pan=0.3)
        if int((b - 16.5) / BEAT) % 2 == 1:
            music.add(b, clap(), 0.25)
    for b in np.arange(46.0, 50.0, BEAT):
        music.add(b, kick(), 0.45)
        music.add(b + BEAT / 2, hat(), 0.14, pan=0.3)
    for b in np.arange(38.0, 45.0, BEAT * 2):                 # features: lighter pulse
        music.add(b, kick(), 0.3)
        music.add(b + BEAT, hat(True), 0.1, pan=-0.3)

    # S1 word hits
    for i in range(4):
        a = 0.35 + i * 0.5
        fx.add(a, kick(), 0.5)
        fx.add(a, tick(), 0.4)
        fx.add(a, pluck(69 + [0, 3, 7, 12][i], 0.5), 0.25)
    fx.add(2.6, chime(76, 2.0), 0.18)
    # logo
    fx.add(3.55, riser(1.5), 0.5)
    fx.add(5.05, impact(), 0.8)
    fx.add(5.05, chime(81, 2.5), 0.3)
    fx.add(5.6, pluck(76, 0.4), 0.3, pan=-0.3)
    fx.add(5.85, pluck(81, 0.4), 0.3, pan=0.3)
    fx.add(6.5, sparkle(0.7), 0.6)
    for i in range(9):
        fx.add(6.3 + i * 0.06, tick(), 0.15, pan=-0.6 + i * 0.15)
    fx.add(7.5, chime(88, 1.6), 0.15)
    # transitions
    for t, rise in ((9.55, True), (16.1, True), (37.1, False), (44.6, True)):
        fx.add(t, whoosh(0.9, rise), 0.55)
    # S3 setup
    ready = m["setup_ready"] - m["setup_type"]
    hold = ready - 0.25
    fx.add(10.7, pop(79), 0.4)
    fx.add(11.0, pop(83), 0.4)
    for k in range(int((m["setup_check"] - m["setup_type"] - 0.4) / 0.055)):   # typing the key
        fx.add(11.0 + k * 0.055 + rng.uniform(-0.01, 0.01), key_click(), 0.25, pan=rng.uniform(-0.2, 0.2))
    tchk = 11.0 + (m["setup_check"] - m["setup_type"])
    fx.add(tchk, tick(), 0.5)
    fx.add(tchk, pop(86), 0.4)
    tok = 11.0 + hold
    for i, note in enumerate((79, 83, 86, 91)):
        fx.add(tok + i * 0.07, chime(note, 1.2), 0.18)
    # S4 answers
    run0 = m["run_start"]
    for i, c in enumerate(footage["cards"]):
        t = 16.5 + 1.0 + (c["t"] - run0)
        fx.add(t, pop(84 + [0, 2, 4, 5, 7, 9][i % 6]), 0.5)
        fx.add(t, tick(), 0.3)
    done = 16.5 + 1.0 + (m["run_done"] - run0)
    fx.add(done + 0.1, impact(), 0.45)
    for i, note in enumerate((69, 73, 76, 81, 85)):
        fx.add(done + 0.1 + i * 0.05, chime(note, 2.2), 0.16)
    fx.add(done + 0.15, sparkle(1.4), 0.7)
    # S5 tiles
    for i in range(6):
        fx.add(38.1 + i * 0.22, pop(72 + i * 2), 0.22)
    fx.add(41.6, sparkle(1.4), 0.35)
    # S6 end card
    fx.add(45.3, impact(), 0.5)
    fx.add(45.3, chime(81, 3.0), 0.25)
    for i in range(3):
        fx.add(47 + i * 0.3, pop(79 + i * 4), 0.3)
    fx.add(48.3, chime(88, 2.5), 0.14)

    # duck the music under the effects a little, then mix, master and fade
    level = lp(np.abs(fx.l) + np.abs(fx.r), 8, 1)
    duck = 1 / (1 + 1.5 * level)
    L = music.l * duck * 0.9 + fx.l
    R = music.r * duck * 0.9 + fx.r
    fade = np.ones(N)
    fade[-int(1.2 * SR):] = np.linspace(1, 0, int(1.2 * SR)) ** 2
    out = np.stack([L, R], 1) * fade[:, None]
    out = np.tanh(out / np.max(np.abs(out)) * 1.6) * 0.89          # soft limiter
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype("<i2").tobytes())
