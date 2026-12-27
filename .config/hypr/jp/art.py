#!/usr/bin/env python3
"""art.py: draws the Japanese labels that are pictures. Only needed again to
change their words. Both are transparent around the strokes.

  rofi/launch-jp.png    起動 ("launch") on Rofi's picture, at twice its size
  kitty/margin-jp.png   端末 ("terminal") down the left padding of a terminal,
                        16 px wide like window_padding_width: never under text
"""
import os
import subprocess
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

CONF = os.path.expanduser("~/.config")


def font(name, size):
    file, index = subprocess.check_output(["fc-match", "-f", "%{file}|%{index}", name], text=True).split("|")
    return ImageFont.truetype(file, size, index=int(index))


def column(d, text, x, y, face, pitch, gap, fill):
    """`text` downwards from y; a full-width space moves on by `gap`."""
    for c in text:
        d.text((x, y), c, font=face, fill=fill, anchor="mm")
        y += gap if c == "　" else pitch
    return y


def launch(w=300, h=400):
    ink = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(ink)
    column(d, "起動", 112, 110, font("Dela Gothic One", 152), 164, 0, 255)
    column(d, "検索　選択　実行", 232, 44, font("Noto Sans CJK JP:bold", 25), 41, 30, 225)
    blur = lambda r, a: ink.filter(ImageFilter.GaussianBlur(r)).point(lambda v: int(v * a))
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    img.putalpha(ImageChops.lighter(blur(9, 0.42), blur(3, 0.5)))      # a faint shadow along the strokes
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), 255)] * 3 + [ink]))
    img.save(f"{CONF}/rofi/launch-jp.png")


def margin():
    img = Image.new("RGBA", (16, 156), (255, 255, 255, 0))
    column(ImageDraw.Draw(img), "端末　命令待機中", 8, 27, font("Noto Sans CJK JP:bold", 11), 15, 15, (255, 255, 255, 150))
    img.save(f"{CONF}/kitty/margin-jp.png")


launch()
margin()
