#!/usr/bin/env python3
"""
Builds the "alien dusk" layered wallpaper for wallpaper-parallax.py:

  <out>/alien-dusk.png                  flattened preview (switcher, pywal, rofi)
  <out>/alien-dusk.layers/layers.json   the layers and their shift multipliers
  <out>/alien-dusk.layers/*.png         one transparent PNG per depth

Each layer is exactly as wide as its speed needs: a layer moving at `shift`
travels shift x the daemon's full pan (pan_per_ws x (workspaces - 1)), so it
is the screen width plus that much. Deterministic (fixed seed), so running it
again gives the same scene.

  alien-dusk.py [out-dir]      default: ~/Pictures/wallpapers/parallax
"""

import json
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SCREEN_W, H = 1920, 1200
TRAVEL = 180 * 9          # wallpaper-parallax.py: pan_per_ws x (workspaces - 1)
NAME = "alien-dusk"

rng = np.random.default_rng(20261224)


def width_for(shift):
    return SCREEN_W + int(math.ceil(TRAVEL * shift)) + 8


def ridge(width, base, amplitude, octaves, roughness=0.5, seed=0):
    """A mountain skyline: y (pixels from the top) for each x."""
    r = np.random.default_rng(seed)
    x = np.arange(width, dtype=np.float64)
    y = np.zeros(width)
    amp, period = 1.0, width / 2.5
    total = 0.0
    for _ in range(octaves):
        knots = r.uniform(-1, 1, int(width / period) + 3)
        pos = x / period
        i = pos.astype(int)
        t = pos - i
        t = t * t * (3 - 2 * t)
        y += amp * (knots[i] * (1 - t) + knots[i + 1] * t)
        total += amp
        amp *= roughness
        period /= 2.1
    return base - (y / total) * amplitude


def vertical_gradient(width, height, stops):
    """RGBA array, colours interpolated between (fraction, (r,g,b,a)) stops."""
    f = np.linspace(0, 1, height)[:, None]
    out = np.zeros((height, 1, 4))
    for (f0, c0), (f1, c1) in zip(stops, stops[1:]):
        m = (f >= f0) & (f <= f1)
        t = np.clip((f - f0) / max(f1 - f0, 1e-6), 0, 1)
        col = np.array(c0) * (1 - t) + np.array(c1) * t
        out = np.where(m[..., None], col[:, None, :], out)
    return np.repeat(out, width, axis=1)


def fill_below(width, skyline, colour_top, colour_bottom, fade_to=None):
    """A layer filled below `skyline`, shaded from colour_top at the crest
    to colour_bottom at the bottom edge; optional haze colour at the base."""
    rows = np.arange(H)[:, None]
    inside = rows >= skyline[None, :]
    depth = np.clip((rows - skyline[None, :]) / 420.0, 0, 1)
    top, bottom = np.array(colour_top, float), np.array(colour_bottom, float)
    rgba = top * (1 - depth[..., None]) + bottom * depth[..., None]
    if fade_to is not None:
        haze_c, haze_start, haze_alpha = fade_to
        h = np.clip((rows - haze_start) / (H - haze_start), 0, 1) ** 1.4 * haze_alpha
        rgba = rgba * (1 - h[..., None]) + np.array(haze_c, float) * h[..., None]
    # Clear pixels keep the crest's colour: PIL blurs RGBA without
    # premultiplying, so black ones would darken the blurred edge.
    clear = np.array(list(colour_top[:3]) + [0], float)
    return np.where(inside[..., None], rgba, clear)


def to_image(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


def overlay(img, draw):
    """Run draw(ImageDraw) on a clear layer and composite it over `img`.
    ImageDraw writes a fill's alpha straight into the pixels, so drawing a
    faint star on an opaque layer would punch a hole in it instead."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw(ImageDraw.Draw(layer, "RGBA"))
    return Image.alpha_composite(img, layer)


# ------------------------------------------------------------------ layers --

def sky(shift):
    w = width_for(shift)
    arr = vertical_gradient(w, H, [
        (0.00, (8, 6, 26, 255)),
        (0.35, (34, 14, 64, 255)),
        (0.58, (96, 28, 92, 255)),
        (0.70, (214, 78, 82, 255)),
        (0.78, (255, 150, 92, 255)),
        (1.00, (255, 188, 120, 255)),
    ])
    img = to_image(arr)

    # stars, thinning toward the horizon glow
    def stars(d):
        for _ in range(1400):
            x, y = rng.uniform(0, w), rng.uniform(0, H * 0.62)
            fade = max(0.0, 1 - y / (H * 0.62))
            a = int(rng.uniform(60, 255) * fade)
            s = rng.choice([0.6, 0.9, 1.3, 1.8], p=[0.55, 0.3, 0.12, 0.03])
            d.ellipse([x - s, y - s, x + s, y + s], fill=(255, 240, 255, a))
    img = overlay(img, stars)

    # a ringed planet, its glow first
    cx, cy, r = w * 0.62, H * 0.27, 150
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for k in range(18, 0, -1):
        rr = r + k * 14
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(255, 120, 170, int(6 + (18 - k) * 1.2)))
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(30)))

    planet = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(planet)
    # back half of the ring, behind the planet
    ring_box = [cx - r * 2.2, cy - r * 0.42, cx + r * 2.2, cy + r * 0.42]
    pd.arc(ring_box, 180, 360, fill=(255, 205, 220, 150), width=10)
    pd.arc([b + o for b, o in zip(ring_box, (14, 5, -14, -5))], 180, 360, fill=(255, 170, 200, 90), width=6)
    # the sphere, shaded with a terminator toward the upper left
    yy, xx = np.mgrid[0:2 * r, 0:2 * r]
    dx, dy = (xx - r) / r, (yy - r) / r
    inside = dx * dx + dy * dy <= 1
    light = np.clip(0.35 + 0.65 * (-(dx * 0.55 + dy * 0.75)), 0, 1)
    bands = 0.5 + 0.5 * np.sin(dy * 14 + np.sin(dx * 3) * 1.4)
    col = np.stack([150 + 90 * light + 15 * bands,
                    60 + 70 * light + 12 * bands,
                    120 + 80 * light + 10 * bands,
                    np.where(inside, 255, 0)], -1)
    planet.alpha_composite(to_image(col), (int(cx - r), int(cy - r)))
    # front half of the ring, over the planet
    pd.arc(ring_box, 0, 180, fill=(255, 215, 228, 190), width=10)
    pd.arc([b + o for b, o in zip(ring_box, (14, 5, -14, -5))], 0, 180, fill=(255, 175, 205, 120), width=6)
    img = Image.alpha_composite(img, planet)

    # a small crescent moon (the shadow disc is opaque sky colour)
    mx, my, mr = w * 0.24, H * 0.18, 26

    def moon(d):
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(235, 220, 245, 255))
        d.ellipse([mx - mr + 9, my - mr - 4, mx + mr + 9, my + mr - 4], fill=(16, 9, 38, 255))
    return overlay(img, moon)


def far_mountains(shift):
    w = width_for(shift)
    line = ridge(w, H * 0.66, 210, 6, 0.55, seed=11)
    arr = fill_below(w, line, (150, 70, 140, 255), (110, 46, 110, 255),
                     fade_to=((255, 160, 120, 255), H * 0.66, 0.55))
    return to_image(arr).filter(ImageFilter.GaussianBlur(3))


def mid_mountains(shift):
    w = width_for(shift)
    line = ridge(w, H * 0.74, 260, 7, 0.52, seed=23)
    arr = fill_below(w, line, (78, 30, 92, 255), (44, 18, 62, 255),
                     fade_to=((200, 100, 120, 255), H * 0.8, 0.45))
    img = to_image(arr)
    # rim light along the crest from the glow behind
    rim = Image.new("RGBA", img.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    pts = [(x, float(line[x])) for x in range(0, w, 3)]
    rd.line(pts, fill=(255, 150, 130, 70), width=4)
    img = Image.alpha_composite(img, rim.filter(ImageFilter.GaussianBlur(3)))
    return img.filter(ImageFilter.GaussianBlur(1.2))


def outpost_hills(shift):
    w = width_for(shift)
    line = ridge(w, H * 0.84, 130, 5, 0.5, seed=37)
    arr = fill_below(w, line, (34, 14, 48, 255), (20, 8, 30, 255),
                     fade_to=((120, 60, 100, 255), H * 0.9, 0.35))
    img = to_image(arr)
    town = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(town, "RGBA")
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    # a few clusters of spires with lit windows and beacon lights
    for cxf in (0.12, 0.31, 0.47, 0.63, 0.86):
        cx = int(w * cxf)
        base = float(line[min(max(cx, 0), w - 1)])
        for _ in range(int(rng.integers(4, 8))):
            bx = cx + int(rng.normal(0, 38))
            bw = int(rng.integers(8, 20))
            bh = int(rng.integers(40, 170))
            top = base - bh
            d.polygon([(bx - bw, base + 6), (bx - bw, top + bw), (bx, top),
                       (bx + bw, top + bw), (bx + bw, base + 6)], fill=(16, 7, 24, 255))
            for _ in range(int(bh / 14)):
                wy = rng.uniform(top + bw, base - 4)
                wx = bx + rng.uniform(-bw + 3, bw - 3)
                c = (255, 190, 120) if rng.random() < 0.7 else (120, 230, 255)
                d.rectangle([wx - 1, wy - 1, wx + 1, wy + 1], fill=c + (230,))
                g.ellipse([wx - 5, wy - 5, wx + 5, wy + 5], fill=c + (60,))
            g.ellipse([bx - 9, top - 9, bx + 9, top + 9], fill=(255, 80, 120, 140))
            d.ellipse([bx - 2, top - 2, bx + 2, top + 2], fill=(255, 120, 150, 255))
    img = Image.alpha_composite(img, town)
    img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(4)))
    return img.filter(ImageFilter.GaussianBlur(0.4))


def foreground(shift):
    w = width_for(shift)
    img = Image.new("RGBA", (w, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    dark = (7, 4, 12, 255)
    # rocky ground along the bottom
    line = ridge(w, H * 0.94, 70, 6, 0.6, seed=53)
    d.polygon([(0, H)] + [(x, float(line[x])) for x in range(0, w, 4)] + [(w - 1, H)], fill=dark)
    # crystal spires and rock towers, spread along the whole width
    x = 60
    while x < w:
        base = float(line[min(x, w - 1)])
        kind = rng.random()
        if kind < 0.45:          # cluster of crystal shards
            for _ in range(int(rng.integers(3, 6))):
                sx = x + rng.normal(0, 26)
                sh = rng.uniform(120, 420)
                sw = rng.uniform(12, 30)
                lean = rng.normal(0, 0.18)
                tip = (sx + lean * sh, base - sh)
                d.polygon([(sx - sw, base + 10), tip, (sx + sw, base + 10)], fill=dark)
                # a faint cold edge light on one side
                d.line([(sx + sw * 0.55, base - 4), (tip[0] + 1, tip[1] + 8)],
                       fill=(140, 200, 255, 55), width=2)
        else:                    # a leaning, tapering rock spire
            th = rng.uniform(180, 560)
            tw = rng.uniform(22, 55)
            lean = rng.normal(0, 0.12) * th
            left, right = [], []
            for k in range(13):
                f = k / 12
                half = tw * (1 - f) ** 0.8 + 2
                cx = x + lean * f * f + math.sin(f * 7 + x) * tw * 0.25
                left.append((cx - half + rng.normal(0, 3), base - th * f))
                right.append((cx + half + rng.normal(0, 3), base - th * f))
            d.polygon([(x - tw * 1.6, base + 20)] + left + right[::-1] + [(x + tw * 1.6, base + 20)],
                      fill=dark)
        x += int(rng.uniform(260, 620))
    return img


LAYERS = [
    ("0-sky.png", 0.08, sky),
    ("1-far-mountains.png", 0.25, far_mountains),
    ("2-mid-mountains.png", 0.45, mid_mountains),
    ("3-outpost-hills.png", 0.70, outpost_hills),
    ("4-foreground.png", 1.15, foreground),
]


def main(argv):
    out = os.path.expanduser(argv[1] if len(argv) > 1 else "~/Pictures/wallpapers/parallax")
    folder = os.path.join(out, NAME + ".layers")
    os.makedirs(folder, exist_ok=True)

    preview = Image.new("RGBA", (SCREEN_W, H), (0, 0, 0, 255))
    manifest = []
    for file, shift, build in LAYERS:
        img = build(shift)
        img.save(os.path.join(folder, file), optimize=True)
        manifest.append({"file": file, "shift_multiplier": shift})
        # the preview is the middle workspace: every layer centred
        x = -(img.width - SCREEN_W) // 2
        preview.alpha_composite(img.crop((-x, 0, -x + SCREEN_W, H)))
        print(f"{file}: {img.width}x{img.height}, shift {shift}")

    with open(os.path.join(folder, "layers.json"), "w") as fh:
        json.dump({"layers": manifest}, fh, indent=2)
        fh.write("\n")
    preview.convert("RGB").save(os.path.join(out, NAME + ".png"), optimize=True)
    print("preview:", os.path.join(out, NAME + ".png"))


if __name__ == "__main__":
    main(sys.argv)
