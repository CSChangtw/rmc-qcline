---
name: nano-code2video
description: 用程式碼直接算繪出影片（mp4），以最少的程式與回合數一次做對：動態圖形、原理解說動畫、數據動畫、片頭片尾、3D 場景運鏡、shader 特效，並可用程式合成同步音效與配樂（依 NVlabs/nanolize 的 nano-code2video）。使用者說「用程式做影片／動畫」「做一支解說動畫」「動態圖表影片」「3D 動畫」「code2video」，或指名 Three.js、Blender、GLSL、moderngl、Manim、Matplotlib、C++ 產生影片時使用，即使只說「做一段 10 秒的動畫 mp4」也適用。不適用：把現成圖卡加配音做成直式教學片、節氣或節日祝福片（各有專用技能）、剪輯既有影片、網頁上的互動動畫。
---

# Nano Code2Video：用最少的程式做出完整影片

目標是準確做出需求描述的影片，同時程式短、回合少。省下來的是鷹架，不是畫面：不可為了程式短而刪掉需求裡的元素、音效或質感。

總花費大多來自「回合數 × 上下文長度」，不是程式本身。所以先想清楚、一次寫好、集中看圖，比反覆小修划算。

## 1. 定規格

從需求取出尺寸、fps、長度、分鏡、文字、音效。沒指定就用 1920×1080、30 fps（短影音用 1080×1920），長度依內容決定，並在回報時說明採用的值。只有答案會讓整支片重做時才先問，例如完全不知道主題。

畫面上的數字、名稱、步驟要有出處。來自使用者的資料照抄；自己補的示意數字要標「示意」。

## 2. 選技術，只讀那一份參考檔

| 內容 | 技術 | 參考檔 |
|---|---|---|
| 圖文、流程、數據動畫、中文多（預設） | Python 2D（PIL、Matplotlib） | `references/python2d.md` |
| 3D 物件、運鏡、材質光影 | Three.js | `references/threejs.md` |
| 整面特效、流體、分形、光線步進 | moderngl + GLSL | `references/other-stacks.md` |
| 擬真材質與光線，且有 Blender | Blender | `references/other-stacks.md` |
| 大量粒子、逐像素運算 | C++17 | `references/other-stacks.md` |

需要聲音時加讀 `references/audio.md`。使用者指名技術就照做。

用**一次**指令檢查參考檔列出的工具與中文字型，再動手寫。缺套件先裝；裝不了就換可行的技術並告知使用者。

## 3. 檔案與結構

交付 1–4 個檔案，全在同一層，`bash render.sh` 用不到的就不放進去。

- **規格寫成常數**：`W, H, FPS, DUR` 放在檔案最上方，影格數 `N = round(DUR * FPS)`、音訊取樣數 `round(DUR * 44100)`。
- **分鏡是一張表**：`SHOTS = [(開始, 結束, 函式或參數), ...]`，由一個迴圈驅動。不要每一幕各寫一支腳本。改時間只動一處。
- **畫面只由時間 `t` 決定**：不累積狀態、不讀系統時間，亂數固定種子。這樣才能直接跳到任一秒預覽，重跑結果也相同。
- **共用函式先寫**：`ease`、`lerp`、字型快取、文字、卡片；其餘第二次重複才抽出。
- **直接串流**：影格經 pipe 送進 ffmpeg，不先存成大量 PNG（Blender 除外）。

除非使用者要求，不加命令列參數、草稿模式開關、設定檔、README、預覽網頁。參考檔骨架內建的預覽方式除外，它能省回合。不要把 `node_modules` 或第三方程式放進交付資料夾。

## 4. 畫質底線

精簡是程式的事，畫面不能簡陋：

- 1080p 內文字級至少 48 px、標題至少 90 px（720p 至少 40 px），和背景明顯對比。直式影片上下約 15% 避開平台介面。
- 有開場與結尾畫面，段落看得出進度。每段文字停留時間夠讀，中文約每秒 4–5 字再加 1 秒。
- 進出場用緩動，不要瞬間跳出；同時間只有一個視覺重點。
- 中文一定要指定有繁體字形的字型並看圖確認。缺字會變成空白方框，程式不會報錯。

## 5. 流程

1. 一次檢查環境，寫完全部檔案。
2. 抽 6–8 個時間點（涵蓋每一幕，含轉場）拼成**一張**縮圖表，看一次，一併修正構圖、重疊、出界、缺字、對比，再看一張確認。通常兩輪內完成。
3. 執行一次 `bash render.sh`。算繪時間長就放背景等待，不要頻繁查詢。
4. 驗收：在專案資料夾執行下列指令，然後看 `$T/qa.jpg`。

```bash
T=$(mktemp -d); F=out/final.mp4
ffprobe -v error -count_frames -show_entries stream=codec_type,width,height,r_frame_rate,nb_read_frames,duration -of compact $F
ffmpeg -hide_banner -i $F -af volumedetect -vn -f null - 2>&1 | grep -E 'mean_volume|max_volume'
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 $F)
ffmpeg -v error -y -i $F -vf "fps=8/$D,scale=480:-2,tile=4x2" -frames:v 1 -q:v 2 $T/qa.jpg; echo $T/qa.jpg
```

確認尺寸、fps、影格數等於規格，影音長度一致（AAC 可差不到 0.05 秒），音量不是 -91 dB（無聲）也沒有頂到 0 dB。沒有音軌時略過音量那行。影音長度不合要改影格數或取樣數，不要用 `-shortest` 掩蓋。

`render.sh` 保留 `set -euo pipefail`，讓編譯、shader 或算繪失敗時立即停下。

回報時給影片檔、規格、怎麼重新產生（`bash render.sh`），以及自行假設或無法確認的事，例如聲音只驗了長度與音量，沒有實際聽過。

## 來源

改寫自 [NVlabs/nanolize](https://github.com/NVlabs/nanolize)（commit `ea6433f`，Apache-2.0，見 `LICENSE.txt`）的 nano-code2video，非官方版本。`assets/capture.cjs` 為原檔未修改。原專案另有需要 Slurm 叢集與多張 GPU 的多 agent 製片系統，不在本技能範圍。
