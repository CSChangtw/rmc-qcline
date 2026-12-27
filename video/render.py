import sys, functools
from math import sin, cos, pi
from multiprocessing import Pool
from PIL import Image, ImageDraw, ImageFont
W, H, FPS, DUR, S = 1920, 1080, 30, 100, 2   # S：以兩倍尺寸繪製再縮小，去鋸齒
N = round(DUR * FPS)
BG, CARD, NAVY, MUTE, LINE = (241, 243, 246), (255, 255, 255), (38, 56, 78), (98, 110, 126), (208, 214, 222)
ORG, OK, NG, INK = (232, 120, 20), (6, 160, 72), (217, 45, 40), (28, 34, 44)
ease = lambda x: (x := max(0, min(1, x))) * x * (3 - 2 * x)
lerp = lambda a, b, u: a + (b - a) * u
mix = lambda a, b, u: tuple(round(lerp(p, q, u)) for p, q in zip(a, b))
sc = lambda *a: tuple(round(v * S) for v in a)

@functools.lru_cache(None)
def font(px): return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', px * S, index=3)
@functools.lru_cache(None)
def logo(px):
    im = Image.open('../assets/brand/rmc-qcline-logo.png').convert('RGB').resize((px * S,) * 2, Image.LANCZOS)
    m = Image.new('L', im.size); k = px * S * .017; ImageDraw.Draw(m).ellipse((k, k, px * S - k, px * S - k), 255); return im, m

def text(d, x, y, s, px, col=INK, u=1, bg=BG, anchor='mm'):   # u：0→1 淡入上移
    if u > 0: d.text(sc(x, y + 24 * (1 - ease(u))), s, mix(bg, col, ease(u)), font(px), anchor)
def box(d, x0, y0, x1, y1, r=20, fill=CARD, line=None, w=0): d.rounded_rectangle(sc(x0, y0, x1, y1), r * S, fill, line, w * S)
def dot(d, x, y, r, fill): d.ellipse(sc(x - r, y - r, x + r, y + r), fill)
def path(d, pts, col, w, u=1):   # u：畫出的比例
    n = len(pts) - 1; k = u * n; out = [pts[0]]
    for i in range(n):
        if k > i: out.append(tuple(lerp(a, b, min(1, k - i)) for a, b in zip(pts[i], pts[i + 1])))
    if len(out) > 1:
        d.line([sc(*p) for p in out], col, round(w * S), 'curve')
        for p in out: dot(d, *p, w / 2, col)
def mark(d, x, y, r, good, u):
    if u <= 0: return
    r *= ease(u); dot(d, x, y, r, OK if good else NG)
    if good: path(d, [(x - .45 * r, y), (x - .1 * r, y + .35 * r), (x + .5 * r, y - .35 * r)], CARD, max(1, r * .2))
    else:
        for k in (-1, 1): path(d, [(x - .38 * r, y - .38 * r * k), (x + .38 * r, y + .38 * r * k)], CARD, max(1, r * .2))
def paste_logo(d, x, y, px, u):
    if u > 0: im, m = logo(px); d._image.paste(im, sc(x - px / 2, y - px / 2 + 30 * (1 - ease(u))), m.point(lambda v: v * ease(u)))
def card(d, x0, y0, x1, y1, u, line=LINE, fill=CARD):   # 由下滑入的卡片，回傳目前的 y 位移
    if u <= 0: return None
    o = 50 * (1 - ease(u)); box(d, x0, y0 + o, x1, y1 + o, 24, mix(BG, fill, ease(u)), mix(BG, line, ease(u)), 3); return o

def truck(d, x, y, t, s=1):   # x, y：車尾地面位置
    P = lambda *p: [(x + a * s, y - b * s) for a, b in p]
    poly = lambda pts, c: d.polygon([sc(*p) for p in P(*pts)], c)
    poly([(0, 50), (430, 50), (430, 74), (0, 74)], NAVY)
    poly([(325, 74), (325, 215), (395, 215), (440, 145), (440, 74)], ORG); poly([(345, 140), (345, 198), (386, 198), (418, 140)], (205, 228, 244))
    drum = [(18, 178), (85, 235), (200, 238), (305, 168), (305, 110), (200, 84), (60, 100), (18, 150)]; poly(drum, (226, 230, 235))
    for k in range(4):   # 旋轉中的攪拌筒條紋
        a = (t * .7 + k / 4) % 1; c = 50 + 235 * a; top = 238 - 12 * abs(a - .4) * 10; bot = 88 + 10 * abs(a - .5) * 4
        path(d, P((c - 22, bot + 12), (c, (top + bot) / 2), (c + 16, top - 12)), ORG, 11 * s)
    poly([(-22, 128), (22, 165), (30, 150), (-12, 112)], NAVY)
    for w in (70, 145, 375):
        wx, wy = P((w, 36))[0]; dot(d, wx, wy, 38 * s, INK); dot(d, wx, wy, 17 * s, LINE)
        for k in range(3): a = t * 7 + k * 2 * pi / 3; dot(d, wx + 25 * s * cos(a), wy + 25 * s * sin(a), 4 * s, LINE)

def intro(d, t):
    paste_logo(d, 960, 370, 520, t / .8); text(d, 960, 745, 'RMC 品管系統', 130, NAVY, (t - .6) / .6)
    text(d, 960, 880, '用 LINE 完成出廠檢測、現場回報與客訴處理', 60, MUTE, (t - 1.1) / .6)

def link(d, t):
    for i, (n, who, c) in enumerate([('出廠檢測', '品管人員填寫', OK), ('現場回報', '司機填寫', ORG), ('客訴處理', '業務登錄', NG)]):
        x, u = 380 + i * 580, (t - .3 - i * .35) / .5
        path(d, [(x, 540), (x, 640), (960, 640), (960, 720)] if i != 1 else [(x, 540), (x, 720)], NAVY, 6, ease((t - 2.2) / .9))
        o = card(d, x - 240, 260, x + 240, 540, u)
        if o is not None:
            box(d, x - 240, 260 + o, x + 240, 284 + o, 10, mix(BG, c, ease(u))); text(d, x, 380, n, 80, NAVY, u, CARD); text(d, x, 480, who, 50, MUTE, u, CARD)
    if (u := (t - 2.9) / .5) > 0:
        k = ease(u); box(d, 960 - 430 * k, 720, 960 + 430 * k, 850, 65, NAVY)
        text(d, 960, 785, '出貨單號 SH261220001', 64, CARD, u * 2 - 1, NAVY)

def inspect(d, t):
    o = card(d, 130, 210, 760, 890, t / .5 + 1e-6)
    box(d, 130, 210 + o, 760, 300 + o, 24, mix(BG, NAVY, ease(t / .5))); text(d, 445, 255, '出廠檢測', 54, CARD, t / .5, NAVY)
    rows = [('車號', 'KLA-1234'), ('設計坍度', '18 cm'), ('實測坍度', '17 cm'), ('溫度', '29.5 °C'), ('氯離子', '0.05')]
    for i, (k, v) in enumerate(rows):
        y = 370 + i * 112; text(d, 175, y, k, 50, MUTE, t / .5, CARD, 'lm'); text(d, 715, y, v, 54, INK, (t - .7 - i * .5) / .3, CARD, 'rm')
        if i < 4: d.line(sc(175, y + 56, 715, y + 56), LINE, 2 * S)
    for i, (n, lim, a, b, lo, hi, v) in enumerate([('坍度', '18 ± 4 cm', 8, 28, 14, 22, 17), ('溫度', '上限 32 °C', 15, 40, 15, 32, 29.5), ('氯離子', '上限 0.15 kg/m³', 0, .25, 0, .15, .05)]):
        y, u = 235 + i * 175, (t - 3.2 - i * .7) / .7; X = lambda q: 870 + 780 * (q - a) / (b - a)
        text(d, 870, y, n, 56, NAVY, (t - 2.8 - i * .2) / .4, anchor='lm'); text(d, 1650, y, lim, 48, MUTE, (t - 2.8 - i * .2) / .4, anchor='rm')
        if t > 2.8 + i * .2:
            box(d, 870, y + 55, 1650, y + 83, 14, LINE); box(d, X(lo), y + 55, X(hi), y + 83, 14, (140, 214, 170))
            if u > 0: dot(d, X(lerp(a, v, ease(u))), y + 69, 25, NAVY)
        mark(d, 1750, y + 40, 44, True, (u - 1) / .4)
    if (u := (t - 6.8) / .4) > 0:
        k = ease(u); box(d, 1260 - 390 * k, 770, 1260 + 390 * k, 890, 24, OK); text(d, 1260, 830, '合格，可以出車', 72, CARD, u * 2 - 1, OK)

def reject(d, t):
    u = t / .5 + 1e-6; o = card(d, 130, 210, 860, 890, u, NG); box(d, 130, 210 + o, 860, 320 + o, 24, mix(BG, NG, ease(u))); text(d, 495, 265, '出廠檢測不合格', 60, CARD, u, NG)
    for i, (k, v, c) in enumerate([('車號', 'KLA-5678', INK), ('坍度', '17 cm', INK), ('溫度', '33.5 °C', NG), ('溫度上限', '32 °C', INK)]):
        text(d, 185, 395 + i * 88, k, 52, MUTE, (t - .3) / .4, CARD, 'lm'); text(d, 805, 395 + i * 88, v, 56, c, (t - .3) / .4, CARD, 'rm')
    hit = ease((t - 8) / .25)
    if t > .4:
        box(d, 180, 745, 480, 850, 20, CARD, OK, 4); text(d, 330, 797, '放行', 58, OK, bg=CARD)
        box(d, 510, 745, 810, 850, 20, mix(CARD, NG, hit), NG, 4); text(d, 660, 797, '退回', 58, mix(NG, CARD, hit), bg=CARD)
    if 7 < t < 8.8:   # 手指點按
        k = ease((t - 7) / .8); r = 34 - 10 * sin(pi * max(0, min(1, (t - 7.8) / .4))); x, y = lerp(1000, 740, k), lerp(960, 822, k); dot(d, x, y, r + 7, CARD); dot(d, x, y, r, ORG)
    a = min(1, (8.3 - t) / .3)
    if t < 8.3:
        mark(d, 1380, 400, 100, False, (t - 1) / .4); text(d, 1380, 600, '品管主管決定前', 84, NAVY, min(a, (t - 2.6) / .4)); text(d, 1380, 730, '這台車不得出車', 84, NG, min(a, (t - 4) / .4))
    for i, (at, who, do) in enumerate([(8.6, '調度', '安排補車'), (10.2, '拌合人員', '登錄調整內容'), (12.6, '品管人員', '重新檢測')]):
        y, u = 225 + i * 235, (t - at) / .5
        if i: path(d, [(1380, y - 45), (1380, y - 12)], NAVY, 8, ease((u + .5) * 2))
        if (o := card(d, 980, y, 1780, y + 185, u)) is not None:
            dot(d, 1075, y + 92 + o, 48, mix(BG, NAVY, ease(u))); text(d, 1075, y + 92, str(i + 1), 56, CARD, u, NAVY)
            text(d, 1160, y + 58, who, 50, MUTE, u, CARD, 'lm'); text(d, 1160, y + 126, do, 64, NAVY, u, CARD, 'lm')

def site(d, t):
    box(d, 0, 850, W, 890, 0, (176, 184, 194))
    for i in range(14): box(d, 40 + i * 140, 867, 110 + i * 140, 873, 3, CARD)
    for x in (110, 210): box(d, x, 560, x + 85, 850, 20, (190, 200, 212)); d.polygon([sc(x, 575), sc(x + 85, 575), sc(x + 42, 515)], NAVY)
    box(d, 90, 740, 330, 850, 6, NAVY); text(d, 210, 795, '預拌廠', 48, CARD, bg=NAVY)
    for f in range(3): box(d, 1540, 610 + f * 80, 1820, 624 + f * 80, 2, MUTE)
    for x in (1550, 1670, 1790): box(d, x, 560, x + 18, 850, 2, MUTE)
    box(d, 1590, 740, 1770, 850, 6, NAVY); text(d, 1680, 795, '工地', 48, CARD, bg=NAVY)
    truck(d, lerp(360, 1040, ease((t - .3) / 3.6)), 868, t if t < 3.9 else 3.9 + (t - 3.9) * .3)
    for i, (at, h, a, b) in enumerate([(1.6, '司機回報', '選狀況、拍照', '照片加時間與 GPS'), (6.4, '要求加水？', '必須拍照', '並填寫要求人'), (10.8, '沒有網路？', '先存在手機', '恢復連線後補送')]):
        x, u = 380 + i * 580, (t - at) / .5
        if card(d, x - 260, 200, x + 260, 490, u) is not None:
            text(d, x, 268, h, 64, ORG, u, CARD); text(d, x, 358, a, 54, NAVY, u, CARD); text(d, x, 430, b, 54, NAVY, u, CARD)

def complaint(d, t):
    p = max(0, min(3, (t - 1) / .87)) + ease((t - 13.6) / .8); X = lambda i: 260 + i * 350
    path(d, [(X(0), 330), (X(4), 330)], LINE, 14); path(d, [(X(0), 330), (X(4), 330)], ORG, 14, p / 4)
    for i, n in enumerate(['登錄', '指派', '處理中', '待覆核', '結案']):
        on = ease((p - i) * 5 + 1); dot(d, X(i), 330, 58, mix(LINE, OK if i == 4 else ORG, on)); text(d, X(i), 330, str(i + 1), 60, mix(MUTE, CARD, on), bg=BG); text(d, X(i), 445, n, 60, mix(MUTE, NAVY, on))
    for i, (at, h, a) in enumerate([(6.1, '關聯出貨單號', '帶出出廠數據與照片'), (9, '逾期未更新', '系統每天提醒處理人')]):
        x, u = 530 + i * 860, (t - at) / .5
        if (o := card(d, x - 390, 560, x + 390, 860, u)) is not None:
            box(d, x - 390, 560 + o, x - 366, 860 + o, 10, mix(BG, ORG, ease(u))); text(d, x, 655, h, 60, MUTE, u, CARD); text(d, x, 765, a, 70, NAVY, u, CARD)

def report(d, t):
    card(d, 130, 210, 960, 890, t / .5); text(d, 545, 275, '每日合格率 %（示意）', 56, NAVY, t / .5, CARD)
    P = [(230 + i * 105, 800 - (v - 94) * 72) for i, v in enumerate([97.2, 98.1, 96.4, 98.6, 97.9, 99.1, 98.7])]
    for v in (94, 96, 98, 100): y = 800 - (v - 94) * 72; d.line(sc(230, y, 920, y), LINE, 2 * S); text(d, 215, y, str(v), 42, MUTE, bg=CARD, anchor='rm')
    path(d, P, ORG, 9, ease((t - .7) / 2)); k = ease((t - .7) / 2) * 6
    for i, p in enumerate(P):
        if k >= i: dot(d, *p, 15, NAVY); text(d, p[0], 848, '一二三四五六日'[i], 44, MUTE, bg=CARD)
    for i, (at, h, a, b) in enumerate([(.9, '每天 17:00', '品管彙總', '品管主管'), (4.9, '每週一', '品質週報', '高層主管'), (8.6, '當日不合格達 2 車', '立即通知', '高層主管')]):
        y, u = 210 + i * 235, (t - at) / .5
        if card(d, 1030, y, 1790, y + 210, u) is not None:
            text(d, 1080, y + 65, h, 54, ORG, u, CARD, 'lm'); text(d, 1080, y + 145, a, 66, NAVY, u, CARD, 'lm'); text(d, 1740, y + 147, '給' + b, 48, MUTE, u, CARD, 'rm')

def outro(d, t):
    paste_logo(d, 520, 500, 620, t / .7)
    for i, s in enumerate(['出廠，有把關', '現場，有紀錄', '客訴，有追蹤']):
        u = (t - .7 - i * 1.35) / .5; mark(d, 1000, 330 + i * 150, 44, True, u); text(d, 1080, 330 + i * 150, s, 100, NAVY, u, anchor='lm')
    text(d, 960, 920, '一個出貨單號，從出廠查到客訴', 72, ORG, (t - 5) / .6)

# 開始, 結束, 繪圖函式, 標題, 字幕
SHOTS = [(0, 8, intro, '', ''), (8, 17, link, '三種紀錄，一個單號', '任何一車，都查得到出廠、現場與客訴紀錄'),
         (17, 27, inspect, '出廠檢測：自動判定', '填完數字，系統立即比對標準'), (27, 43, reject, '不合格：主管決定', '品管主管直接在 LINE 上按放行或退回'),
         (43, 59.5, site, '現場回報：即時通知', '到場狀況當場回報，異常立即通知'), (59.5, 76, complaint, '客訴處理：追到結案', '須由品管主管覆核，才能結案'),
         (76, 89.5, report, '統計報表：自動整理', '不必人工彙整，定時送到主管手機'), (89.5, 100, outro, '', '')]

def frame(t):
    im = Image.new('RGB', (W * S, H * S), BG); d = ImageDraw.Draw(im)
    n, (t0, t1, fn, head, cap) = next((i, s) for i, s in enumerate(SHOTS) if t < s[1]); u = t - t0
    fn(d, u)
    if head:
        dot(d, 165, 115, 42, ORG); text(d, 165, 115, str(n), 56, CARD); text(d, 235, 115, head, 80, NAVY, u / .4, anchor='lm'); text(d, 960, 960, cap, 60, INK, (u - .4) / .5)
        if n < 4: text(d, 1790, 120, '畫面數據為示意', 42, MUTE, anchor='rm')
    im = im.reduce(S); a = min(1, u / .3, (t1 - u - t0) / .3) if t < DUR - .5 else 1
    if a < 1: im = Image.blend(Image.new('RGB', (W, H), BG), im, ease(a))
    d = ImageDraw.Draw(im)
    if head:   # 段落進度
        for i in range(1, 7):
            x = 140 + (i - 1) * 277; k = max(0, min(1, (t - SHOTS[i][0]) / (SHOTS[i][1] - SHOTS[i][0])))
            d.rounded_rectangle((x, 1032, x + 255, 1044), 6, LINE)
            if k > .05: d.rounded_rectangle((x, 1032, x + 255 * k, 1044), 6, ORG)
    return im

def raw(i): return frame(i / FPS).tobytes()

if __name__ == '__main__':
    with Pool() as p:
        for i, b in enumerate(p.imap(raw, range(N), chunksize=8), 1):
            sys.stdout.buffer.write(b)
            if i % 180 == 0: print(f'frame {i}/{N}', file=sys.stderr)
