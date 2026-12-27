# moderngl、C++17、Blender

目錄：[moderngl + GLSL](#moderngl--glsl)｜[C++17](#c17)｜[Blender](#blender)

需要聲音時一律用 `audio.md` 的 `audio.py`，在算繪前產生 `build/audio.wav`。

## moderngl + GLSL

交付 `render.py`、`scene.frag`、`render.sh`。檢查：`python3 -c "import moderngl as m; print(m.create_standalone_context(backend='egl').info['GL_RENDERER'])"`。顯示 `llvmpipe` 表示用 CPU 算，複雜 shader 會很慢，先量一格再估總時間。Linux 缺 EGL 時安裝 `libegl1 libgl1-mesa-dri`；macOS、Windows 去掉 `backend='egl'`。

```python
import sys, moderngl, numpy as np
W, H, FPS, DUR = 1920, 1080, 30, 6
SHOTS = [(0, 3, 1), (3, 6, 2)]   # 開始, 結束, SCENE 編號
ctx = moderngl.create_standalone_context(backend='egl')
fbo = ctx.simple_framebuffer((W, H)); fbo.use()
quad = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], 'f4'))
VS = '#version 330\nin vec2 p; void main() { gl_Position = vec4(p, 0, 1); }'
def scene(i):
    pr = ctx.program(vertex_shader=VS, fragment_shader=f'#version 330\n#define SCENE {i}\n' + open('scene.frag').read())
    pr['R'] = W, H
    return pr, ctx.simple_vertex_array(pr, quad, 'p')
SCENES = {i: scene(i) for *_, i in SHOTS}
def frame(t):
    t0, t1, i = next(s for s in SHOTS if t < s[1]); pr, vao = SCENES[i]
    pr['T'] = t - t0, t1 - t0   # 本幕時間, 本幕長度
    vao.render(moderngl.TRIANGLE_STRIP); return fbo.read(components=3, alignment=1)
if __name__ == '__main__':
    for i in range(round(DUR * FPS)):
        sys.stdout.buffer.write(frame(i / FPS))
        if (i + 1) % 180 == 0: print('frame', i + 1, file=sys.stderr)
```

```glsl
uniform vec2 R, T; out vec4 o;
void main() {
  vec2 p = (2. * gl_FragCoord.xy - R) / R.y; float t = T.x; vec3 c;
#if SCENE == 1
  c = .5 + .5 * cos(6.283 * (length(p) - t * .2) + vec3(0, 2, 4));
#elif SCENE == 2
  c = mix(vec3(.05, .08, .16), vec3(1, .6, .25), smoothstep(.02, 0., abs(p.y - .4 * sin(p.x * 4. + t * 2.))));
#endif
  o = vec4(c * smoothstep(0., .4, t) * smoothstep(0., .4, T.y - t), 1);
}
```

- `render.sh` 用 `python2d.md` 那份，濾鏡改成 `-vf vflip,scale=out_color_matrix=bt709:out_range=tv`（OpenGL 由下往上存）。
- shader 沒用到的 uniform 會被編譯器移除，對它賦值會出 `KeyError`。
- 中文字用 PIL 畫成貼圖再疊上，不要在 shader 裡刻字。
- 預覽：匯入 `render`，以 `Image.frombytes('RGB', (W, H), r.frame(t)).transpose(Image.FLIP_TOP_BOTTOM)` 拼圖。

## C++17

交付 `render.cpp`、`render.sh`。程式把 `rgb24` 影格寫到 stdout，進度寫到 stderr。`render.sh` 用 `python2d.md` 那份，把 `python3 render.py |` 換成：

```bash
g++ -O3 -std=c++17 -fopenmp render.cpp -o build/render
build/render |
```

```cpp
#include <cmath>
#include <cstdio>
#include <vector>
const int W = 1920, H = 1080, FPS = 30, DUR = 6, N = FPS * DUR;
int main() {
  std::vector<unsigned char> b(W * H * 3);
  for (int f = 0; f < N; f++) {
    float t = float(f) / FPS;
    #pragma omp parallel for
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
      float u = (2.f * x - W) / H, v = (2.f * y - H) / H, r = std::hypot(u, v);
      for (int c = 0; c < 3; c++) b[(y * W + x) * 3 + c] = 127.5f + 127.5f * std::cos(12 * r - 3 * t + c);
    }
    if (std::fwrite(b.data(), 1, b.size(), stdout) != b.size()) return 1;
    if ((f + 1) % 180 == 0) std::fprintf(stderr, "frame %d/%d\n", f + 1, N);
  }
}
```

中文多的片子不適合用 C++；需要少量文字時，用 PIL 先產生字圖，或在 ffmpeg 加 `drawtext`。

## Blender

交付 `scene.py`、`render.sh`。需要已安裝 Blender（原專案用 4.5 LTS），無 GPU 時 Cycles 很慢（4 核心 CPU 上，這個簡單場景的 1080p 單格約需一分鐘，6 秒影片要數小時），先量一格並把估計時間告訴使用者，必要時改用 Three.js。

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p out build
python3 audio.py
blender -b --python-exit-code 1 -P scene.py -a
ffmpeg -v error -y -framerate 30 -i build/f%04d.png -i build/audio.wav \
  -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart out/final.mp4
rm -r build
```

`--python-exit-code 1` 不可省，否則 Python 出錯時 Blender 仍回報成功。

```python
import bpy, _cycles, os
from mathutils import Vector
DUR = 6; bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene; r = sc.render
r.engine = 'CYCLES'; OIDN = _cycles.with_openimagedenoise
sc.cycles.use_denoising, sc.cycles.samples = OIDN, 32 if OIDN else 128   # Ubuntu 套件版沒有降噪，不關會直接失敗
r.resolution_x, r.resolution_y, r.fps = 1920, 1080, 30
r.filepath = os.path.join(os.getcwd(), 'build/f')   # 產生 build/f0001.png
sc.frame_start, sc.frame_end = 1, round(DUR * 30)
sc.world = bpy.data.worlds.new('w'); sc.world.color = .05, .07, .12

def mat(rgb, rough=.4):
    m = bpy.data.materials.new('m'); m.use_nodes = True; n = m.node_tree.nodes['Principled BSDF'].inputs
    n['Base Color'].default_value = *rgb, 1; n['Roughness'].default_value = rough; return m
PROPS = [('plane', (0, 0, 0), 60, (.1, .14, .22)), ('cube', (-2, 0, .5), 1, (1, .3, .08)), ('uv_sphere', (0, 0, .5), 1, (.1, .5, 1)), ('cone', (2, 0, .5), 1, (.2, .8, .3))]
for kind, loc, size, rgb in PROPS:
    size = {'size': size} if kind in ('plane', 'cube') else {'radius1' if kind == 'cone' else 'radius': size / 2}
    if kind == 'cone': size['depth'] = 1
    getattr(bpy.ops.mesh, f'primitive_{kind}_add')(location=loc, **size); bpy.context.object.data.materials.append(mat(rgb))
    if kind == 'uv_sphere': bpy.ops.object.shade_smooth()
bpy.ops.object.light_add(type='AREA', location=(4, -4, 6)); sun = bpy.context.object
sun.data.energy, sun.data.size = 900, 3; sun.rotation_euler = (-sun.location).to_track_quat('-Z', 'Y').to_euler()

bpy.ops.object.camera_add(); cam = sc.camera = bpy.context.object
CAM = [(1, (0, -9, 2), (0, 0, .8)), (60, (0, -8, 2), (0, 0, .8)), (180, (5, -5, 3), (0, 0, .5))]   # 影格, 位置, 注視點
for f, pos, look in CAM:
    cam.location = pos; cam.rotation_euler = (Vector(look) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.keyframe_insert('location', frame=f); cam.keyframe_insert('rotation_euler', frame=f)
```

預覽指定影格：把 `-a` 換成 `-f 30 -f 90 -f 150`（單次指令，不寫進檔案）。畫面中文用文字物件時要載入中文字型檔：`bpy.data.fonts.load(路徑)`。
