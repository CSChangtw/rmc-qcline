# Three.js

交付 `render.sh`、`capture.cjs`、`scene.js`，需要聲音時加 `audio.py`。沒有 GPU 也能跑，只是較慢。

檢查環境（一次）：

```bash
node -e "require('playwright-core');console.log(require.resolve('three'))"; which chromium google-chrome ffmpeg ffprobe
```

缺套件時裝在交付資料夾**外面**：`npm i --prefix <暫存目錄> three playwright-core`，再設定 `export NODE_PATH=<暫存目錄>/node_modules`。回報時要告訴使用者重跑也需要這兩個套件。

## capture.cjs：複製，不要重寫

```bash
cp <本技能資料夾>/assets/capture.cjs . && sed -i '4s/.*/const W=1920,H=1080,FPS=30,DUR=6,N=Math.round(FPS*DUR)/' capture.cjs
```

只有第 4 行隨規格改動（macOS 用 `sed -i ''`），其餘不動，沒出錯就不必讀它。它會開無頭瀏覽器、逐格呼叫 `draw(t)`、把像素直接送進 ffmpeg，遇到頁面或 WebGL 錯誤立即以非零狀態結束。

- 完整算繪：`node capture.cjs build/silent.mp4`
- 預覽指定秒數（半尺寸 `f01.jpg` 起）：`node capture.cjs <目錄> 1 3 5`

## render.sh

```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p out build
python3 audio.py
node capture.cjs build/silent.mp4
ffmpeg -v error -y -i build/silent.mp4 -i build/audio.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k -movflags +faststart out/final.mp4
rm -r build
```

無聲影片改成 `node capture.cjs out/final.mp4`，並刪去音訊與合併兩步。

## scene.js

```js
import * as THREE from 'three'
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js'
const {sin, cos, PI} = Math, V = (...a) => new THREE.Vector3(...a)
const ease = x => (x = Math.min(1, Math.max(0, x))) * x * (3 - 2 * x)
// 開始, 結束, 相機起點, 相機終點, 注視點
const SHOTS = [[0, 2, V(0, 1.5, 9), V(0, 1.5, 6), V(0, 1, 0)], [2, 6, V(-5, 3, 5), V(5, 2.5, 5), V(0, .6, 0)]]

window.initFilm = async (W, H) => {
  const r = new THREE.WebGLRenderer({antialias: true, preserveDrawingBuffer: true}); r.setSize(W, H, false)
  r.shadowMap.enabled = true; r.toneMapping = THREE.ACESFilmicToneMapping
  const s = new THREE.Scene(), cam = new THREE.PerspectiveCamera(40, W / H, .1, 100)
  s.background = new THREE.Color(0x101a2c); s.fog = new THREE.Fog(0x101a2c, 9, 24)
  const sun = new THREE.DirectionalLight(0xffe2c0, 3); sun.position.set(4, 7, 5); sun.castShadow = true
  s.add(new THREE.HemisphereLight(0xaaccff, 0x223344, 1.2), sun)
  const add = (geo, color, x, y, z) => { const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({color, roughness: .45})); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; s.add(m); return m }
  add(new THREE.PlaneGeometry(60, 60), 0x2a3a55, 0, 0, 0).rotation.x = -PI / 2
  const boxes = [-2, 0, 2].map((x, i) => add(new RoundedBoxGeometry(1, 1, 1, 4, .1), [0xff8844, 0x44bbff, 0x66dd88][i], x, .5, 0))

  // 中文字：畫在 canvas 再當貼圖；大小跟著 H，半尺寸預覽才會一致
  const label = (str, px, y) => {
    const c = Object.assign(document.createElement('canvas'), {width: W, height: Math.ceil(px * 1.5 * H / 1080)}), g = c.getContext('2d')
    g.font = `bold ${px * H / 1080}px "Noto Sans CJK TC","PingFang TC","Microsoft JhengHei",sans-serif`
    g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.fillText(str, W / 2, c.height / 2)
    const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace
    const m = new THREE.Mesh(new THREE.PlaneGeometry(2, 2 * c.height / H), new THREE.MeshBasicMaterial({map, transparent: true, depthTest: false, toneMapped: false}))
    m.position.y = y; hud.add(m); return m
  }
  const hud = new THREE.Scene(), hudCam = new THREE.OrthographicCamera(-1, 1, 1, -1, -1, 1)
  const head = label('標題文字', 130, .6); r.autoClear = false

  return {gl: r.getContext(), draw(t) {
    const [t0, t1, a, b, look] = SHOTS.find(k => t < k[1]) ?? SHOTS.at(-1)
    cam.position.lerpVectors(a, b, ease((t - t0) / (t1 - t0))); cam.lookAt(look)
    boxes.forEach((m, i) => { m.scale.setScalar(.001 + ease((t - .3 - i * .2) / .6)); m.position.y = .5 * m.scale.x + .15 * (1 + sin(t * 2 + i)); m.rotation.y = t * .6 + i })
    head.material.opacity = ease(t / .5) * ease((2 - t) / .4)
    r.clear(); r.render(s, cam); r.render(hud, hudCam)
  }}
}
```

- `draw(t)` 只能依賴 `t`，不用 `Clock`、`requestAnimationFrame` 或 `Math.random()`；尺寸一律由傳入的 `W, H` 推算。
- 重複物件超過數十個用 `InstancedMesh`；粒子用 `Float32Array` 加 `Points`。
- 全螢幕後製平面設 `frustumCulled = false`，否則相機轉動時會出現黑格。

## 預覽縮圖表

```bash
T=$(mktemp -d); node capture.cjs $T .5 1 1.8 2.2 4 5.8 && ffmpeg -v error -y -framerate 1 -i $T/f%02d.jpg -vf scale=480:-2,tile=3x2 -frames:v 1 -q:v 2 $T/sheet.jpg; echo $T/sheet.jpg
```
