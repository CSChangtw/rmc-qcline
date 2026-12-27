import wave, numpy as np
from render import DUR, SHOTS
SR, TAU = 44100, 2 * np.pi
N, rng = round(DUR * SR), np.random.default_rng(7)
span = lambda d: np.arange(round(d * SR)) / SR
hz = lambda m: 440 * 2 ** ((m - 69) / 12)
def low(x, fc): return np.fft.irfft(np.fft.rfft(x) / (1 + (np.fft.rfftfreq(len(x), 1 / SR) / fc) ** 4), len(x))
def pluck(m, d=1.4, k=4): t = span(d); return sum(np.sin(TAU * hz(m) * h * t) / h ** 2 for h in (1, 2, 3)) * np.exp(-k * t) * np.minimum(1, t / .005) * np.minimum(1, (d - t) / .05)
def pad(m, d): t = span(d); return (np.sin(TAU * hz(m) * t) + np.sin(TAU * hz(m) * 1.004 * t)) / 2 * np.minimum(1, np.minimum(t, d - t) / .5)
def whoosh(d=.6): t = span(d); return low(rng.standard_normal(len(t)), 1500) * np.sin(np.pi * t / d) ** 2
out = np.zeros((2, N))
def put(x, t0, g=1, pan=.5):
    i = round(t0 * SR); x = x[:max(0, N - i)] * g
    out[0, i:i + len(x)] += x * (1 - pan); out[1, i:i + len(x)] += x * pan

CHORDS = [(48, 60, 64, 67), (45, 57, 60, 64), (53, 57, 60, 65), (43, 59, 62, 67)]   # C Am F G，每和弦 2.5 秒
for bar in range(DUR * 2 // 5):
    c = CHORDS[bar % 4]; t0 = bar * 2.5
    for m in c: put(pad(m, 2.9), t0, .13)
    for k in range(4): put(pluck(c[1 + k % 3] + 12), t0 + k * .625, .13, .3 + .4 * (k % 2))

ding = lambda t: (put(pluck(84), t, .3), put(pluck(88), t + .1, .3))   # 通過
tick = lambda t: put(pluck(91, .15, 30), t, .22)                        # 填入、出現
buzz = lambda t: (put(pluck(50, .5, 7), t, .6), put(pluck(49, .5, 7), t + .18, .6))   # 不合格
a = [s[0] for s in SHOTS]
for t in a[1:]: put(whoosh(), t - .3, .45)
for t in (.3, .65, 1): tick(a[1] + t)
ding(a[1] + 2.9)
for i in range(5): tick(a[2] + .7 + i * .5)
for i in range(3): tick(a[2] + 3.9 + i * .7)
ding(a[2] + 6.2); buzz(a[3] + .3); tick(a[3] + 4.9)
for i in range(3): tick(a[3] + 5.7 + i * .8); tick(a[4] + 1.6 + i * 1.5); tick(a[6] + 1.8 + i * .9); ding(a[7] + .6 + i * .6)
for i in range(4): tick(a[5] + .8 + i)
ding(a[5] + 4.8)

f = SR * 2; out[:, -f:] *= np.linspace(1, 0, f)
peak = np.abs(out).max(); assert np.isfinite(peak) and peak > 1e-3, '音訊無聲或含 NaN'
with wave.open('build/audio.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((out.T / peak * .8 * 32767).astype('<i2').tobytes())
