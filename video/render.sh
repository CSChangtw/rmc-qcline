#!/usr/bin/env bash
# 品管系統解說動畫；需要 python3（numpy、Pillow）、ffmpeg、fonts-noto-cjk。輸出 out/final.mp4 與字幕 final.srt
# 改旁白文字時先執行 python3 voice.py
set -euo pipefail
cd "$(dirname "$0")"; mkdir -p out build
python3 audio.py
python3 render.py | ffmpeg -v error -y -f rawvideo -pix_fmt rgb24 -s 1920x1080 -r 30 -i - -i build/audio.wav \
  -vf scale=out_color_matrix=bt709:out_range=tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 \
  -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart out/final.mp4
rm -r build __pycache__
