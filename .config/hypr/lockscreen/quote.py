#!/usr/bin/env python3
"""The quote of the day on the lock screen: Japanese, vertical, on the left;
English on the right. The quotes are quotes.json, next to this script.

    quote.py draw WIDTH HEIGHT   draw today's pair for a monitor of that size and
                                 print the hyprlang variables for its place
    quote.py left|right          path of the picture (image reload_cmd); draws
                                 the new pair first when the day has changed
    quote.py show [N]            print today's quote, or the one N days from now

One quote a day, in a shuffled order that runs through the whole list, so nothing
repeats until every quote has had its day. Each title's quotes are spread evenly
over that round: the more quotes a title has, the more often it comes up.
"""
import datetime as dt
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "hyprlock")
JA = "/usr/share/fonts/noto-cjk/NotoSansCJK-Medium.ttc"        # its first face is the Japanese one
EN = "/usr/share/fonts/Adwaita/AdwaitaSans-Regular.ttf"       # variable; the lock screen's own family
EN_WEIGHT, EN_NOTE = 500, 400
SHADOW, SPREAD = 0.2, 3   # opacity and blur of the shadow behind the text

COLUMN = 300              # the cards' width; the quotes sit in the same columns
# The free space between the cards (hyprlock.conf), from the top and bottom
# edges: left under Ship AI, above Now playing; right under System, above GitHub.
LEFT_GAP, RIGHT_GAP = (396, 224), (406, 338)
MARGIN = 28
NO_START = "、。，．！？…」』）ーっゃゅょッャュョァィゥェォ"   # never first in a column


def quotes():
    with open(os.path.join(HERE, "quotes.json"), encoding="utf-8") as fh:
        return json.load(fh)


def today(offset=0):
    q = quotes()
    rng, titles = random.Random("solarisx"), {}
    for one in rng.sample(q, len(q)):
        titles.setdefault(one["from"][1], []).append(one)
    order = []
    for same in titles.values():
        start = rng.random()
        order += [((i + start) / len(same), one) for i, one in enumerate(same)]
    order.sort(key=lambda x: x[0])
    return order[(dt.date.today().toordinal() + offset) % len(q)][1]


def colors():
    """Text colour and shadow, as the clock has them (lockdata.py colors)."""
    found = {}
    try:
        with open(os.path.join(CACHE, "colors.conf")) as fh:
            for name, value in re.findall(r"^\$(\w+) = rgba?\(([0-9a-fA-F]{6})", fh.read(), re.M):
                found[name] = tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
    except OSError:
        pass
    text = found.get("text", (240, 240, 240))
    return text, found.get("accent", text), found.get("shadow", (10, 14, 30))


def font(size, weight=None):
    """The Japanese face, or with a weight the English one."""
    from PIL import ImageFont
    f = ImageFont.truetype(EN if weight else JA, size, layout_engine=ImageFont.Layout.RAQM)
    if weight:
        f.set_variation_by_axes([weight if a["name"] in (b"Weight", "Weight") else
                                 min(max(size, a["minimum"]), a["maximum"]) for a in f.get_variation_axes()])
    return f


def columns(text, per):
    """Break `text` into columns of at most `per` characters: at punctuation
    when that leaves no stub, never starting a column with 。 or a small kana, nor ending one with 「."""
    out = []
    for part in re.findall(r"[^、。！？…]+[、。！？…」]*", text) or [text]:
        while len(part) > per:
            # into equal columns, so none is left with a character or two
            cut = -(-len(part) // -(-len(part) // per))
            while cut > 1 and (part[cut] in NO_START or part[cut - 1] in "「『"):
                cut -= 1
            out.append(part[:cut])
            part = part[cut:]
        if part:
            out.append(part)
    return out


def finish(layer, path):
    """Colour text over a faint shadow in a deep shade of the wallpaper's hue."""
    from PIL import Image, ImageFilter
    text, accent, shade = colors()
    blank = Image.new("RGBA", layer["main"].size, (0, 0, 0, 0))
    both = Image.new("L", layer["main"].size, 0)
    both.paste(255, mask=layer["main"])
    both.paste(255, mask=layer["note"])
    dark = both.filter(ImageFilter.GaussianBlur(SPREAD)).point(lambda v: int(v * SHADOW))
    blank.paste((*shade, 255), mask=dark)
    out = Image.new("RGBA", blank.size, (0, 0, 0, 0))
    out = Image.alpha_composite(out, blank)
    for key, colour in (("main", text), ("note", accent)):
        ink = Image.new("RGBA", blank.size, (*colour, 0))
        ink.putalpha(layer[key])
        out = Image.alpha_composite(out, ink)
    out.save(path + ".tmp.png")
    os.replace(path + ".tmp.png", path)


def draw_left(q, size, path, fits=True):
    from PIL import Image, ImageDraw
    w, h = size
    main, note = Image.new("L", size, 0), Image.new("L", size, 0)
    if fits:
        credit = "　".join(x for x in (q["by"][0], f"『{q['from'][0]}』" if q["by"][0] else q["from"][0]) if x)
        for px in range(46, 17, -2):
            f = font(px)
            step = round(px * 1.42)
            cols = columns(q["ja"], max(2, int((h - 8) / (px * 1.02))))
            small = font(15)
            note_len = small.getlength(credit, direction="ttb")
            wide = len(cols) * step + 34
            if wide <= w - 8 and all(f.getlength(c, direction="ttb") <= h - 8 for c in cols):
                break
        total = max([f.getlength(c, direction="ttb") for c in cols] + [min(note_len, h - 8)])
        top = (h - total) / 2
        x = (w + wide) / 2 - step / 2          # right to left
        d, n = ImageDraw.Draw(main), ImageDraw.Draw(note)
        for c in cols:
            d.text((x, top), c, fill=255, font=f, anchor="mt", direction="ttb", language="ja")
            x -= step
        while small.getlength(credit, direction="ttb") > h - 8 and small.size > 9:
            small = font(small.size - 1)
        x = (w - wide) / 2 + 12
        n.text((x, top + total - small.getlength(credit, direction="ttb")), credit, fill=225, font=small,
               anchor="mt", direction="ttb", language="ja")
    finish({"main": main, "note": note}, path)


def wrap(text, f, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and f.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def draw_right(q, size, path, fits=True):
    from PIL import Image, ImageDraw
    w, h = size
    main, note = Image.new("L", size, 0), Image.new("L", size, 0)
    if fits:
        for px in range(30, 13, -1):
            f = font(px, EN_WEIGHT)
            lines = wrap(q["en"], f, w - 12)
            tall = len(lines) * px * 1.32
            if tall + 60 <= h - 8 and all(f.getlength(l) <= w - 12 for l in lines):
                break
        small = font(13, EN_NOTE)
        notes = [t for t in (q["by"][1], q["from"][1]) if t]
        total = tall + 18 + len(notes) * 20
        y = (h - total) / 2
        d, n = ImageDraw.Draw(main), ImageDraw.Draw(note)
        for l in lines:
            d.text((w - 6, y), l, fill=255, font=f, anchor="ra")
            y += px * 1.32
        y += 14
        for t in notes:
            n.text((w - 6, y), t, fill=225, font=small, anchor="ra")
            y += 20
    finish({"main": main, "note": note}, path)


def paths():
    return {side: os.path.join(CACHE, f"quote-{side}.png") for side in ("left", "right")}


def state():
    """What the pictures show: the day, the room they were drawn for, colours."""
    try:
        with open(os.path.join(CACHE, "quote.json")) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def draw(height):
    q, p = today(), paths()
    want = {"day": dt.date.today().isoformat(), "height": height, "quote": q, "colors": [list(c) for c in colors()], "v": 3}
    if state() == want and all(os.path.exists(x) for x in p.values()):
        return
    # At least COLUMN tall: hyprlock's `size` is the shorter side. On a screen
    # too low for a quote between the cards (the TV) the pictures stay empty.
    for one, gap in ((draw_left, LEFT_GAP), (draw_right, RIGHT_GAP)):
        tall = room(height, gap)
        one(q, (COLUMN, max(COLUMN, tall)), p[one.__name__[5:]], fits=tall >= COLUMN)
    with open(os.path.join(CACHE, "quote.json.tmp"), "w") as fh:
        json.dump(want, fh, ensure_ascii=False)
    os.replace(os.path.join(CACHE, "quote.json.tmp"), os.path.join(CACHE, "quote.json"))


def room(height, gap):
    return height - gap[0] - gap[1] - 2 * MARGIN


def main(argv):
    os.makedirs(CACHE, exist_ok=True)
    cmd = argv[1] if len(argv) > 1 else "show"
    if cmd == "draw":
        draw(int(argv[3]))
        print(f"$quoteltop = -{LEFT_GAP[0] + MARGIN}\n$quotertop = -{RIGHT_GAP[0] + MARGIN}")
    elif cmd in ("left", "right"):
        draw(state().get("height") or 1200)
        print(paths()[cmd])
    elif cmd == "show":
        q = today(int(argv[2]) if len(argv) > 2 else 0)
        print(f"{q['ja']}\n{q['en']}\n— {q['by'][1] or q['from'][1]}" + (f", {q['from'][1]}" if q["by"][1] else ""))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
