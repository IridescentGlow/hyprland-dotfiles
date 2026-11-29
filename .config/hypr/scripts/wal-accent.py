#!/usr/bin/env python3
"""Print the wallpaper's accent colour (from the pywal palette) as "r g b".

Picks the most colourful of wal colours 1-6, then pulls it into a lightness and
saturation range that reads well as glowing text on a dark translucent terminal.
"""
import colorsys, os

path = os.path.expanduser("~/.cache/wal/colors")
try:
    cols = [l.strip() for l in open(path) if l.strip().startswith("#")][1:7]
    hls = [colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in cols]
    h, l, s = max(hls, key=lambda c: c[2] * (1 - abs(c[1] - 0.55)))
    r, g, b = colorsys.hls_to_rgb(h, min(max(l, 0.5), 0.66), max(s, 0.6))
    print(round(r * 255), round(g * 255), round(b * 255))
except Exception:
    print("0 220 80")
