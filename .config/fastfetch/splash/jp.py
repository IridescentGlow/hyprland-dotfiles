"""The splash scenes in Japanese characters: used while Japanese mode is on
(SUPER+ALT+J), unless `splash jp off` asked for ASCII. splash.py renders a scene
in ASCII as always, then japanise() swaps every character:

  half-width katakana, one cell each, take the place of single characters, by
      shape for lines (/ is ﾉ, [ is ｢) and by weight for shading
  kanji, two cells each, fill the shaded surfaces: words that suit the scene,
      few strokes where it is dim and many where it is bright
"""
import os
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")

# ASCII -> katakana that may stand for it. Not ﾞ or ﾟ: terminals join those to
# the character before them, which would shift the rest of the row.
KANA = {
    ".": "･", "·": "･", "'": "･", "`": "･", ",": "､", ":": "ｨｯ", ";": "､", "\"": "ｯ",
    "-": "ｰ", "~": "ﾍ", "_": "ｰ", "=": "ﾆ", "/": "ﾉ", "\\": "ﾍ", "|": "ﾄ", "x": "ﾒ", "X": "ﾒ",
    "[": "｢", "]": "｣", "{": "｢", "}": "｣", "(": "｢", ")": "｣", "<": "ｸ", ">": "ﾌ",
    "+": "ﾅﾒ", "*": "ｷﾒｵ", "o": "ﾛ", "O": "ﾛ", "0": "ﾛ", "1": "ｲ", "#": "ｻｷﾇ", "%": "ﾈﾓ", "@": "ﾎﾈｶ", "Д": "ﾎ",
}
# the emblem's shading, light to heavy
_EMBLEM = {"o": "ﾂｼ", "s": "ﾗﾌ", "y": "ﾜｸ", "h": "ｱﾏ", "d": "ﾑﾁ", "m": "ﾓﾙ", "N": "ﾈﾎ"}
SCENE_KANA = {"arch": _EMBLEM, "arch3d": _EMBLEM, "darknet": {":": "ｼﾂﾐﾝｿ"}}   # darknet's : is land

# scene: (its shading characters light to heavy, kanji few strokes to many,
#         how far down they go: below its bloom the rose is all outlines)
KANJI = {
    "arch": ("=+osyhdmN", "一二人入大山川弓門空起動電脳轟龍", 1),
    "arch3d": ("=+osyhdmN", "一二人入大山川弓門空宙無限夢幻龍", 1),
    "blackhole": ("=+*#%@", "一二人穴火光引力宇宙時空星重黒闇", 1),
    "rose": (":-=+*#%@", "一人入夕小花水咲赤恋夢葉愛薔薇", 0.4),
    "tux": ("=+*#%@", "一二人入小水氷日空海南極鳥企鵝響", 1),
    "custom": ("=+*#%@", "一二人入大山川火月光花空夢星龍響", 1),
}


def wanted():
    return (STATE / "jp-mode").exists() and not (STATE / "splash-ascii").exists()


def japanise(name, frames):
    import numpy as np
    h, w = frames[0][0].shape
    rows = np.arange(h)[:, None] + np.zeros((1, w))
    # which of a character's stand-ins a cell uses: fixed, so nothing flickers
    pick = np.random.default_rng(5).integers(0, 60, (h, w))
    table = {**KANA, **SCENE_KANA.get(name, {})}
    shades, words, down = KANJI.get(name, ("", "", 0))
    words = np.array(list(words))
    L, R = slice(0, w // 2 * 2, 2), slice(1, w // 2 * 2, 2)      # the two halves of a kanji
    out = []
    for chars, rgb in frames:
        new, rgb = chars.copy(), rgb.copy()
        for ch in np.unique(chars):
            if ch != " ":
                opts = np.array(list(table.get(ch, "ｱｶｻﾀﾅﾊﾏﾗﾜ" if ch.isascii() else ch)))
                at = chars == ch
                new[at] = opts[pick[at] % len(opts)]
        if shades:
            level = np.full(chars.shape, -1)
            for i, ch in enumerate(shades):
                level[chars == ch] = i
            level[rows >= down * h] = -1
            a, b = level[:, L], level[:, R]
            both = (a >= 0) & (b >= 0)
            k = ((a + b) / 2 / (len(shades) - 1) * (len(words) - 4)).astype(int) + pick[:, L] % 4
            mean = ((rgb[:, L].astype(int) + rgb[:, R]) // 2).astype(np.uint8)
            new[:, L] = np.where(both, words[k], new[:, L])
            new[:, R] = np.where(both, "", new[:, R])            # covered by the kanji
            rgb[:, L] = np.where(both[..., None], mean, rgb[:, L])
            rgb[:, R] = np.where(both[..., None], mean, rgb[:, R])
        out.append((new, rgb))
    return out
