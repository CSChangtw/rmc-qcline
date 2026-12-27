# 程式合成音訊

獨立成 `audio.py`，不到一秒就能跑完，改畫面時不必重算。只需要 numpy。時間點要和 `SHOTS` 的切換一致。

```python
import wave, numpy as np
SR, DUR, TAU = 44100, 6, 2 * np.pi
N, rng = round(DUR * SR), np.random.default_rng(7)
span = lambda d: np.arange(round(d * SR)) / SR
hz = lambda m: 440 * 2 ** ((m - 69) / 12)   # MIDI 音高

def filt(x, fc, high=False):   # 低通或高通
    f = np.fft.rfftfreq(len(x), 1 / SR); g = 1 / (1 + (f / fc) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * (1 - g if high else g), len(x))

def pluck(m, d=1.5):
    t = span(d); return sum(np.sin(TAU * hz(m) * k * t) / k ** 2 for k in (1, 2, 3)) * np.exp(-4 * t) * np.minimum(1, t / .005)
def pad(m, d):
    t = span(d); return (np.sin(TAU * hz(m) * t) + np.sin(TAU * hz(m) * 1.004 * t)) / 2 * np.minimum(1, np.minimum(t, d - t) / .4)
def whoosh(d=.5):   # 轉場
    t = span(d); return filt(rng.standard_normal(len(t)), 1800) * np.sin(np.pi * t / d) ** 2

out = np.zeros((2, N))
def put(x, t0, g=1, pan=.5):   # 超出片長的部分自動裁掉
    i = round(t0 * SR); x = x[:max(0, N - i)] * g
    out[0, i:i + len(x)] += x * (1 - pan); out[1, i:i + len(x)] += x * pan

CHORDS = [(57, 60, 64), (53, 57, 60), (60, 64, 67)]
for bar in range(DUR // 2):
    for m in CHORDS[bar % 3]: put(pad(m, 2), bar * 2, .25)
    for k in range(4): put(pluck(CHORDS[bar % 3][k % 3] + 12), bar * 2 + k / 2, .35, .3 + .4 * (k % 2))
put(whoosh(), 1.75, .6)   # 對齊 2 秒的換幕

fade = round(.5 * SR); out[:, -fade:] *= np.linspace(1, 0, fade)
peak = np.abs(out).max(); assert np.isfinite(peak) and peak > 1e-3, '音訊無聲或含 NaN'
with wave.open('build/audio.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((out.T / max(peak, 1) * .85 * 32767).astype('<i2').tobytes())
```

- 每個音開頭留 5 ms 淡入、結尾衰減到 0，否則有爆音。
- 配樂當背景，提示音對準畫面動作發生的那一格。
- 有旁白時配樂壓到約 -18 dB 以下。旁白檔由使用者提供或另用語音工具產生，先量出長度，再用它決定 `SHOTS` 的時間。
- 不使用來源或授權不明的音樂。
