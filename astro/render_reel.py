#!/usr/bin/env python3
"""Kannada astrology reel: voice + pictures + drawn graphics + Kannada captions + background sound -> 1080x1920 MP4.

Runs the same on Kaggle (inside kaggle/astro_reel.ipynb) and on a laptop. CPU only: the GPU work (pictures, sound)
happens before this. Needs Pillow with raqm (it joins Kannada letters correctly), numpy, ffmpeg.

    render_reel.py JOBDIR OUT.mp4 [--workers N] [--stills 0.5,3,12] [--from S --to S]

JOBDIR holds:
  reel.json      the scenes (see astro/README.md)
  voice.m4a      the voice, made on Nandan's Mac in his cloned voice
  timing.json    when every sentence and word is said (from the same Mac step)
  pictures/      NAME.png for every picture the scenes use (AI-made on Kaggle; anything else as a stand-in)
  depth/         NAME.png depth maps (optional: white = near); pictures with one move with 3D-like depth
  sound.wav      background sound (optional; without it our own tanpura-like drone is made here by code)
"""
import json, math, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

W, H, FPS = 1080, 1920, 30
POLE = (0.5, 0.40)    # where the pole star sits on screen in the turning-sky scenes
CAPTION_Y = 0.70     # Instagram covers the bottom ~20% and the right edge with its own buttons and text
GOLD, IVORY, SOFTGOLD = (236, 186, 82), (246, 238, 220), (255, 214, 140)
TOP, BOTTOM = (7, 9, 34), (30, 18, 74)          # the series look: deep indigo night
HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(HERE, "fonts", "NotoSansKannada.ttf")
FONT_EN = os.path.join(HERE, "fonts", "NotoSans.ttf")   # English reels: Noto Sans (OFL), same family, with a real bold


def is_latin(s):   # no Kannada letters in it
    return not any("\u0c80" <= c <= "\u0cff" for c in s)


def ease(x):
    x = min(1.0, max(0.0, x)); return x * x * (3 - 2 * x)


def ease_out(x):
    x = min(1.0, max(0.0, x)); return 1 - (1 - x) ** 3


# ---------------------------------------------------------------------------------------------- drawing helpers
class Art:
    def __init__(self):
        if not features.check("raqm"):
            sys.exit("Pillow has no raqm: Kannada letters would break. Install libraqm (apt install libraqm0).")
        self.fonts, self.sprites, self.texts = {}, {}, {}
        g = np.linspace(0, 1, H)[:, None, None]
        self.gradient = Image.fromarray((np.array(TOP) * (1 - g) + np.array(BOTTOM) * g).repeat(W, 1).astype(np.uint8))
        v = np.zeros((H, W, 4), np.uint8); a = np.clip((np.linspace(0, 1, H) - 0.62) / 0.38, 0, 1) ** 1.6 * 175
        yy, xx = np.mgrid[0:H, 0:W]; r = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H * 0.45) / (H * 0.62)) ** 2)
        vig = np.clip((r - 0.55) / 0.6, 0, 1) ** 1.5 * 150     # a soft dark frame round the edges
        v[..., 3] = np.maximum(a[:, None], vig).astype(np.uint8)
        self.shade = Image.fromarray(v, "RGBA")          # darker bottom so captions read well, and the edge frame

    def font(self, size, weight="Bold", latin=False):
        k = (size, weight, latin)
        if k not in self.fonts:
            f = ImageFont.truetype(FONT_EN if latin and os.path.exists(FONT_EN) else FONT, size, layout_engine=ImageFont.Layout.RAQM)
            try: f.set_variation_by_name(weight)
            except Exception: pass
            self.fonts[k] = f
        return self.fonts[k]

    def glow(self, r, color=SOFTGOLD, core=1.0):
        """A soft round light, radius r px, as an RGBA sprite (cached)."""
        k = (round(r, 1), color, core)
        if k not in self.sprites:
            n = max(3, int(r * 6)); y, x = np.mgrid[:n, :n] - (n - 1) / 2; d = np.sqrt(x * x + y * y)
            a = np.exp(-(d / (r * 1.1)) ** 2) * 0.55 + np.exp(-(d / max(0.8, r * 0.35)) ** 2) * core
            img = np.zeros((n, n, 4), np.uint8); img[..., :3] = color; img[..., 3] = np.clip(a * 255, 0, 255)
            self.sprites[k] = Image.fromarray(img, "RGBA")
        return self.sprites[k]

    def text(self, s, size, color=IVORY, gold=(), weight="Bold", max_w=960, shadow=True):
        """Kannada text as an RGBA sprite, centred lines; words in `gold` are drawn gold. Wraps at max_w."""
        k = (s, size, color, tuple(gold), weight, max_w, shadow)
        if k in self.texts: return self.texts[k]
        f = self.font(size, weight, latin=is_latin(s)); sp = f.getlength(" ")
        lines, cur = [], []
        for part in s.split("\n"):
            for w in part.split(" "):
                if cur and f.getlength(" ".join(cur + [w])) > max_w: lines.append(cur); cur = []
                cur.append(w)
            lines.append(cur); cur = []
        asc, desc = f.getmetrics(); lh = int((asc + desc) * 1.18); pad = size
        width = int(max(f.getlength(" ".join(l)) for l in lines)) + 2 * pad; height = lh * len(lines) + 2 * pad
        img = Image.new("RGBA", (width, height)); d = ImageDraw.Draw(img)
        for i, l in enumerate(lines):
            x = (width - f.getlength(" ".join(l))) / 2; y = pad + i * lh
            for w in l:
                d.text((x, y), w, font=f, fill=(GOLD if w.strip(".,:?·") in gold or w in gold else color) + (255,))
                x += f.getlength(w) + sp
        if shadow:
            a = img.split()[3].filter(ImageFilter.GaussianBlur(size / 9))
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0)); sh.putalpha(a.point(lambda v: int(v * 0.85)))
            img = Image.alpha_composite(sh, img)
        self.texts[k] = img
        return img


def put(canvas, sprite, x, y, alpha=1.0):
    """Paste an RGBA sprite centred at (x, y), faded by alpha."""
    if alpha <= 0.01: return
    if alpha < 0.99:
        sprite = sprite.copy(); a = sprite.split()[3].point(lambda v: int(v * alpha)); sprite.putalpha(a)
    canvas.alpha_composite(sprite, (int(x - sprite.width / 2), int(y - sprite.height / 2)))


# ---------------------------------------------------------------------------------------------- pictures that move
class Pictures:
    def __init__(self, job, names):
        self.pic, self.depth = {}, {}
        for n in names:
            p = os.path.join(job, "pictures", n + ".png")
            img = Image.open(p).convert("RGB") if os.path.exists(p) else None
            if img is None:   # no painted picture: one drawn by code in the same look (astro/draw_backgrounds.py)
                try:
                    import draw_backgrounds as dbg
                    img = dbg.MAKERS[n](np.random.default_rng(100 + sum(map(ord, n)))) if n in dbg.MAKERS else None
                except Exception as e:
                    print("no background for", n, e)
            if img is None: continue
            if img.width == img.height and img.width >= 2400:   # a turning sky: kept whole, turned round its middle
                self.pic[n] = img; continue
            s = max(W * 1.25 / img.width, H * 1.25 / img.height)   # room to move
            self.pic[n] = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
            dp = os.path.join(job, "depth", n + ".png")
            if os.path.exists(dp):
                self.depth[n] = np.asarray(Image.open(dp).convert("L").resize(self.pic[n].size, Image.BILINEAR), np.float32) / 255

    def frame(self, name, move, p, art, tint=0.3, angle=0.0):
        """The picture at progress p (0..1) of its scene, with a slow camera move, tinted toward the series look."""
        if name not in self.pic: return art.gradient.copy()
        img = self.pic[name]; iw, ih = img.size
        if iw == ih and iw >= 2400:   # turn the sky round the pole star, which sits at POLE on screen
            c, s_ = math.cos(math.radians(angle)), math.sin(math.radians(angle)); px, py = POLE[0] * W, POLE[1] * H
            out = img.transform((W, H), Image.AFFINE, (c, -s_, iw / 2 - c * px + s_ * py, s_, c, ih / 2 - s_ * px - c * py), Image.BILINEAR)
            return Image.blend(out, art.gradient, tint) if tint else out
        z0, z1, x0, x1, y0, y1 = {"in": (1.0, 1.12, .5, .5, .5, .5), "out": (1.12, 1.0, .5, .5, .5, .5),
                                   "left": (1.1, 1.1, .62, .38, .5, .5), "right": (1.1, 1.1, .38, .62, .5, .5),
                                   "up": (1.1, 1.1, .5, .5, .62, .38), "glide-stop": (1.0, 1.22, .3, .62, .55, .52),
                                   "still": (1.04, 1.04, .5, .5, .5, .5)}.get(move, (1.0, 1.08, .5, .5, .5, .5))
        e = ease_out(p) if move == "glide-stop" else ease(p) * 0.85 + p * 0.15
        z = z0 + (z1 - z0) * e; cx = (x0 + (x1 - x0) * e) * iw; cy = (y0 + (y1 - y0) * e) * ih
        cw, ch = iw / 1.25 / z, ih / 1.25 / z
        box = (int(max(0, min(iw - cw, cx - cw / 2))), int(max(0, min(ih - ch, cy - ch / 2))))
        box = box + (int(box[0] + cw), int(box[1] + ch))
        out = img.crop(box).resize((W, H), Image.BILINEAR)
        if name in self.depth:   # 3D-like move: near things (white in the depth map) slide more than far ones
            d = np.asarray(Image.fromarray((self.depth[name][box[1]:box[3], box[0]:box[2]] * 255).astype(np.uint8)).resize((W, H)), np.float32) / 255
            shift = (d * 26 * (p - 0.5)).astype(np.int32)
            xs = np.clip(np.arange(W)[None, :] - shift, 0, W - 1)
            out = Image.fromarray(np.take_along_axis(np.asarray(out), xs[..., None].repeat(3, 2), axis=1))
        return Image.blend(out, art.gradient, tint) if tint else out


# ---------------------------------------------------------------------------------------------- drawn graphics
class Stars:
    def __init__(self, n=320, seed=3):
        r = np.random.default_rng(seed)
        self.xy = r.uniform(-1, 1, (n, 2)) * [W * 0.75, H * 0.75]; self.size = r.uniform(0.6, 2.4, n)
        self.phase = r.uniform(0, 6.28, n); self.depth = r.uniform(0.3, 1.0, n)

    def draw(self, cv, art, t, rush=0.0, alpha=1.0, center=(W / 2, H * 0.45)):
        """Twinkling stars; rush (0..1) pushes them out from the centre as if we fly towards them."""
        s = 1 + rush * 2.2 * self.depth
        if rush > 0.05:   # streaks: each star drawn as a short line pointing out from the centre
            ov = Image.new("RGBA", cv.size); d = ImageDraw.Draw(ov)
            for (x, y), dp, k in zip(self.xy, self.depth, s):
                k0 = 1 + (rush * 0.55) * 2.2 * dp
                d.line([(center[0] + x * k0, center[1] + y * k0), (center[0] + x * k, center[1] + y * k)],
                       fill=IVORY + (int(200 * rush * dp),), width=2)
            cv.alpha_composite(ov)
        for (x, y), sz, ph, dp, k in zip(self.xy, self.size, self.phase, self.depth, s):
            X, Y = center[0] + x * k, center[1] + y * k
            if -20 < X < W + 20 and -20 < Y < H + 20:
                tw = 0.55 + 0.45 * math.sin(t * (1.3 + dp) + ph)
                put(cv, art.glow(round(sz * (1.3 + rush * 3.0), 1), IVORY if sz < 1.8 else SOFTGOLD), X, Y, min(1, alpha * tw * (0.5 + 0.5 * dp) * (1 + rush)))


def eye_points(cx, cy, R, open_, n=46):
    """Points on the upper and lower lids of an almond-shaped eye; open_ 0 = a closed line, 1 = wide open."""
    u = np.linspace(-1, 1, n); hgt = R * 0.46 * open_ * (1 - u * u) ** 0.85
    return np.stack([cx + u * R, cy - hgt], 1), np.stack([cx + u * R, cy + hgt * 0.85], 1)


def draw_eye(cv, art, t, cx, cy, R, form=1.0, open_=1.0, alpha=1.0, spin=0.0, pupil=0.0, chart=None):
    """The eye of the series: drawn by gold stars; its iris is a turning ring of nine small lights (the nine
    grahas). form 0..1 = stars flying in to their places; chart = draw a small birth chart in the pupil."""
    up, lo = eye_points(cx, cy, R, max(0.06, open_))
    rng = np.random.default_rng(7); start = rng.uniform(-1, 1, (len(up) * 2, 2)) * [W * 0.6, H * 0.5] + [W / 2, H / 2]
    sc = R / 330
    if form > 0.9:   # the outline as a gold line once the stars are in place
        ov = Image.new("RGBA", cv.size); d = ImageDraw.Draw(ov); la = int(210 * alpha * ease((form - 0.9) / 0.4))
        for pts in (up, lo):
            d.line([tuple(p) for p in pts], fill=GOLD + (la,), width=max(2, int(5 * sc)), joint="curve")
        halo = Image.new("RGBA", cv.size); dh = ImageDraw.Draw(halo)
        for pts in (up, lo):
            dh.line([tuple(p) for p in pts], fill=SOFTGOLD + (int(min(255, la * 1.1)),), width=max(8, int(34 * sc)), joint="curve")
        cv.alpha_composite(halo.filter(ImageFilter.GaussianBlur(max(4, 14 * sc))))   # a soft glow round the outline
        cv.alpha_composite(ov.filter(ImageFilter.GaussianBlur(1.2)) if sc > 0.6 else ov)
    for i, (x, y) in enumerate(np.concatenate([up, lo])):
        f = ease_out(form * 1.25 - (i % 23) / 23 * 0.25)
        X, Y = start[i][0] + (x - start[i][0]) * f, start[i][1] + (y - start[i][1]) * f
        put(cv, art.glow(max(2.5, 5 * sc), SOFTGOLD), X, Y, alpha * (0.5 + 0.5 * f))
    if open_ > 0.3 and form > 0.95:
        a = alpha * ease((open_ - 0.3) / 0.5); ri = R * 0.3
        ov = Image.new("RGBA", cv.size); ImageDraw.Draw(ov).ellipse([cx - ri * 1.25, cy - ri * 1.18, cx + ri * 1.25, cy + ri * 1.18],
                                                                     outline=GOLD + (int(120 * a),), width=max(2, int(3 * sc)))
        cv.alpha_composite(ov)
        for k in range(9):
            ang = spin + k * 2 * math.pi / 9
            put(cv, art.glow(round(max(5, 17 * sc), 1), GOLD), cx + ri * math.cos(ang), cy + ri * math.sin(ang) * 0.92, a)
        if pupil > 0: put(cv, art.glow((14 + 16 * pupil) * sc, IVORY), cx, cy, a * pupil)
        if chart is not None: draw_chart(cv, art, cx, cy, ri * 1.15, 1.0, alpha=a * chart, dots=1.0, light=False)


CHART_CELLS = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 1), (3, 2), (3, 3), (2, 3), (1, 3), (0, 3), (0, 2), (0, 1)]
DOT_CELLS = [0, 2, 3, 5, 5, 7, 8, 10, 11]   # where the nine dots land: no letters, so no real person's chart


def draw_chart(cv, art, cx, cy, size, drawn, alpha=1.0, dots=0.0, sweep=None, light=True):
    """South Indian chart as printed in the course notes: a square of 4x4 boxes; the 12 outer boxes are the signs,
    the middle is empty. drawn 0..1 = the lines draw themselves; dots 0..1 = nine lights fall into boxes."""
    if alpha <= 0.01: return
    d = ImageDraw.Draw(cv); c = size / 4; x0, y0 = cx - size / 2, cy - size / 2
    col = GOLD + (int(255 * alpha),); w = max(2, int(size / 180))
    segs = [((0, 0), (4, 0)), ((4, 0), (4, 4)), ((4, 4), (0, 4)), ((0, 4), (0, 0)),
            ((0, 1), (4, 1)), ((0, 3), (4, 3)), ((1, 0), (1, 4)), ((3, 0), (3, 4)),
            ((0, 2), (1, 2)), ((3, 2), (4, 2)), ((2, 0), (2, 1)), ((2, 3), (2, 4))]
    per = 1 / len(segs)
    for i, ((a, b), (e, f)) in enumerate(segs):
        k = ease((drawn - i * per * 0.55) / (per * 3))
        if k <= 0: continue
        if 1 <= a <= 3 and 1 <= b <= 3 and 1 <= e <= 3 and 1 <= f <= 3: continue
        X0, Y0 = x0 + a * c, y0 + b * c; X1, Y1 = X0 + (x0 + e * c - X0) * k, Y0 + (y0 + f * c - Y0) * k
        d.line([(X0, Y0), (X1, Y1)], fill=col, width=w)
    if sweep is not None:   # a soft light moving over the 12 boxes in turn
        i = int(sweep) % 12; gx, gy = CHART_CELLS[i]
        ov = Image.new("RGBA", cv.size); ImageDraw.Draw(ov).rectangle(
            [x0 + gx * c + w, y0 + gy * c + w, x0 + (gx + 1) * c - w, y0 + (gy + 1) * c - w], fill=SOFTGOLD + (int(70 * alpha),))
        cv.alpha_composite(ov)
    if dots > 0:
        seen = {}
        for k, cell in enumerate(DOT_CELLS):
            gx, gy = CHART_CELLS[cell]; n = seen.get(cell, 0); seen[cell] = n + 1
            tx, ty = x0 + (gx + 0.5) * c + (n * c * 0.28 - c * 0.14 * (DOT_CELLS.count(cell) - 1)), y0 + (gy + 0.5) * c
            f = ease_out(dots * 1.4 - k * 0.045)
            put(cv, art.glow(max(4, size / 60), GOLD if light else SOFTGOLD), tx, ty - (1 - f) * size * 0.9, alpha * f)


def draw_rings(cv, art, t, cx, cy, frozen=None, alpha=1.0):
    """The sky as a slow clock: rings of stars turning at different speeds round a still centre."""
    tt = t if frozen is None else frozen
    ov = Image.new("RGBA", cv.size); d = ImageDraw.Draw(ov)
    for r in [130, 220, 310, 400, 490]:
        d.ellipse([cx - r, cy - r * 0.95, cx + r, cy + r * 0.95], outline=GOLD + (int(55 * alpha),), width=2)
    cv.alpha_composite(ov)
    for k, r in enumerate([130, 220, 310, 400, 490]):
        n = 14 + k * 6; sp = 0.22 / (k + 1) * (1 if k % 2 == 0 else -1)
        for j in range(n):
            a = tt * sp + j * 2 * math.pi / n
            put(cv, art.glow(3.2 + (j % 3) * 1.0, IVORY if j % 4 else SOFTGOLD), cx + r * math.cos(a), cy + r * math.sin(a) * 0.95, alpha)
    put(cv, art.glow(10, IVORY), cx, cy, alpha)


NINE = [(0, 3.9), (1, 4.3), (1, 5.4), (2, 3.6), (2, 4.9), (3, 4.1), (3, 5.7), (4, 3.45), (4, 5.0)]   # ring, angle: all above the centre


def draw_birth(cv, art, t, cx, cy, alpha=1.0, frozen_at=0.0, lights_only=False):
    if not lights_only:
        draw_rings(cv, art, t, cx, cy, frozen=frozen_at, alpha=alpha * 0.7)
        fl = math.exp(-((t - 0.35) / 0.25) ** 2)
        put(cv, art.glow(round(40 + 120 * fl), IVORY), cx, cy, alpha * fl)
    rs = [130, 220, 310, 400, 490]; d = ImageDraw.Draw(cv)
    for k, (ring, ang) in enumerate(NINE):
        x, y = cx + rs[ring] * math.cos(ang), cy + rs[ring] * math.sin(ang) * 0.95
        a = ease((t - 0.6 - k * 0.08) / 0.4)
        put(cv, art.glow(12, GOLD), x, y, alpha * a)
        ln = ease((t - 1.3 - k * 0.1) / 1.6) * 230
        if ln > 2: d.line([(x, y + 12), (x, y + ln)], fill=GOLD + (int(200 * alpha * a),), width=3)


def draw_lamps(cv, art, t, p, n=6):
    """n small oil lamps in a row on a stone ledge; the camera glides along them and stops close on one.
    Drawn here, not by the picture model, so there are always exactly n (six Vedangas: a fact from the book)."""
    e = ease_out(p); zoom = 1 + 1.6 * e; focus = 3; gap = 150
    top = H * 0.55 + (zoom - 1) * 25     # stays above the captions
    ov = Image.new("RGBA", cv.size); d = ImageDraw.Draw(ov)
    d.rectangle([0, top, W, H], fill=(38, 30, 36, 255)); d.rectangle([0, top, W, top + 6 * zoom], fill=(92, 70, 58, 255))
    cv.alpha_composite(ov)
    for k in range(n):
        u = (k - focus) * gap - (1 - e) * gap * 1.6
        x, y = W / 2 + u * zoom, top - 8 * zoom
        sz = 24 * zoom
        if not -120 < x < W + 120: continue
        d = ImageDraw.Draw(cv)
        d.ellipse([x - sz * 1.4, y - sz * 0.35, x + sz * 1.4, y + sz * 0.45], fill=(122, 82, 34, 255))     # the lamp's bowl
        d.ellipse([x - sz * 1.4, y - sz * 0.5, x + sz * 1.4, y - sz * 0.05], fill=(168, 118, 52, 255))
        fl = 1 + 0.08 * math.sin(t * 11 + k * 1.7) + 0.05 * math.sin(t * 23 + k)
        put(cv, art.glow(round(sz * 2.6, 1), (255, 150, 60), 0.0), x, top + 4 * zoom, 0.55 * fl)   # light on the ledge
        put(cv, art.glow(round(sz * 1.3 * fl, 1), (255, 170, 70), 0.6), x, y - sz * 0.9, 0.9)
        put(cv, art.glow(round(sz * 0.38 * fl, 1), (255, 236, 190)), x, y - sz * 0.75, 1.0)


# ---------------------------------------------------------------------------------------------- the reel
def scene_times(reel, timing):
    sent = timing["sentences"]; start = {}
    for s in sent: start.setdefault(s["line"], s["start"])
    total = sent[-1]["end"] + reel.get("tail", 1.4); out = []
    for i, sc in enumerate(reel["scenes"]):
        a = 0.0 if i == 0 else start[sc["lines"][0]] - 0.15
        b = total if i == len(reel["scenes"]) - 1 else start[reel["scenes"][i + 1]["lines"][0]] - 0.15
        out.append((a, b))
    return out, total


def word_time(timing, line, word):
    for s in timing["sentences"]:
        if s["line"] == line:
            for w in s["words"]:
                if w["w"].strip(".,:?") == word.strip(".,:?"): return w["start"]
    return None


def caption_chunks(timing, art, max_words=4, max_w=900):
    """2 to 4 spoken words at a time; each chunk knows when each of its words is said."""
    out, f = [], art.font(64, latin=is_latin(" ".join(s["text"] for s in timing["sentences"])))
    for s in timing["sentences"]:
        ws = s["words"]; n = math.ceil(len(ws) / max_words)
        while True:   # the fewest even chunks that each fit on one line
            cuts = np.linspace(0, len(ws), n + 1).round().astype(int)
            parts = [ws[a:b] for a, b in zip(cuts[:-1], cuts[1:]) if b > a]
            if all(f.getlength(" ".join(x["w"] for x in p)) <= max_w for p in parts) or n >= len(ws): break
            n += 1
        out += parts
    return out


def draw_caption(cv, art, chunks, t):
    for i, ch in enumerate(chunks):
        a, b = ch[0]["start"] - 0.08, ch[-1]["end"] + 0.25
        if i + 1 < len(chunks): b = min(b + 0.35, chunks[i + 1][0]["start"] - 0.08)
        if a <= t < b:
            now = [w["w"] for w in ch if w["start"] - 0.05 <= t]
            spr = art.text(" ".join(w["w"] for w in ch), 64, IVORY, gold=(now[-1],) if now else ())
            put(cv, spr, W / 2, H * CAPTION_Y, min(1, (t - a) / 0.12, (b - t) / 0.12)); return


def render_scene(sc, t, a, b, ctx):
    """One frame of one scene at reel time t (scene runs a..b)."""
    art, pics, stars, timing = ctx["art"], ctx["pics"], ctx["stars"], ctx["timing"]
    p, lt = (t - a) / max(0.01, b - a), t - a
    fx = sc.get("fx", "sky")
    move = sc.get("move", "in")
    angle = 2.2 * (a if move == "spin-stop" else t)        # degrees: the sky turns slowly, and stops at the birth
    cv = pics.frame(sc.get("picture", "sky"), move, p, art, tint=sc.get("tint", 0.35), angle=angle).convert("RGBA")
    if fx not in ("lamps",): stars.draw(cv, art, t, rush=(1 - ease_out(lt / 1.1)) if fx == "rush" else 0.0, alpha=0.8 if fx == "rush" else 0.45)
    cx, cy = W / 2, H * 0.43
    if fx == "eye":
        draw_eye(cv, art, t, cx, cy, 330, form=lt / 1.3, open_=ease((lt - 1.2) / 0.8) * 0.94 + 0.06, spin=t * 0.35, pupil=0.0)
    elif fx == "two-lights":
        draw_eye(cv, art, t, cx, H * 0.24, 190, spin=t * 0.35)
        for side, line_word in ((-1, sc["light_words"][0]), (1, sc["light_words"][1])):
            wt = word_time(timing, sc["lines"][0], line_word) or a
            k = ease_out((t - wt + 0.4) / 0.9)
            put(cv, art.glow(20, GOLD), cx + side * 230, H * 1.02 - (H * 1.02 - H * 0.47) * k, min(1, k * 2))
    elif fx == "merge":
        draw_eye(cv, art, t, cx, H * 0.24, 190, spin=t * 0.35, pupil=ease((lt - 2.2) / 0.6))
        k = ease(lt / 1.3); up = ease((lt - 1.3) / 1.0)
        for side in (-1, 1):
            put(cv, art.glow(20 + 14 * k, GOLD), cx + side * 230 * (1 - k), H * 0.47 - (H * 0.47 - H * 0.24) * up, 1 - 0.8 * ease((lt - 2.1) / 0.4))
    elif fx == "rings":
        draw_rings(cv, art, t, POLE[0] * W, POLE[1] * H, alpha=0.75)
    elif fx == "birth":
        draw_birth(cv, art, lt, POLE[0] * W, POLE[1] * H, frozen_at=a)
    if sc.get("tower"):   # the temple tower in front of the turning sky, still
        if "tower" not in art.sprites:
            import draw_backgrounds as dbg
            art.sprites["tower"] = dbg.tower_layer()
        cv.alpha_composite(art.sprites["tower"])
        if fx == "birth":   # the nine lights and their lines stay in front of the tower
            draw_birth(cv, art, lt, POLE[0] * W, POLE[1] * H, frozen_at=a, lights_only=True)
    elif fx == "chart":
        draw_chart(cv, art, cx, cy, 760, drawn=lt / 2.6, dots=(lt - 2.6) / 1.6)
    elif fx == "chart-sweep":
        draw_chart(cv, art, cx, cy, 760, drawn=1.0, dots=1.0, sweep=lt / 0.55)
    elif fx == "eye-chart":
        draw_eye(cv, art, t, cx, cy, 360, spin=t * 0.35, chart=ease(lt / 0.8))
    elif fx == "lamps":
        draw_lamps(cv, art, t, p)
    elif fx == "end":
        draw_eye(cv, art, t, cx, H * 0.26, 170, spin=t * 0.35, alpha=0.8)
    for w in sc.get("words", []):    # the scene's words on screen, each appearing when the voice gets to it
        wt = a + w.get("after", 0.0)
        if "at_word" in w: wt = word_time(timing, w.get("line", sc["lines"][0]), w["at_word"]) or wt
        if t < wt: continue
        k = ease((t - wt) / 0.35)
        gold = tuple(w.get("gold", ())) if t >= wt + w.get("gold_after", 0) else ()
        spr = art.text(w["text"], w.get("size", 76), IVORY, gold=gold, max_w=w.get("max_w", 940))
        if w.get("pop"):   # lands with a small zoom: big at once, settling in half a second
            z = 1 + 0.14 * (1 - ease_out((t - wt) / 0.5))
            if z > 1.001: spr = spr.resize((int(spr.width * z), int(spr.height * z)), Image.BILINEAR)
            k = min(1, (t - wt) / 0.12)
        put(cv, spr, w.get("x", 0.5) * W, w.get("y", 0.14) * H + (0 if w.get("pop") else 24 * (1 - k)), k)
    return cv


def _wav(path, x, sr):
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


def _add(out, x, at, sr, gain=1.0):
    i = int(at * sr)
    if i >= len(out): return
    n = min(len(x), len(out) - max(0, i)); out[max(0, i):max(0, i) + n] += gain * x[:n]


def _pluck(f, sr, secs=5.0, seed=0):
    """One tanpura-like pluck: many harmonics, the upper ones swelling a moment after the attack (the buzz of the
    bridge), a long fade."""
    r = np.random.default_rng(seed); t = np.arange(int(secs * sr)) / sr; x = np.zeros_like(t)
    f = f * (1 + r.normal(0, 0.0007)); bump = (t / 0.35) * np.exp(1 - t / 0.35)
    for h in range(1, 26):
        if f * h > sr / 2.3: break
        env = np.exp(-t / (4.0 / (1 + 0.07 * h))) * (1 + (1.4 if h > 3 else 0) * bump)
        x += env / h ** 1.15 * np.sin(2 * math.pi * f * h * t + r.uniform(0, 6.28))
    return x * np.minimum(1, t / 0.006)


def _bell(f, sr, secs=4.0):
    t = np.arange(int(secs * sr)) / sr; x = np.zeros_like(t)
    for ratio, g, tau in ((1, 1, 1.6), (2.0, 0.5, 1.1), (2.76, 0.45, 0.8), (4.07, 0.25, 0.5), (5.4, 0.18, 0.35)):
        x += g * np.sin(2 * math.pi * f * ratio * t) * np.exp(-t / tau)
    return x * np.minimum(1, t / 0.004)


def _noise_sweep(sr, secs, f0, f1, seed=1):
    """A rush of air: noise through a band that slides from f0 to f1 Hz."""
    from scipy.signal import butter, sosfilt
    r = np.random.default_rng(seed); n = int(secs * sr); x = r.normal(0, 1, n); out = np.zeros(n); hop = int(0.02 * sr)
    for k, i in enumerate(range(0, n, hop)):
        fc = f0 * (f1 / f0) ** (i / n)
        sos = butter(2, [fc / 1.6, min(sr / 2.2, fc * 1.6)], btype="band", fs=sr, output="sos")
        seg = sosfilt(sos, x[max(0, i - hop * 4):i + hop])[-min(hop, n - i):]
        out[i:i + len(seg)] = seg
    return out / (np.abs(out).max() + 1e-9)


def make_bed(path, total, sr=48000, sa=130.81):
    """Our own drone under the whole reel: a slow tanpura-like cycle (Pa, Sa, Sa, low Sa) and a soft low pad."""
    t = np.arange(int(total * sr)) / sr; out = np.zeros_like(t)
    strings = [sa * 0.75, sa, sa, sa / 2]; k = 0; at = 0.05
    while at < total:
        for j, f in enumerate(strings):
            _add(out, _pluck(f, sr, seed=k), at, sr, 0.22 if j < 3 else 0.3); at += 0.95; k += 1
        at += 0.9
    for f, g in ((sa / 2, 0.06), (sa, 0.035), (sa * 1.5, 0.02)):
        out += g * np.sin(2 * math.pi * f * t) * (0.7 + 0.3 * np.sin(2 * math.pi * 0.05 * t + f))
    out *= np.minimum(1, np.minimum(t / 0.3, (total - t) / 1.5))
    _wav(path, out / (np.abs(out).max() + 1e-9) * 0.7, sr)


def make_accents(path, total, reel, times, sr=48000, sa=130.81):
    """Sounds that mark what happens on screen, always our own: the stars rushing in, a low hit and a shimmer when
    the eye opens, a bell at each scene change, a flash at the moment of birth, a last bell at the end."""
    t = np.arange(int(total * sr)) / sr; out = np.zeros_like(t)
    tt = np.arange(int(1.3 * sr)) / sr
    rush = _noise_sweep(sr, 1.3, 4000, 300) * np.minimum(1, tt / 0.08) * np.exp(-tt / 0.55)
    _add(out, rush, 0.0, sr, 0.5)
    for (a, b), sc in zip(times, reel["scenes"]):
        fx = sc.get("fx")
        if a > 0.5 and fx not in ("lamps",): _add(out, _bell(sa * 4, sr), a + 0.05, sr, 0.10)
        if fx in ("eye", "eye-chart", "end"):
            ot = a + (1.25 if fx == "eye" else 0.1); tb = np.arange(int(2.2 * sr)) / sr
            boom = np.sin(2 * math.pi * (46 * tb + 30 * 0.25 * (1 - np.exp(-tb / 0.25)))) * np.exp(-tb / 0.6) * np.minimum(1, tb / 0.01)
            _add(out, boom, ot, sr, 0.55 if fx == "eye" else 0.3)
            sh = sum(np.sin(2 * math.pi * f * tb + i) for i, f in enumerate((sa * 8, sa * 12, sa * 16, sa * 24))) / 4
            _add(out, sh * np.minimum(1, tb / 0.3) * np.exp(-tb / 0.9), ot, sr, 0.10)
        if fx == "birth":
            _add(out, _bell(sa * 2, sr, 5.0), a + 0.3, sr, 0.25)
        if fx == "lamps":
            _add(out, _noise_sweep(sr, 1.0, 600, 2500, seed=4) * np.exp(-np.arange(sr) / sr / 0.4), a + 0.1, sr, 0.12)
    _add(out, _bell(sa * 2, sr, 5.0), times[-1][0] + 0.3, sr, 0.3)
    _wav(path, out / (np.abs(out).max() + 1e-9) * 0.8, sr)


def setup(job):
    reel = json.load(open(os.path.join(job, "reel.json"))); timing = json.load(open(os.path.join(job, "timing.json")))
    art = Art(); names = {sc.get("picture", "sky") for sc in reel["scenes"]}
    ctx = {"art": art, "pics": Pictures(job, names), "stars": Stars(), "timing": timing}
    times, total = scene_times(reel, timing)
    return reel, ctx, times, total, caption_chunks(timing, art)


def make_frame(t, reel, ctx, times, chunks, XF=0.35):
    art = ctx["art"]
    i = max(k for k, (a, b) in enumerate(times) if a <= t or k == 0)
    a, b = times[i]; cv = render_scene(reel["scenes"][i], t, a, b, ctx)
    if i > 0 and t < a + XF:   # cross-fade from the scene before
        pa, pb = times[i - 1]; prev = render_scene(reel["scenes"][i - 1], t, pa, pb, ctx)
        cv = Image.blend(prev, cv, ease((t - a) / XF))
    cv.alpha_composite(art.shade)
    if reel["scenes"][i].get("captions", True): draw_caption(cv, art, chunks, t)
    return cv.convert("RGB")


def encode(job, f0, f1, path, show=False):
    """Frames f0..f1-1 (frame k is at k / FPS seconds) into a silent H.264 file."""
    reel, ctx, times, total, chunks = setup(job)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
    for k in range(f0, f1):
        ff.stdin.write(make_frame(k / FPS, reel, ctx, times, chunks).tobytes())
        if show and (k - f0) % (FPS * 5) == 0: print(f"frame {k - f0}/{f1 - f0}", flush=True)
    ff.stdin.close(); ff.wait()
    return path


def _encode(a):
    return encode(*a)


def main():
    job, out = sys.argv[1], sys.argv[2]; args = sys.argv[3:]
    opt = lambda k, d: type(d)(args[args.index(k) + 1]) if k in args else d
    reel, ctx, times, total, chunks = setup(job)
    if "--stills" in args:
        for s in args[args.index("--stills") + 1].split(","):
            make_frame(float(s), reel, ctx, times, chunks).save(f"{out}-{float(s):05.1f}s.png")
        return
    t0, t1, workers = opt("--from", 0.0), opt("--to", total), opt("--workers", 1)
    f0, f1 = int(round(t0 * FPS)), int(round(t1 * FPS))
    tmp = tempfile.mkdtemp(); vid = os.path.join(tmp, "video.mp4")
    if workers <= 1:
        encode(job, f0, f1, vid, show=True)
    else:   # the frames in parts, one process each, then joined without re-encoding
        import multiprocessing
        cuts = np.linspace(f0, f1, workers + 1).astype(int)
        parts = [(job, int(a), int(b), os.path.join(tmp, f"part{k:02d}.mp4")) for k, (a, b) in enumerate(zip(cuts[:-1], cuts[1:])) if b > a]
        with multiprocessing.get_context("spawn").Pool(len(parts)) as pool:
            done = pool.map(_encode, parts)
        with open(os.path.join(tmp, "parts.txt"), "w") as f:
            f.writelines(f"file '{x}'\n" for x in done)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", os.path.join(tmp, "parts.txt"),
                        "-c", "copy", vid], check=True)
    snd = os.path.join(job, "sound.wav")          # a made background (Stable Audio on Kaggle), else our own drone
    if not os.path.exists(snd):
        snd = os.path.join(tmp, "bed.wav"); make_bed(snd, total)
    acc = os.path.join(tmp, "accents.wav"); make_accents(acc, total, reel, times)
    voice = os.path.join(job, "voice.m4a")
    # all in stereo (the voice may carry a soft hall around it). the voice on top (-14 LUFS in the end); the drone about 16 dB under it and pushed down further while he speaks;
    # the accents a little louder than the drone, also pushed down under the voice
    fc = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim={t0}:{t1},asetpts=PTS-STARTPTS,asplit=3[v][k1][k2];"
          f"[2:a]aresample=48000,aformat=channel_layouts=stereo,aloop=loop=-1:size=2e9,atrim={t0}:{t1},asetpts=PTS-STARTPTS,loudnorm=I=-32:TP=-9,"
          f"afade=t=in:d=0.3,afade=t=out:st={max(0, t1 - t0 - 1.2):.2f}:d=1.2[bg];"
          f"[3:a]aresample=48000,aformat=channel_layouts=stereo,atrim={t0}:{t1},asetpts=PTS-STARTPTS,volume=0.5[fx];"
          f"[bg][k1]sidechaincompress=threshold=0.03:ratio=3:attack=20:release=400[duck];"
          f"[fx][k2]sidechaincompress=threshold=0.05:ratio=2:attack=10:release=300[fxd];"
          f"[v][duck][fxd]amix=inputs=3:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", vid, "-i", voice, "-i", snd, "-i", acc, "-filter_complex", fc,
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                    "-t", f"{t1 - t0:.3f}", "-movflags", "+faststart", out], check=True)
    print("reel:", out, f"{t1 - t0:.1f} s")


if __name__ == "__main__":
    main()
