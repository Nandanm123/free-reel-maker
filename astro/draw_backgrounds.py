#!/usr/bin/env python3
"""Backgrounds drawn by code in the series look (deep indigo, violet, faint gold), for when no picture model is
available or one fails. All our own; no picture model, no copied image.

    draw_backgrounds.py OUTDIR [name ...]     names: space nebula sky trails trails-sky temple (default: all)
Writes OUTDIR/<name>.png at 1080x1920.
"""
import math, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920


def noise(rng, octaves=6, base=3, persistence=0.55):
    """Smooth cloudy noise 0..1 (several scales of random grids, blurred up and summed)."""
    out = np.zeros((H, W)); amp = 1.0; tot = 0
    for o in range(octaves):
        n = base * 2 ** o; g = rng.random((max(2, int(n * H / W)), n))
        im = Image.fromarray((g * 255).astype(np.uint8)).resize((W, H), Image.BICUBIC)
        out += amp * np.asarray(im, float) / 255; tot += amp; amp *= persistence
    out /= tot
    return (out - out.min()) / (out.max() - out.min() + 1e-9)


def stars(img, rng, n, big=0.02, region=None):
    d = ImageDraw.Draw(img)
    for _ in range(n):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        if region is not None and not region(x, y): continue
        b = rng.uniform(90, 255) * (0.6 + 0.4 * rng.random()); r = 0.6 if rng.random() > big else rng.uniform(1.4, 2.4)
        tint = (b, b * rng.uniform(0.9, 1.0), b * rng.uniform(0.85, 1.0)) if rng.random() > 0.15 else (b, b * 0.85, b * 0.6)
        d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(c) for c in tint))
    return img


def base_sky(rng, glow=(0.5, 0.45), violet=1.0, gold=0.35):
    y = np.linspace(0, 1, H)[:, None, None]
    img = np.array([7, 9, 34]) * (1 - y) + np.array([28, 16, 70]) * y + np.zeros((1, W, 3))
    n1, n2 = noise(rng), noise(rng, base=2)
    neb = np.clip(n1 * 1.6 - 0.55, 0, 1) ** 1.4
    img += neb[..., None] * np.array([70, 32, 110]) * violet
    img += (np.clip(n2 - 0.6, 0, 1) * 2.5)[..., None] * np.array([30, 40, 120]) * violet
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - glow[0] * W) / W) ** 2 + ((yy - glow[1] * H) / H) ** 2)
    img += (np.exp(-(r / 0.28) ** 2) * gold)[..., None] * np.array([120, 80, 30]) * (0.6 + 0.4 * n1[..., None])
    return img


def to_img(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def space(rng):
    img = to_img(base_sky(rng, gold=0.45))
    return stars(img, rng, 2600, big=0.03)


def nebula(rng):
    a = base_sky(rng, glow=(0.5, 0.43), violet=1.25, gold=0.25)
    yy, xx = np.mgrid[0:H, 0:W]; r = np.sqrt(((xx - W / 2) / W) ** 2 + ((yy - 0.43 * H) / H) ** 2)
    a *= (0.55 + 0.45 * np.clip(r / 0.25, 0, 1))[..., None]          # calmer, darker middle for the eye
    return stars(to_img(a), rng, 1800, big=0.02)


def sky(rng):
    a = base_sky(rng, glow=(0.5, 0.9), gold=0.3)
    yy, xx = np.mgrid[0:H, 0:W]
    dist = np.abs((yy - H * 0.15) - (xx - W * 0.1) * 1.4) / H          # a diagonal band: the Milky Way
    band = np.exp(-(dist / 0.12) ** 2) * (0.5 + 0.8 * noise(rng, base=6))
    a += band[..., None] * np.array([60, 52, 90])
    img = stars(to_img(a), rng, 2000, big=0.02)
    return stars(img, rng, 5000, big=0.0, region=lambda x, y: abs((y - H * 0.15) - (x - W * 0.1) * 1.4) / H < 0.1)


def tower(d, cx, base_y, w, tiers=7, color=(6, 6, 18)):
    """Silhouette of a South Indian temple tower: stepped tiers narrowing upwards, a barrel-shaped top."""
    y = base_y; tw = w
    for i in range(tiers):
        h = w * 0.16 * (1 - i * 0.04)
        d.rectangle([cx - tw / 2, y - h, cx + tw / 2, y], fill=color)
        for k in range(-3, 4):    # small niches along each tier
            d.rectangle([cx + k * tw / 8 - tw / 40, y - h * 0.85, cx + k * tw / 8 + tw / 40, y - h * 0.55], fill=color)
        y -= h; tw *= 0.86
    d.rounded_rectangle([cx - tw * 0.55, y - tw * 0.35, cx + tw * 0.55, y], radius=tw * 0.17, fill=color)
    for k in (-1, 0, 1):
        d.polygon([(cx + k * tw * 0.3 - 6, y - tw * 0.35), (cx + k * tw * 0.3, y - tw * 0.6), (cx + k * tw * 0.3 + 6, y - tw * 0.35)], fill=color)


def trails(rng):
    a = base_sky(rng, glow=(0.5, 0.95), gold=0.35) * 0.85
    img = to_img(a).convert("RGBA"); ov = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(ov)
    px, py = W * 0.5, H * 0.3                               # the pole star
    for _ in range(1400):
        r = rng.uniform(8, 1500); a0 = rng.uniform(0, 360); sweep = rng.uniform(25, 40)
        b = int(rng.uniform(60, 220)); col = (b, b, min(255, int(b * 1.1)), int(rng.uniform(80, 200)))
        if rng.random() < 0.12: col = (b, int(b * 0.8), int(b * 0.5), col[3])
        d.arc([px - r, py - r, px + r, py + r], a0, a0 + sweep, fill=col, width=1 if rng.random() > 0.1 else 2)
    img.alpha_composite(ov)
    d = ImageDraw.Draw(img)
    d.rectangle([0, H * 0.8, W, H], fill=(6, 6, 18))
    tower(d, W * 0.5, H * 0.8, W * 0.62)
    return img.convert("RGB")


def trails_sky(rng, S=2600):
    """Star trails round the pole star, without the tower, on a big square with the pole in the middle, so the
    renderer can turn it like a clock (the tower is drawn in front, still)."""
    global W, H
    w0, h0 = W, H; W = H = S
    try:
        a = base_sky(rng, glow=(0.5, 0.85), gold=0.3) * 0.85
    finally:
        W, H = w0, h0
    img = to_img(a).convert("RGBA"); ov = Image.new("RGBA", (S, S)); d = ImageDraw.Draw(ov); p = S / 2
    for _ in range(2600):
        r = rng.uniform(8, S * 0.72); a0 = rng.uniform(0, 360); sweep = rng.uniform(25, 40)
        b = int(rng.uniform(60, 220)); col = (b, b, min(255, int(b * 1.1)), int(rng.uniform(80, 200)))
        if rng.random() < 0.12: col = (b, int(b * 0.8), int(b * 0.5), col[3])
        d.arc([p - r, p - r, p + r, p + r], a0, a0 + sweep, fill=col, width=1 if rng.random() > 0.1 else 2)
    img.alpha_composite(ov)
    return img.convert("RGB")


def tower_layer(base_y=0.84, width=0.5):
    """The temple tower and the ground in front, as a see-through layer the size of the reel."""
    img = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(img)
    d.rectangle([0, H * base_y, W, H], fill=(6, 6, 18, 255)); tower(d, W * 0.5, H * base_y, W * width, color=(6, 6, 18, 255))
    return img


def temple(rng):
    a = base_sky(rng, glow=(0.5, 0.5), gold=0.4)
    img = stars(to_img(a), rng, 1600, big=0.02).convert("RGBA")
    d = ImageDraw.Draw(img); col = (14, 10, 22)
    for cx in (W * 0.06, W * 0.94, W * 0.3, W * 0.7):                 # carved pillars: shaft, rings, capital
        pw = W * (0.17 if cx in (W * 0.06, W * 0.94) else 0.1)
        d.rectangle([cx - pw / 2, 0, cx + pw / 2, H], fill=col)
        for yy in np.arange(H * 0.08, H, H * 0.11):
            d.rectangle([cx - pw * 0.62, yy, cx + pw * 0.62, yy + H * 0.018], fill=(20, 15, 30))
            d.ellipse([cx - pw * 0.3, yy + H * 0.035, cx + pw * 0.3, yy + H * 0.075], outline=(40, 30, 44), width=2)
    d.rectangle([0, 0, W, H * 0.06], fill=col)                         # the beam above
    glow = Image.new("RGBA", (W, H)); gd = ImageDraw.Draw(glow)       # faint warm light on the stone, from below
    gd.rectangle([0, H * 0.5, W, H], fill=(160, 90, 30, 60))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(200)))
    return img.convert("RGB")


MAKERS = {"space": space, "nebula": nebula, "sky": sky, "trails": trails, "trails-sky": trails_sky, "temple": temple}

if __name__ == "__main__":
    out = sys.argv[1]; names = sys.argv[2:] or list(MAKERS); os.makedirs(out, exist_ok=True)
    for i, n in enumerate(names):
        MAKERS[n](np.random.default_rng(100 + i)).save(os.path.join(out, f"{n}.png")); print("drew", n)
