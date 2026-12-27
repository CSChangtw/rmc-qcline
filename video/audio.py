import subprocess, wave, numpy as np
from render import DUR, SHOTS
from voice import SAY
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

music = out; out = np.zeros((2, N))   # 以下音效另成一軌
ding = lambda t: (put(pluck(84), t, .3), put(pluck(88), t + .1, .3))   # 通過
tick = lambda t: put(pluck(91, .15, 30), t, .22)                        # 出現
buzz = lambda t: (put(pluck(50, .5, 7), t, .6), put(pluck(49, .5, 7), t + .18, .6))   # 不合格
a = [s[0] for s in SHOTS]
for t in a[1:]: put(whoosh(), t - .3, .45)
# 段落, 音效, 段落內秒數（對齊 render.py 的動作）
for k, f, ts in [(1, tick, (.3, .65, 1)), (1, ding, (2.9,)), (2, tick, (.7, 1.2, 1.7, 2.2, 2.7, 3.9, 4.6, 5.3)), (2, ding, (6.8,)), (3, buzz, (.3,)), (3, tick, (8, 8.6, 10.2, 12.6)),
                 (4, tick, (1.6, 6.4, 10.8)), (5, tick, (1, 1.9, 2.7, 3.6, 6.1, 9)), (5, ding, (14.3,)), (6, tick, (.9, 4.9, 8.6)), (7, ding, (.7, 2.05, 3.4))]:
    for t in ts: f(a[k] + t)

fx, out, cues = out, np.zeros((2, N)), []   # 旁白
for i, (k, t, s) in enumerate(SAY):
    x = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', f'voice/{i:02}.mp3', '-ar', str(SR), '-ac', '1', '-f', 'f32le', '-'], capture_output=True, check=True).stdout, 'f4')
    on = np.flatnonzero(np.abs(x) > .01) / SR; cues.append((a[k] + t + on[0], a[k] + t + on[-1], s))
    assert cues[-1][1] < SHOTS[k][1] and (i == 0 or cues[-1][0] > cues[-2][1]), f'旁白 {i} 超出段落或重疊'
    put(x / np.abs(x).max(), a[k] + t, 1.6)
talk = np.zeros(N)
for t0, t1, _ in cues: talk[round((t0 - .2) * SR):round((t1 + .2) * SR)] = 1
talk = np.convolve(talk[::441], np.ones(30) / 30, 'same').repeat(441)[:N]   # 0.3 秒漸變
f = SR * 2; music[:, -f:] *= np.linspace(1, 0, f)
out += music * (.5 - .32 * talk) + fx * (.5 - .25 * talk)
peak = np.abs(out).max(); assert np.isfinite(peak) and peak > 1e-3, '音訊無聲或含 NaN'
with wave.open('build/audio.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((out.T / peak * .85 * 32767).astype('<i2').tobytes())

ts = lambda t: f'{int(t // 3600):02}:{int(t // 60 % 60):02}:{int(t % 60):02},{int(t * 1000 % 1000):03}'
def wrap(s):   # 長句在最接近中間的標點斷成兩行
    s = s.replace('R M C', 'RMC'); c = [i + 1 for i, h in enumerate(s[:-1]) if h in '，。']
    k = min(c, key=lambda i: abs(i - len(s) / 2)) if len(s) > 18 and c else len(s); return (s[:k] + '\n' + s[k:]).strip()
with open('out/final.srt', 'w', encoding='utf-8') as w:
    for i, (t0, t1, s) in enumerate(cues, 1): w.write(f'{i}\n{ts(t0)} --> {ts(t1 + .2)}\n{wrap(s)}\n\n')
