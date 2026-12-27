# Python 2D

交付 `render.py`、`render.sh`，需要聲音時加 `audio.py`。

檢查環境（一次）：

```bash
python3 -c "import numpy, PIL"; which ffmpeg ffprobe; fc-list :lang=zh-tw file family | sort | head
```

沒有合適的中文字型時：Debian／Ubuntu 執行 `apt-get install -y fonts-noto-cjk`。`NotoSansCJK-*.ttc` 內含多個地區字形，**繁體台灣是 `index=3`**，預設的 0 是日文字形，「骨、直、角」等字會不同。macOS 可用 `/System/Library/Fonts/PingFang.ttc`，Windows 可用 `C:/Windows/Fonts/msjhbd.ttc`；index 用 `ImageFont.truetype(路徑, 20, index=i).getname()` 確認。

## render.sh

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p out build
python3 audio.py
python3 render.py | ffmpeg -v error -y -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 30 -i - -i build/audio.wav \
  -vf scale=out_color_matrix=bt709:out_range=tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart out/final.mp4
rm -r build
```

無聲影片刪去 `python3 audio.py`、`-i build/audio.wav` 和 `-c:a aac -b:a 192k`。

## render.py

```python
import sys, functools
from PIL import Image, ImageDraw, ImageFont
W, H, FPS, DUR = 1920, 1080, 30, 6
N = round(DUR * FPS)
BG, FG, ACC = (14, 20, 34), (238, 242, 248), (255, 150, 60)
clamp = lambda x: max(0, min(1, x))
ease = lambda x: (x := clamp(x)) * x * (3 - 2 * x)
mix = lambda a, b, u: tuple(round(p + (q - p) * u) for p, q in zip(a, b))

@functools.lru_cache(None)
def font(px): return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', px, index=3)

def text(d, xy, s, px, u=1, col=FG, anchor='mm'):   # u：0→1 淡入並上移
    d.text((xy[0], xy[1] + 40 * (1 - ease(u))), s, mix(BG, col, ease(u)), font(px), anchor)

def title(d, t):   # t：本幕開始後的秒數
    text(d, (W / 2, H / 2 - 60), '標題文字', 130, t / .6)
    text(d, (W / 2, H / 2 + 90), '副標一句話', 60, (t - .4) / .6, ACC)

def bars(d, t):
    text(d, (W / 2, 140), '各項數量（示意）', 72, t / .5)
    for i, (name, v) in enumerate([('甲', 40), ('乙', 75), ('丙', 58)]):
        u, y = ease((t - .4 - i * .25) / .8), 330 + i * 200
        text(d, (330, y), name, 60, u * 2, anchor='rm')
        if u > 0:
            d.rounded_rectangle((380, y - 50, 400 + 14 * v * u, y + 50), 16, ACC)
            text(d, (430 + 14 * v * u, y), str(round(v * u)), 60, u * 2, anchor='lm')

SHOTS = [(0, 2, title), (2, 6, bars)]

def frame(t):
    im = Image.new('RGB', (W, H), BG); d = ImageDraw.Draw(im)
    for t0, t1, fn in SHOTS:
        if t0 <= t < t1: fn(d, t - t0)
    d.rectangle((0, H - 10, W * t / DUR, H), ACC)
    return im

if __name__ == '__main__':
    for i in range(N):
        sys.stdout.buffer.write(frame(i / FPS).tobytes())
        if (i + 1) % 180 == 0: print(f'frame {i + 1}/{N}', file=sys.stderr)
```

## 預覽縮圖表

`frame(t)` 只看 `t`，所以直接匯入即可，不必算完整支影片：

```bash
T=$(mktemp -d); PYTHONDONTWRITEBYTECODE=1 python3 -c "
import sys; sys.path.insert(0, '.'); import render as r; from PIL import Image
ts = [.3, 1, 1.9, 2.3, 2.8, 3.3, 4, 5.5]; w, h = 480, 480 * r.H // r.W; s = Image.new('RGB', (4 * w, 2 * h))
for i, t in enumerate(ts): s.paste(r.frame(t).resize((w, h)), (i % 4 * w, i // 4 * h))
s.save('$T/sheet.jpg', quality=92)"; echo $T/sheet.jpg
```

## 訣竅

- 靜態背景（漸層、格線、圖片）用 `lru_cache` 函式畫一次，每格 `.copy()`。
- PIL 的圓與斜線有鋸齒：以 2 倍尺寸畫好再縮小，或只對該圖層這樣做。
- 半透明效果畫在 `RGBA` 圖層再 `alpha_composite`；大面積模糊先縮小、模糊、再放大。
- 中文沒有空格，長句要自己斷行：依 `font(px).getlength(s)` 逐字累加，標點不放行首。
- 每格超過 0.1 秒且影片長時，把影格編號分給 `multiprocessing.Pool.imap(..., chunksize=8)`，它會依序輸出。
- Matplotlib：圖與物件只建一次，每格用 `set_data` 更新，再取 `np.asarray(fig.canvas.buffer_rgba())[..., :3].tobytes()`；中文要設 `font.family`。Manim：一個 `Scene` 走一張節拍表。
