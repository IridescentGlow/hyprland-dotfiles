#!/usr/bin/env python3
"""Animated fastfetch splash. The shell side lives in splash.zsh.

    splash.py draw --scene NAME
        Clear the screen, print the first frame with fastfetch's info (piped
        in) beside it, then print "<rows> <frames-file> <fps> <width>".
    splash.py play --frames FILE --shell-pid PID [--scene NAME ...]
        Loop the frames in place from the background (started by splash.zsh),
        recolouring them when the pywal palette changes.
    splash.py render --scene NAME [--rows N] [--text] [--png FILE]
        Render and cache a scene, optionally previewing it.
    splash.py prerender
        Render every scene for the current palette (wallpaper-sync.sh, and
        when the characters are switched between Japanese and ASCII).

Scenes are rendered once per (scene, size, pywal palette) into ~/.cache/splash,
so playback is only a loop of single os.write() calls.
"""
import argparse
import colorsys
import fcntl
import hashlib
import heapq
import itertools
import math
import os
import re
import signal
import struct
import subprocess
import sys
import termios
import time
import unicodedata
from pathlib import Path

import jp

VERSION = 1
HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "splash"
WAL_COLORS = Path(os.environ.get("SPLASH_WAL_COLORS") or Path.home() / ".cache/wal/colors")
CLASSIC_FRAMES = HERE.parent / "frames_pywal"
CELL_ASPECT = 2.15  # glyph height / width of the terminal font (MesloLGS)
GAP = 3             # fastfetch's logo padding.right
FPS = 20

FALLBACK_PALETTE = (
    "#0f1117", "#c4566b", "#4fa37a", "#d0a35c", "#5c8ad6", "#a46cc9", "#4bb3c0", "#d7dae0",
    "#5c6370", "#c4566b", "#4fa37a", "#d0a35c", "#5c8ad6", "#a46cc9", "#4bb3c0", "#f2f4f8",
)


# ── palette ──────────────────────────────────────────────────────────────────

def hex_rgb(s):
    s = s.strip().lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def load_palette():
    try:
        cols = [hex_rgb(t) for t in WAL_COLORS.read_text().split() if t.startswith("#")]
    except (OSError, ValueError):
        cols = []
    return cols[:16] if len(cols) >= 16 else [hex_rgb(c) for c in FALLBACK_PALETTE]


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _hsv(c):
    return colorsys.rgb_to_hsv(*(x / 255 for x in c))


def _hue_dist(a, b):
    d = abs(_hsv(a)[0] - _hsv(b)[0])
    return min(d, 1 - d)


def accents(pal):
    """(primary, secondary): the strongest colour of the palette's dominant hue
    family, and the most vivid colour that contrasts with it."""
    cand = pal[1:7]

    def vivid(c):
        _, s, v = _hsv(c)
        return s * v

    def density(c):
        return sum(_hsv(o)[1] * math.exp(-(_hue_dist(c, o) / 0.06) ** 2) for o in cand)

    primary = max(cand, key=lambda c: density(c) * (0.4 + vivid(c)))
    secondary = max((c for c in cand if c != primary),
                    key=lambda c: _hue_dist(c, primary) * (0.3 + vivid(c)))
    return primary, secondary


def gradient(stops, n=48):
    import numpy as np
    stops = np.asarray(stops, float)
    x = np.linspace(0, len(stops) - 1, n)
    k = np.minimum(x.astype(int), len(stops) - 2)
    f = (x - k)[:, None]
    return (stops[k] * (1 - f) + stops[k + 1] * f).round().astype(np.uint8)


# ── frame encoding ───────────────────────────────────────────────────────────

def encode(chars, rgb):
    """One frame (H x W chars, H x W x 3 colours) -> H escape-coded rows."""
    rows = []
    for crow, colrow in zip(chars.tolist(), rgb.tolist()):
        out, cur = [], None
        for ch, c in zip(crow, colrow):
            if ch != " " and c != cur:
                out.append("\x1b[38;2;%d;%d;%dm" % tuple(c))
                cur = c
            out.append(ch)
        rows.append("".join(out))
    return rows


def cell_chars(cov, val, cx, cy, ramp):
    """Pick a character per cell. Solid cells use the brightness ramp; cells on
    a silhouette edge get / \\ | _ - ' following the edge, so outlines stay crisp
    at terminal resolution. cx, cy: centroid of the covered part of the cell in
    unit-square cell coordinates (y up), i.e. the direction of the shape's
    inside. Undoing the cell's stretch turns that into the true edge normal."""
    import numpy as np
    ramp = np.array(list(ramp))
    idx = np.clip(np.rint(val * (len(ramp) - 1)), 1, len(ramp) - 1).astype(int)
    out = ramp[idx]
    tangent = (np.degrees(np.arctan2(cy / CELL_ASPECT, cx)) + 90.0) % 180.0
    edge = (cov >= 0.22) & (cov < 0.80)
    flat = (tangent < 22) | (tangent > 158)
    low = cov < 0.42
    horiz = np.where(cy < 0, np.where(low, "_", "-"), np.where(low, "'", "-"))
    slant = np.where(tangent < 76, "/", np.where(tangent <= 104, "|", "\\"))
    out = np.where(edge, np.where(flat, horiz, slant), out)
    # slivers (tips, corners): just a mark where the ink is
    tip = np.where(cy > 0.12, "'", np.where(cy < -0.12, ".", "-"))
    out = np.where(cov < 0.22, tip, out)
    return np.where(cov < 0.08, " ", out)


def downsample(mask, value, rgb, H, W, sy, sx):
    """Collapse a supersampled image to cells: coverage, mean value and colour
    of the covered part, and the centroid of the covered part."""
    import numpy as np
    m = mask.reshape(H, sy, W, sx).astype(float)
    n = m.sum((1, 3))
    cov = n / (sy * sx)
    safe = np.maximum(n, 1)
    val = (value.reshape(H, sy, W, sx) * m).sum((1, 3)) / safe
    col = (rgb.reshape(H, sy, W, sx, 3) * m[..., None]).sum((1, 3)) / safe[..., None]
    ox = (np.arange(sx) + 0.5) / sx - 0.5
    oy = 0.5 - (np.arange(sy) + 0.5) / sy
    cx = (m * ox[None, None, None, :]).sum((1, 3)) / safe
    cy = (m * oy[None, :, None, None]).sum((1, 3)) / safe
    return cov, val, col.round().astype(np.uint8), cx, cy


# ── scene: black hole ────────────────────────────────────────────────────────

def _trace_black_hole(dirs, cam, r_in, r_out, dist):
    """Trace light rays back from the camera past a Schwarzschild black hole
    (units of the Schwarzschild radius), stopping at the first crossing of the
    accretion disk. Uses the classic trick of integrating the photon orbit
    equation in flat coordinates: x'' = -1.5 h^2 x / r^5."""
    import numpy as np
    n = len(dirs)
    x = np.repeat(cam[None], n, 0)
    v = dirs.copy()
    h2 = np.sum(np.cross(x, v) ** 2, 1)
    state = np.zeros(n, np.int8)  # 0 flying, 1 hit the disk, 2 fell in, 3 escaped
    hit_r, hit_phi, hit_cos = np.zeros(n), np.zeros(n), np.zeros(n)
    act = np.arange(n)
    for _ in range(4000):
        if act.size == 0:
            break
        xa, va, ha = x[act], v[act], h2[act][:, None]
        r = np.linalg.norm(xa, axis=1)
        dt = np.clip(0.05 * r, 0.01, 0.5)[:, None]
        vh = va - 0.75 * dt * ha * xa / (r ** 5)[:, None]
        xn = xa + dt * vh
        rn = np.linalg.norm(xn, axis=1)
        vn = vh - 0.75 * dt * ha * xn / (rn ** 5)[:, None]
        y0, y1 = xa[:, 1], xn[:, 1]
        crossing = (y0 * y1 < 0) | ((y1 == 0) & (y0 != 0))
        f = np.where(crossing, y0 / np.where(crossing, y0 - y1, 1), 0)[:, None]
        xc = xa + (xn - xa) * f
        rc = np.hypot(xc[:, 0], xc[:, 2])
        disk = crossing & (rc >= r_in) & (rc <= r_out)
        hole = ~disk & (rn < 1.0)
        away = ~disk & ~hole & (rn > dist * 1.25) & (np.sum(xn * vn, 1) > 0)
        if disk.any():
            idx = act[disk]
            phi = np.arctan2(xc[disk, 2], xc[disk, 0])
            vd = vn[disk] / np.linalg.norm(vn[disk], axis=1)[:, None]
            # orbital direction (counter-clockwise seen from above) vs. the
            # direction the light leaves towards the camera: Doppler beaming
            hit_cos[idx] = np.sin(phi) * vd[:, 0] - np.cos(phi) * vd[:, 2]
            hit_r[idx], hit_phi[idx] = rc[disk], phi
            state[idx] = 1
        state[act[hole]] = 2
        state[act[away]] = 3
        x[act], v[act] = xn, vn
        act = act[state[act] == 0]
    state[act] = 2  # still circling the photon sphere: call it captured
    return state, hit_r, hit_phi, hit_cos, np.sqrt(h2)


def render_black_hole(H, pal, nframes=160):
    """Gargantua-style black hole: a lensed accretion disk wrapping over and
    under the shadow, Doppler-bright on its approaching side, differential
    rotation, a photon ring, and twinkling stars."""
    import numpy as np
    W = round(H * 2.55)
    primary, _ = accents(pal)
    dark, dim, light = pal[0], pal[8], pal[15]
    lut = gradient([mix(dark, primary, 0.45), primary, mix(primary, light, 0.55), light])
    sx, sy = 2, 4
    nx, ny = W * sx, H * sy

    r_in, r_out, dist = 3.0, 9.5, 26.0
    elev = math.radians(16.0)
    cam = np.array([0.0, dist * math.sin(elev), -dist * math.cos(elev)])
    fwd = -cam / dist
    right = np.cross(fwd, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    half_w = 9.4 / dist
    u = ((np.arange(nx) + 0.5) / nx * 2 - 1) * half_w
    v = ((np.arange(ny) + 0.5) / ny * 2 - 1) * half_w * H * CELL_ASPECT / W
    U, V = np.meshgrid(u, -v)
    dirs = (fwd + U[..., None] * right + V[..., None] * up).reshape(-1, 3)
    dirs /= np.linalg.norm(dirs, axis=1)[:, None]
    state, hr, hphi, hcos, b = _trace_black_hole(dirs, cam, r_in, r_out, dist)

    # Disk texture: concentric rings of streaky gas. Each ring turns a whole
    # number of times per loop (faster inside, roughly Keplerian), and the
    # texture blends between neighbouring rings, so the loop is seamless.
    rng = np.random.default_rng(1977)
    ring_w = 0.45
    n_rings = int((r_out - r_in) / ring_w) + 3
    ring_r = r_in + ring_w * np.arange(n_rings)
    turns = np.maximum(1, np.rint(3.0 * (r_in / ring_r) ** 1.5)).astype(int)
    harm = 6
    m = rng.integers(2, 13, (n_rings, harm))
    amp = rng.uniform(0.3, 1.0, (n_rings, harm)) / np.sqrt(m)
    ph = rng.uniform(0, 2 * math.pi, (n_rings, harm))
    amp /= amp.sum(1, keepdims=True)

    d = state == 1
    r, phi = hr[d], hphi[d]
    q = (r - r_in) / ring_w
    k0 = np.clip(q.astype(int), 0, n_rings - 2)
    fq = q - k0
    fq = fq * fq * (3 - 2 * fq)
    beta = np.sqrt(0.5 / (r - 1.0))
    g = np.sqrt(1 - beta ** 2) / (1 - beta * hcos[d])
    beam = np.clip(g, 0.4, 2.5) ** 1.6 * np.sqrt(1 - 1 / r)
    inner = np.clip((r - r_in) / 0.7, 0, 1)
    outer = 1 - np.clip((r - (r_out - 3.5)) / 3.5, 0, 1)
    profile = (r_in / r) ** 2.0 * inner * (0.25 + 0.75 * inner) * outer ** 1.5
    glow = np.where(d, 0, 1.6 * np.exp(-((b - 2.598) / 0.2) ** 2))

    def ring_tex(k, t):
        arg = m[k] * (phi - 2 * math.pi * turns[k] * t)[:, None] + ph[k]
        return (amp[k] * np.cos(arg)).sum(1)

    # stars: fixed cells, twinkling with whole-number frequencies
    esc = (state == 3).reshape(H, sy, W, sx).mean((1, 3))
    star = (rng.random((H, W)) < 0.05) & (esc > 0.99)
    s_amp = rng.uniform(0.25, 1.0, (H, W))
    s_frq = rng.integers(1, 4, (H, W))
    s_ph = rng.uniform(0, 1, (H, W))
    star_lut = gradient([mix(dark, dim, 0.6), dim, mix(dim, light, 0.6)], 16)

    ramp = " .:-=+*#%@"
    frames = []
    for fi in range(nframes):
        t = fi / nframes
        tex = ring_tex(k0, t) * (1 - fq) + ring_tex(k0 + 1, t) * fq
        tex = (0.5 + 0.5 * np.clip(tex * 2.2, -1, 1)) ** 2
        val = glow.copy()
        val[d] = profile * beam * (0.12 + 0.88 * tex)
        cell = val.reshape(H, sy, W, sx).mean((1, 3))
        lum = 1 - np.exp(-5.0 * cell)
        idx = np.clip(np.rint(lum * (len(ramp) - 1)), 0, len(ramp) - 1).astype(int)
        chars = np.array(list(ramp))[idx]
        rgb = lut[np.clip((lum ** 0.8 * (len(lut) - 1)).astype(int), 0, len(lut) - 1)]
        tw = s_amp * (0.55 + 0.45 * np.sin(2 * math.pi * (s_frq * t + s_ph)))
        show = star & (lum < 0.08)
        chars = np.where(show, np.where(tw > 0.85, "*", np.where(tw > 0.6, "+", ".")), chars)
        rgb = np.where(show[..., None], star_lut[np.clip((tw * 15).astype(int), 0, 15)], rgb)
        frames.append((chars, rgb))
    return frames


# ── scene: 3D Arch logo ──────────────────────────────────────────────────────

# First path of /usr/share/pixmaps/archlinux-logo.svg (the logo without "TM").
ARCH_PATH = (
    "m127.98 12.07c-10.316 25.309-16.543 41.855-28.031 66.41 7.043 7.4609 15.691 16.156 "
    "29.734 25.977-15.098-6.207-25.395-12.445-33.094-18.918-14.703 30.68-37.742 74.391-84.492 "
    "158.39 36.746-21.219 65.23-34.293 91.773-39.289-1.1406-4.8945-1.7852-10.195-1.7422-15.734"
    "l0.042969-1.1719c0.58203-23.551 12.828-41.645 27.336-40.418 14.508 1.2266 25.781 21.316 "
    "25.199 44.867-0.10938 4.4219-0.60938 8.6914-1.4805 12.641 26.258 5.1328 54.438 18.18 "
    "90.684 39.105-7.1484-13.156-13.527-25.016-19.621-36.316-9.5938-7.4336-19.605-17.117-"
    "40.023-27.594 14.035 3.6406 24.082 7.8516 31.914 12.555-61.941-115.32-66.957-130.66-"
    "88.199-180.5z"
)


def svg_polygon(d, seg=10):
    """Flatten an SVG path made of M/L/H/V/C/Z commands into one point list."""
    toks = re.findall(r"[MmLlHhVvCcZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    pts, i, cmd = [], 0, "M"
    cur = start = (0.0, 0.0)

    def nums(k):
        nonlocal i
        vals = [float(t) for t in toks[i:i + k]]
        i += k
        return vals

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                cur = start
                continue
        rel = cmd.islower()
        ox, oy = cur if rel else (0.0, 0.0)
        c = cmd.upper()
        if c in "ML":
            x, y = nums(2)
            cur = (ox + x, oy + y)
            if c == "M":
                start = cur
                cmd = "l" if rel else "L"
            pts.append(cur)
        elif c == "H":
            cur = ((ox if rel else 0.0) + nums(1)[0], cur[1])
            pts.append(cur)
        elif c == "V":
            cur = (cur[0], (oy if rel else 0.0) + nums(1)[0])
            pts.append(cur)
        elif c == "C":
            x1, y1, x2, y2, x, y = nums(6)
            p0, p1, p2, p3 = cur, (ox + x1, oy + y1), (ox + x2, oy + y2), (ox + x, oy + y)
            for s in range(1, seg + 1):
                t = s / seg
                a, b2, c2, e = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
                pts.append((a * p0[0] + b2 * p1[0] + c2 * p2[0] + e * p3[0],
                            a * p0[1] + b2 * p1[1] + c2 * p2[1] + e * p3[1]))
            cur = p3
        else:
            raise ValueError(f"unsupported path command {cmd}")
    return pts


def arch_polygon():
    """Arch logo outline: counter-clockwise, y up, centred, height 2."""
    import numpy as np
    p = np.array(svg_polygon(ARCH_PATH))
    keep = np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-6]
    p = p[keep]
    if np.linalg.norm(p[0] - p[-1]) < 1e-6:
        p = p[:-1]
    p[:, 1] = -p[:, 1]
    lo, hi = p.min(0), p.max(0)
    p = (p - (lo + hi) / 2) / ((hi[1] - lo[1]) / 2)
    area = 0.5 * np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])
    return p if area > 0 else p[::-1]


def _rot(theta, tilt):
    import numpy as np
    cy, sy_ = math.cos(theta), math.sin(theta)
    ct, st = math.cos(tilt), math.sin(tilt)
    ry = np.array([[cy, 0, sy_], [0, 1, 0], [-sy_, 0, cy]])
    rx = np.array([[1, 0, 0], [0, ct, -st], [0, st, ct]])
    return rx @ ry


def _emblem_frames(H, W, pal, poses, cam_d=6.5, depth=0.15):
    """The Arch logo as a solid extruded emblem, one frame per pose (rotation,
    offset of its centre from the camera, key light position). Face and walls
    take two palette accents, a key light glints across the face and a rim
    light catches the edges. cam_d sets the field of view: at that distance
    the logo, facing you, fills most of the height."""
    import numpy as np
    from PIL import Image, ImageDraw
    primary, secondary = accents(pal)
    dark, light = pal[0], pal[15]
    lut_face = gradient([mix(dark, primary, 0.35), primary, mix(primary, light, 0.6), light])
    lut_wall = gradient([mix(dark, secondary, 0.35), secondary, mix(secondary, light, 0.6), light])

    poly = arch_polygon()
    n = len(poly)
    front = np.c_[poly, np.full(n, depth)]
    back = np.c_[poly, np.full(n, -depth)]
    nxt = np.roll(np.arange(n), -1)
    quads = np.stack([front, front[nxt], back[nxt], back], 1)          # (n, 4, 3)
    edge = poly[nxt] - poly
    wall_n = np.c_[edge[:, 1], -edge[:, 0], np.zeros(n)]
    wall_n /= np.linalg.norm(wall_n, axis=1)[:, None]

    sx, sy = 4, 9
    iw, ih = W * sx, H * sy
    ay = 1.2 / cam_d
    ax = ay * W / (H * CELL_ASPECT)
    px = ((np.arange(iw) + 0.5) / iw * 2 - 1) * ax
    py = (1 - (np.arange(ih) + 0.5) / ih * 2) * ay
    PX, PY = np.meshgrid(px, py)
    rays = np.stack([PX, PY, -np.ones_like(PX)], -1)                  # camera at origin

    def project(p):
        z = -p[..., 2]
        return np.stack([(p[..., 0] / z / ax + 1) / 2 * iw, (1 - p[..., 1] / z / ay) / 2 * ih], -1)

    def unit(v):
        return v / np.linalg.norm(v, axis=-1, keepdims=True)

    fill_dir = unit(np.array([0.62, -0.25, 0.74]))
    ramp = " .-:=+osyhdmN"
    frames = []
    for R, off, key_pos in poses:
        q = quads @ R.T + off
        wn = wall_n @ R.T
        cap_n = R @ np.array([0.0, 0.0, 1.0])
        caps = [(front @ R.T + off, cap_n), (back @ R.T + off, -cap_n)]

        # painter's algorithm: walls facing us, far to near, then the one cap
        # that faces us (it is never behind anything it overlaps)
        centre = q.mean(1)
        vis = np.sum(wn * -centre, 1) > 0
        order = np.nonzero(vis)[0][np.argsort(centre[vis, 2])]
        planes_n, planes_p, mats = [np.zeros(3)], [np.zeros(3)], [0]   # 0 = empty
        img = Image.new("I", (iw, ih), 0)
        dr = ImageDraw.Draw(img)
        for k in order:
            planes_n.append(wn[k]); planes_p.append(q[k, 0]); mats.append(1)
            dr.polygon([tuple(pt) for pt in project(q[k])], fill=len(mats) - 1)
        for verts, cn in caps:
            if np.dot(cn, -verts.mean(0)) > 0:
                planes_n.append(cn); planes_p.append(verts[0]); mats.append(0)
                dr.polygon([tuple(pt) for pt in project(verts)], fill=len(mats) - 1)
        fid = np.asarray(img, dtype=np.int32)
        mask = fid > 0
        planes_n, planes_p, mats = np.array(planes_n), np.array(planes_p), np.array(mats)

        # light only the covered pixels: intersect each ray with its face's plane
        k = fid[mask]
        nrm = planes_n[k]
        ray = rays[mask]
        hit = ray * (np.sum(nrm * planes_p[k], 1) / np.sum(nrm * ray, 1))[:, None]
        view = unit(-hit)
        lk = unit(key_pos - hit)
        diff = np.clip(np.sum(nrm * lk, 1), 0, None)
        spec = np.clip(np.sum(nrm * unit(lk + view), 1), 0, None) ** 36
        fill = np.clip(nrm @ fill_dir, 0, None)
        rim = (1 - np.abs(np.sum(nrm * view, 1))) ** 2
        lit = np.clip(0.08 + 0.62 * diff + 0.16 * fill + 0.55 * spec + 0.5 * rim, 0, 1)
        li = (lit * (len(lut_face) - 1)).astype(int)

        value = np.zeros((ih, iw))
        value[mask] = lit
        rgb = np.zeros((ih, iw, 3), np.uint8)
        rgb[mask] = np.where((mats[k] == 0)[:, None], lut_face[li], lut_wall[li])
        cov, val, col, cx, cy = downsample(mask, value, rgb, H, W, sy, sx)
        frames.append((cell_chars(cov, val, cx, cy, ramp), col))
    return frames


def render_arch(H, pal, nframes=140):
    """The Arch emblem rests facing you, then makes one full turn in perspective."""
    import numpy as np
    cam_d = 6.5
    poses = []
    for fi in range(nframes):
        t = fi / nframes
        theta = 2 * math.pi * (t - math.sin(2 * math.pi * t) / (2 * math.pi))
        tilt = 0.06 + 0.05 * math.sin(2 * math.pi * t)
        poses.append((_rot(theta, tilt), np.array([0.0, 0.0, -cam_d]),
                      np.array([-2.4 + 1.2 * math.cos(2 * math.pi * t), 2.6, -cam_d + 3.6])))
    return _emblem_frames(H, round(H * CELL_ASPECT * 1.14), pal, poses, cam_d)


def _turn(axis, a):
    """Rotation by angle a about an axis (Rodrigues)."""
    import numpy as np
    x, y, z = np.asarray(axis, float) / np.linalg.norm(axis)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * k @ k


def _tumble(t):
    """Rotation and drift at loop time t (0..1) of something tumbling freely
    through space, like a thrown object: it spins about a tilted axis of its
    own while that axis swings around and nods, so all three axes keep turning
    at once, at an even pace (6-7 degrees a frame over 260 frames). It drifts
    slowly in x, y and z as it goes. Every motion completes whole cycles over
    the loop, so it repeats seamlessly."""
    import numpy as np
    tau = 2 * math.pi
    nod = _turn((1, 0, 0.3), 0.5 + 0.3 * math.sin(2 * tau * t)) @ _turn((0, 0, 1), 0.25 * math.sin(3 * tau * t + 1))
    R = _turn((-0.3, 1.0, 0.25), tau * t) @ nod @ _turn((0.35, 0.85, 0.4), 4 * tau * t)
    off = np.array([0.15 * math.sin(tau * t + 0.7), 0.08 * math.sin(2 * tau * t), 0.6 * math.sin(tau * t + 2.1)])
    return R, off


def _fit_distance(points, ax, ay):
    """How far back an object must sit for all its points (camera space,
    centred on it) to project inside the frame."""
    import numpy as np
    return max(np.max(points[:, 2] + np.abs(points[:, 0]) / (0.95 * ax)),
               np.max(points[:, 2] + np.abs(points[:, 1]) / (0.95 * ay)))


def render_arch3d(H, pal, nframes=260):
    """The Arch emblem tumbling freely through space (see _tumble)."""
    import numpy as np
    W = round(H * CELL_ASPECT * 1.14)
    cam_d, depth = 6.5, 0.15
    tau = 2 * math.pi
    ay = 1.2 / cam_d
    ax = ay * W / (H * CELL_ASPECT)
    poly = arch_polygon()
    verts = np.r_[np.c_[poly, np.full(len(poly), depth)], np.c_[poly, np.full(len(poly), -depth)]]
    motion = [_tumble(fi / nframes) for fi in range(nframes)]
    # one distance, so only the drift moves it in z
    back = np.array([0.0, 0.0, max(_fit_distance(verts @ R.T + off, ax, ay) for R, off in motion)])
    poses = []
    for fi, (R, off) in enumerate(motion):
        centre = off - back
        poses.append((R, centre, centre + [-2.4 + 1.2 * math.cos(tau * fi / nframes), 2.6, 3.6]))
    return _emblem_frames(H, W, pal, poses, cam_d, depth)


def render_rose(H, pal, nframes=320):
    """A single rose in a glass bud vase. The rose (the parametric rose
    surface of math art) turns slowly and breathes, its petals opening and
    closing a little. Once a loop a petal comes loose, flutters down to the
    table and fades. Bubbles rise through the water past the stem, which
    bends where it enters the water, and a caustic shimmers on the table."""
    import numpy as np
    W = round(H * 1.75)
    tau = 2 * math.pi
    dark, light = pal[0], pal[15]

    def pick(h0):  # the most vivid palette colour near a hue
        return max(pal[1:7], key=lambda c: _hsv(c)[1] * _hsv(c)[2] * (1 - 3 * min(abs(_hsv(c)[0] - h0), 1 - abs(_hsv(c)[0] - h0))))

    bloom = pick(0.6)                               # the bluest: a blue rose when the wallpaper has one
    leaf = mix(pick(0.33), dark, 0.3)
    glass = mix(light, bloom, 0.15)
    lut_rose = gradient([mix(dark, bloom, 0.25), bloom, mix(bloom, light, 0.55), light]).astype(float)
    lut_leaf = gradient([mix(dark, leaf, 0.3), leaf, mix(leaf, light, 0.4)]).astype(float)

    # the rose: its surface, sampled on a (petal width x spiral) grid
    xs, ts = np.meshgrid(np.linspace(0, 1, 30), np.linspace(4 * math.pi, 24 * math.pi, 1800))

    def rose(open_):
        p = (math.pi / 2) * np.exp(-ts / (8 * math.pi)) * open_
        u = 1 - (1 - np.mod(3.6 * ts, 2 * math.pi) / math.pi) ** 4 / 2 + np.sin(15 * ts) / 150
        y = 2 * (xs ** 2 - xs) ** 2 * np.sin(p)
        r = u * (xs * np.sin(p) + y * np.cos(p))
        h = u * (xs * np.cos(p) - y * np.sin(p))
        P = np.stack([r * np.cos(ts), h, r * np.sin(ts)], -1)            # y up
        N = np.cross(np.gradient(P, axis=0), np.gradient(P, axis=1))
        N /= np.linalg.norm(N, axis=-1, keepdims=True) + 1e-12
        return P.reshape(-1, 3), N.reshape(-1, 3), xs.reshape(-1)

    def tipped(a):
        c, s_ = math.cos(a), math.sin(a)
        return np.array([[1, 0, 0], [0, c, -s_], [0, s_, c]])

    def spun(a):
        c, s_ = math.cos(a), math.sin(a)
        return np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]])

    # layout, in cells: the head on top, a little stem with a leaf, the vase
    sx, sy = 4, 8
    head_rows = 0.38 * H
    lip, base = 0.5 * H, H - 1.5                    # the vase's rim and foot rows
    q0 = rose(1.0)[0] @ tipped(0.66).T
    S = head_rows * sy / (q0[:, 1].max() - q0[:, 1].min())           # px per unit
    top = q0[:, 1].max()
    vc = W * 0.42                                   # the vase's axis
    stem_top = (top - 0.0) * S / sy                 # the rose's base, in rows
    ry = lambda rad: rad * 0.22                     # ellipses: seen from a little above

    vv = np.linspace(0, 1, 200)
    prof = np.interp(vv, [0, 0.08, 0.22, 0.38, 0.62, 0.82, 0.95, 1.0],
                     [0.34, 0.28, 0.19, 0.21, 0.43, 0.45, 0.36, 0.28])
    prof = np.convolve(np.r_[[prof[0]] * 6, prof, [prof[-1]] * 6], np.ones(13) / 13, "valid")
    k_r = (base - lip) * 0.95                       # profile units -> rows
    vrow = lip + vv * (base - lip)
    rad = prof * k_r                                # radius, in rows
    water = 0.42                                    # the water line, as a fraction down the vase
    iw_ = int(water * 199)
    a_ = np.linspace(0, tau, 160, endpoint=False)

    def ellipse(row, radius):
        return row + ry(radius) * np.sin(a_), vc + radius * CELL_ASPECT * np.cos(a_), np.sin(a_) > 0

    stem_s = np.linspace(0, 1, 80)
    stem_r = stem_top + (base - 0.4 - stem_top) * stem_s
    stem_c = vc + 0.6 * np.sin(math.pi * stem_s) - 0.3 * stem_s
    under = stem_r > vrow[iw_]
    stem_c = np.where(under, stem_c + 0.7, stem_c)  # bent by the water

    LY, LX = (np.mgrid[0:H * sy, 0:W * sx] + 0.5) / [[[sy]], [[sx]]]   # subpixel centres, in cells
    rng = np.random.default_rng(7)
    bubbles = [(rng.uniform(0, 1), rng.uniform(-1.2, 1.2), rng.uniform(0.25, 0.4)) for _ in range(3)]
    key = np.array([-0.4, 0.6, 0.7]) / np.linalg.norm([-0.4, 0.6, 0.7])
    ramp = " .:-=+*#%@"
    frames = []
    for fi in range(nframes):
        t = fi / nframes
        chs = np.full((H, W), " ")
        rgb = np.zeros((H, W, 3))
        lay = np.zeros((H, W), int)

        def put(r, c, ch, colour, layer):
            r, c = int(math.floor(r)), int(math.floor(c))
            if 0 <= r < H and 0 <= c < W and layer >= lay[r, c]:
                chs[r, c], rgb[r, c], lay[r, c] = ch, colour, layer

        def curve(rows, cols, colour, layer, keep=None):
            for r, c, ch, _, i in _curve_cells(rows, cols):
                if keep is None or keep[i]:
                    put(r, c, ch, colour, layer)

        # the vase: back of the rim and water first, then the stem seen
        # through the glass, then the glass's front edges and highlights
        for row, radius, front_col, back_col, layer_b, layer_f in (
                (lip, rad[0], glass, mix(dark, glass, 0.45), 1, 5),
                (vrow[iw_], rad[iw_] * 0.97, mix(dark, glass, 0.6), mix(dark, glass, 0.35), 1, 3)):
            r_, c_, front = ellipse(row, radius)
            curve(r_, c_, back_col, layer_b, ~front)
            curve(r_, c_, front_col, layer_f, front)
        r_, c_, front = ellipse(base, rad[-1])
        curve(r_, c_, mix(dark, glass, 0.7), 4, front)
        curve(vrow, vc - rad * CELL_ASPECT, glass, 4)
        curve(vrow, vc + rad * CELL_ASPECT, mix(dark, glass, 0.6), 4)
        hl = (vv > 0.45) & (vv < 0.86)
        curve(vrow[hl], vc - 0.55 * rad[hl] * CELL_ASPECT, mix(glass, light, 0.6), 4)
        hl = (vv > 0.55) & (vv < 0.74)
        curve(vrow[hl], vc + 0.62 * rad[hl] * CELL_ASPECT, mix(dark, glass, 0.55), 4)
        inside = stem_r > lip
        curve(stem_r[inside & ~under], stem_c[inside & ~under], mix(dark, leaf, 0.75), 2)
        curve(stem_r[under], stem_c[under], mix(mix(dark, leaf, 0.6), glass, 0.3), 2)
        for ph, dx, sp in bubbles:   # rising through the water
            u = (t / sp * 2 + ph) % 1.0
            r = base - 0.6 - u * (base - 0.6 - vrow[iw_])
            put(r, vc + dx + 0.3 * math.sin(tau * 3 * u), "o" if u < 0.6 else ".", mix(dark, glass, 0.8), 5)
        # the table: a soft shadow and the light the water throws onto it
        for dc in range(-4, 5):
            put(H - 1, vc + dc - 1, "_" if abs(dc) < 3 else ".", mix(dark, glass, 0.22), 1)
        for j in range(4):
            sh = 0.5 + 0.5 * math.sin(tau * 4 * t + j * 1.9)
            if sh > 0.35:
                put(H - 1, vc + 4.5 + j, "~" if sh > 0.75 else ".", mix(mix(dark, glass, 0.4), bloom, 0.3 + 0.4 * sh), 6)

        # the stem above the rim, and its leaf, swaying a little
        out = ~inside
        curve(stem_r[out], stem_c[out], mix(dark, leaf, 0.9), 7)
        # a pointed oval off the stem, lit on top, with a dark midrib
        ang = -0.5 + 0.08 * math.sin(tau * t)
        ar, ac = stem_top + 0.5 * (lip - stem_top), vc + 0.6
        vx, vy = (LX - ac) / CELL_ASPECT, LY - ar                       # in rows, undistorted
        lu = vx * math.cos(ang) + vy * math.sin(ang)
        lw = -vx * math.sin(ang) + vy * math.cos(ang)
        lm = (lu > 0) & (lu < 2.7) & (np.abs(lw) < 0.6 * np.sin(math.pi * np.clip(lu / 2.7, 0, 1)) ** 0.85)
        lv = np.where(lw < 0, 0.8, 0.45) - np.where(np.abs(lw) < 0.07, 0.3, 0)
        cov, v, c_rgb, cx, cy = downsample(lm, lv, _lut(lut_leaf, lv).astype(np.uint8), H, W, sy, sx)
        lf = cell_chars(cov, v, cx, cy, ramp) != " "
        chs = np.where(lf & (lay <= 7), cell_chars(cov, v, cx, cy, ramp), chs)
        rgb = np.where((lf & (lay <= 7))[..., None], c_rgb, rgb)
        lay = np.where(lf, np.maximum(lay, 7), lay)

        # the rose, breathing and turning
        P, N, X = rose(1 + 0.06 * math.sin(2 * tau * t))
        R = tipped(0.66 + 0.03 * math.sin(tau * t)) @ spun(tau * t)
        q, n = P @ R.T, N @ R.T
        n = np.where((n[:, 2] < 0)[:, None], -n, n)                     # petals have two sides
        px = (q[:, 0] * S + vc * sx).astype(int)
        py = ((top - q[:, 1]) * S).astype(int)
        ok = (px >= 0) & (px < W * sx) & (py >= 0) & (py < H * sy)
        order = np.argsort(q[ok, 2])                                     # far first; the near win
        ii, jj = py[ok][order], px[ok][order]
        nn, xx, zz = n[ok][order], X[ok][order], q[ok, 2][order]
        lum = np.clip(0.12 + 0.7 * np.clip(nn @ key, 0, None) + 0.3 * (1 - nn[:, 2]) ** 2 + 0.15 * xx, 0, 1)
        mask = np.zeros((H * sy, W * sx), bool)
        val = np.zeros(mask.shape)
        zb = np.full(mask.shape, -9.0)
        mask[ii, jj], val[ii, jj], zb[ii, jj] = True, lum, zz
        # a dark line wherever one petal lies in front of another
        dz = np.zeros(mask.shape)
        dz[:-1] = np.maximum(dz[:-1], np.abs(np.diff(zb, axis=0)))
        dz[:, :-1] = np.maximum(dz[:, :-1], np.abs(np.diff(zb, axis=1)))
        val = np.where(mask & (dz > 0.07) & (dz < 5), val * 0.4, val)
        col = _lut(lut_rose, val).astype(np.uint8)
        cov, v, c_rgb, cx, cy = downsample(mask, val, col, H, W, sy, sx)
        head = cell_chars(cov, v, cx, cy, ramp)
        on = head != " "
        chs = np.where(on, head, chs)
        rgb = np.where(on[..., None], c_rgb, rgb)
        lay = np.where(on, 8, lay)

        # a petal comes loose, flutters down to the table and fades
        t0, t1, t2 = 0.3, 0.6, 0.94
        if t0 <= t < t2:
            u = min((t - t0) / (t1 - t0), 1.0)
            r = 0.8 * head_rows + (H - 1 - 0.8 * head_rows) * u ** 1.3
            c = vc + 3.5 + 3.0 * u + 1.4 * math.sin(tau * 2.2 * u) * (1 - u)
            fade = 1 - max(0.0, (t - 0.82) / (t2 - 0.82))
            g = "~" if u >= 1 else "~-`,"[(fi // 3) % 4]
            put(r, c, g, tuple(_lut(lut_rose, 0.25 + 0.4 * fade)), 9)
        frames.append((chs, np.clip(rgb, 0, 255).astype(np.uint8)))
    return frames


# ── shared: sci-fi bits ───────────────────────────────────────────────────────

DATA_GLYPHS = "01<>/\\|#%&$@{}[]=+*:;"


def dir_chars(dx, dy):
    """Line characters for a direction given in cells (dx columns right, dy
    rows down), judged at the glyphs' real aspect."""
    import numpy as np
    ang = np.degrees(np.arctan2(np.asarray(dy, float) * CELL_ASPECT, dx)) % 180
    return np.select([ang < 25, ang < 78, ang <= 102, ang < 155], ["-", "\\", "|", "/"], "-")


class Canvas:
    """Cells that keep the brightest thing drawn into them."""

    def __init__(self, H, W):
        import numpy as np
        self.H, self.W = H, W
        self.val = np.zeros((H, W))
        self.ch = np.full((H, W), " ")
        self.rgb = np.zeros((H, W, 3))

    def put(self, row, col, ch, val, rgb):
        import numpy as np
        r = np.floor(np.atleast_1d(np.asarray(row, float))).astype(int)
        c = np.floor(np.atleast_1d(np.asarray(col, float))).astype(int)
        n = r.size
        ch = np.broadcast_to(np.asarray(ch), (n,))
        val = np.broadcast_to(np.asarray(val, float), (n,))
        rgb = np.broadcast_to(np.asarray(rgb, float), (n, 3))
        ok = (r >= 0) & (r < self.H) & (c >= 0) & (c < self.W)
        order = np.argsort(np.where(ok, val, -1), kind="stable")[np.count_nonzero(~ok):]
        r, c, ch, val, rgb = r[order], c[order], ch[order], val[order], rgb[order]
        win = val > self.val[r, c]
        r, c = r[win], c[win]
        self.val[r, c], self.ch[r, c], self.rgb[r, c] = val[win], ch[win], rgb[win]

    def line(self, rows, cols, val, rgb):
        """A polyline through the given points, one glyph per sample."""
        import numpy as np
        rows, cols = np.asarray(rows, float), np.asarray(cols, float)
        self.put(rows, cols, dir_chars(np.gradient(cols), np.gradient(rows)), val, rgb)


def glitch(chars, rgb, rng, bands=3, shift=3, sprinkle=0.3, colour=None):
    """Tear a few bands of rows sideways and corrupt some of their glyphs."""
    import numpy as np
    H, W = chars.shape
    chars, rgb = chars.copy(), rgb.copy()
    glyphs = np.array(list(DATA_GLYPHS))
    for _ in range(bands):
        r0, h = int(rng.integers(0, H)), int(rng.integers(1, 3))
        d = int(rng.choice([-1, 1]) * rng.integers(1, shift + 1))
        sl = slice(r0, min(H, r0 + h))
        chars[sl] = np.roll(chars[sl], d, axis=1)
        rgb[sl] = np.roll(rgb[sl], d, axis=1)
        sub, sub_rgb = chars[sl], rgb[sl]
        hit = (sub != " ") & (rng.random(sub.shape) < sprinkle)
        sub[hit] = rng.choice(glyphs, int(hit.sum()))
        if colour is not None:
            sub_rgb[hit] = colour
    return chars, rgb


def _lut(lut, v):
    import numpy as np
    return lut[np.clip((np.asarray(v) * (len(lut) - 1)).astype(int), 0, len(lut) - 1)]


# ── scene: Tux hologram ───────────────────────────────────────────────────────

def render_tux(H, pal, nframes=200):
    """Tux as a hologram over a projector pad: a scan beam builds him from the
    feet up, he turns once with scanlines rolling over him and a couple of
    signal glitches, then breaks up into binary and the beam builds him
    again. The penguin is ray-traced from ellipsoids (body, head, flippers,
    beak, feet) with his white belly, eyes and pupils painted on."""
    import numpy as np
    W = round(H * CELL_ASPECT * 1.05)
    primary, secondary = accents(pal)
    dark, dim, light = pal[0], pal[8], pal[15]
    lut_fur = gradient([mix(dark, primary, 0.3), primary, mix(primary, light, 0.5), light]).astype(float)
    lut_gold = gradient([mix(dark, secondary, 0.3), secondary, mix(secondary, light, 0.5), light]).astype(float)
    tau = 2 * math.pi
    rng = np.random.default_rng(1991)

    def rz(a):
        c, s_ = math.cos(a), math.sin(a)
        return np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1.0]])

    eye = np.eye(3)
    # centre, radii, orientation (local -> model), material: 0 fur, 1 gold
    parts = [
        ((0, -0.22, 0), (0.64, 0.8, 0.56), eye, 0),
        ((0, 0.56, 0.03), (0.42, 0.41, 0.38), eye, 0),
        ((0, 0.44, 0.37), (0.2, 0.08, 0.18), eye, 1),
        ((-0.27, -1.0, 0.16), (0.27, 0.085, 0.3), eye, 1),
        ((0.27, -1.0, 0.16), (0.27, 0.085, 0.3), eye, 1),
        ((-0.63, -0.2, -0.02), (0.15, 0.52, 0.24), rz(-0.38), 0),
        ((0.63, -0.2, -0.02), (0.15, 0.52, 0.24), rz(0.38), 0),
    ]
    parts = [(np.array(c, float), np.array(r, float), rot, m) for c, r, rot, m in parts]

    sx, sy = 3, 6
    iw, ih = W * sx, H * sy
    y_top, y_bot = 1.1, -1.5                       # world height at the top / bottom row
    unit = (y_top - y_bot) / H                     # world units per row
    PX, PY = np.meshgrid(((np.arange(iw) + 0.5) / sx - W / 2) * unit / CELL_ASPECT,
                         y_top - (np.arange(ih) + 0.5) / sy * unit)
    origin = np.stack([PX, PY, np.full_like(PX, 5.0)], -1).reshape(-1, 3)
    d_cam = np.array([0, 0, -1.0])
    lgt = np.array([-0.45, 0.55, 0.7]) / np.linalg.norm([-0.45, 0.55, 0.7])
    half = (lgt + [0, 0, 1]) / np.linalg.norm(lgt + [0, 0, 1])
    ramp = " .:-=+*#%@"
    glyphs = np.array(list("01"))
    feet_row = (y_top + 1.09) / unit

    def rot_model(theta, tilt):
        c, s_ = math.cos(theta), math.sin(theta)
        ct, st = math.cos(tilt), math.sin(tilt)
        return np.array([[1, 0, 0], [0, ct, -st], [0, st, ct]]) @ np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]])

    frames = []
    for fi in range(nframes):
        t = fi / nframes
        build = t < 0.12
        dissolve = t >= 0.9
        u = min(max((t - 0.12) / 0.78, 0.0), 1.0)
        theta = tau * (u - math.sin(tau * u) / tau)
        R = rot_model(theta, 0.12)
        o_m, d_m = origin @ R, R.T @ d_cam

        best_t = np.full(len(o_m), np.inf)
        best_k = np.full(len(o_m), -1)
        for k, (c, r, rot, _) in enumerate(parts):
            ol = (o_m - c) @ rot / r
            dl = (rot.T @ d_m) / r
            a, b = dl @ dl, 2 * ol @ dl
            disc = b * b - 4 * a * (np.sum(ol * ol, 1) - 1)
            tt = np.where(disc >= 0, (-b - np.sqrt(np.maximum(disc, 0))) / (2 * a), np.inf)
            closer = tt < best_t
            best_t, best_k = np.where(closer, tt, best_t), np.where(closer, k, best_k)
        hit = best_k >= 0
        p = o_m[hit] + best_t[hit, None] * d_m
        kk = best_k[hit]
        n_m = np.zeros_like(p)
        mat = np.zeros(len(p), int)
        for k, (c, r, rot, m) in enumerate(parts):
            sel = kk == k
            n_m[sel] = (2 * ((p[sel] - c) @ rot) / r ** 2) @ rot.T
            mat[sel] = m
        n_m /= np.linalg.norm(n_m, axis=1, keepdims=True)
        # painted on: white belly and eye patches, dark pupils
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        belly = (kk == 0) & (z > 0) & ((x / 0.47) ** 2 + ((y + 0.32) / 0.62) ** 2 < 1)
        eyes = (kk == 1) & (z > 0.12) & (((np.abs(x) - 0.13) / 0.15) ** 2 + ((y - 0.6) / 0.21) ** 2 < 1)
        pupil = (kk == 1) & (z > 0.2) & (((np.abs(x) - 0.14) / 0.055) ** 2 + ((y - 0.6) / 0.085) ** 2 < 1)
        base = np.where(mat == 1, 0.95, 0.17)        # black fur stays dark
        base = np.where(belly | eyes, 1.0, base)
        base = np.where(pupil, 0.0, base)

        n_c = n_m @ R.T
        diff = np.clip(n_c @ lgt, 0, None)
        rim = (1 - np.abs(n_c[:, 2])) ** 2.2
        spec = np.clip(n_c @ half, 0, None) ** 30
        lum = np.clip(base * (0.35 + 0.65 * diff) + (0.12 + 0.25 * base) * rim + 0.35 * spec * (base > 0.3), 0, 1)
        col = np.where((mat == 1)[:, None], _lut(lut_gold, lum), _lut(lut_fur, lum))
        col = np.where((belly | eyes)[:, None], col * 0.4 + np.array(light) * 0.6, col)

        value = np.zeros(iw * ih)
        value[hit] = lum
        rgb = np.zeros((iw * ih, 3))
        rgb[hit] = col
        cov, val, cell_rgb, cx, cy = downsample(hit.reshape(ih, iw), value.reshape(ih, iw),
                                                rgb.reshape(ih, iw, 3), H, W, sy, sx)
        rows = np.arange(H)[:, None] + np.zeros((1, W))
        # a scanline rolls up over him twice per turn; the signal flickers
        band = (H - 2) - np.mod(2 * u, 1.0) * (H + 2)
        val = np.clip(val * (0.94 + 0.06 * math.sin(tau * 23 * t)) + 0.4 * np.exp(-((rows - band) / 0.7) ** 2), 0, 1)
        cell_rgb = np.clip(cell_rgb * (1 + 0.5 * np.exp(-((rows - band) / 0.7) ** 2))[..., None], 0, 255)
        chars = cell_chars(cov, val, cx, cy, ramp)
        figure = cov >= 0.08
        frng = np.random.default_rng(fi * 7919 + 1)

        if build:  # the beam builds him from the feet up
            cut = (feet_row + 1) - (t / 0.12) * (feet_row + 2)
            hidden = figure & (rows < np.floor(cut))
            data = hidden & (frng.random((H, W)) < 0.2)
            chars = np.where(hidden, np.where(data, frng.choice(glyphs, (H, W)), " "), chars)
            cell_rgb = np.where(data[..., None], _lut(lut_gold, 0.45), cell_rgb)
            r_ = int(np.floor(cut))
            if 0 <= r_ < H:
                cols_ = np.nonzero(figure[max(r_, 0)] | figure[min(r_ + 1, H - 1)])[0]
                if cols_.size:
                    sl = slice(max(cols_[0] - 1, 0), min(cols_[-1] + 2, W))
                    chars[r_, sl] = "="
                    cell_rgb[r_, sl] = light
        if dissolve:  # breaks up into binary
            k = (t - 0.9) / 0.1
            roll = frng.random((H, W))
            to_data = figure & (roll < 0.25 + k)
            chars = np.where(to_data, frng.choice(glyphs, (H, W)), chars)
            chars = np.where(figure & (roll < k * k), " ", chars)
            cell_rgb = np.where(to_data[..., None], _lut(lut_gold, 0.7 - 0.4 * k), cell_rgb)

        # projector pad, and the beam rising from it behind him
        cv = Canvas(H, W)
        a = np.linspace(0, tau, 160, endpoint=False)
        for rx, ry, v0 in ((W * 0.24, 0.7, 0.85), (W * 0.16, 0.42, 0.45)):
            rr, cc = (H - 1.4) + ry * np.sin(a), W / 2 + rx * np.cos(a)
            front = np.sin(a) > 0
            cv.line(rr, cc, np.where(front, v0, v0 * 0.55), _lut(lut_gold, np.where(front, v0, v0 * 0.55)))
        beam_rows = np.arange(1, H - 2)
        for r_ in beam_rows:
            w_ = W * 0.15 + (H - 2 - r_) * 0.45
            cs = np.arange(int(W / 2 - w_), int(W / 2 + w_) + 1)
            pick = frng.random(cs.size) < 0.07
            cv.put(np.full(pick.sum(), r_), cs[pick], ".", 0.2, _lut(lut_fur, 0.3))
        empty = chars == " "
        pad = cv.val > 0
        chars = np.where(empty & pad, cv.ch, chars)
        cell_rgb = np.where((empty & pad)[..., None], cv.rgb, cell_rgb)

        if 0.3 <= u < 0.315 or 0.66 <= u < 0.675 or dissolve:
            chars, cell_rgb = glitch(chars, cell_rgb, frng, bands=3 if not dissolve else 5,
                                     colour=np.array(light, float))
        frames.append((chars, np.clip(cell_rgb, 0, 255).astype(np.uint8)))
    return frames


# ── scene: darknet globe ──────────────────────────────────────────────────────

def render_darknet(H, pal, nframes=240):
    """A holographic globe of dotted continents under a lat/long grid, turning
    once per loop. Glowing arcs link the nodes, data packets race along them,
    a satellite circles, and target brackets lock onto the breached node
    whenever it swings round to face you."""
    import numpy as np
    W = round(H * 2.5)
    primary, secondary = accents(pal)
    dark, dim, light = pal[0], pal[8], pal[15]
    lut_p = gradient([mix(dark, primary, 0.25), primary, mix(primary, light, 0.5), light]).astype(float)
    lut_s = gradient([mix(dark, secondary, 0.25), secondary, mix(secondary, light, 0.5), light]).astype(float)
    tau = 2 * math.pi
    rng = np.random.default_rng(1337)
    rad = (H - 2.4) / 2                            # globe radius in rows
    c_row, c_col = H / 2, W / 2

    def proj(q):
        return c_row - q[..., 1] * rad, c_col + q[..., 0] * rad * CELL_ASPECT

    # continents: points spread evenly over the sphere, kept where a smooth
    # random field is high
    n = 2600
    k = np.arange(n) + 0.5
    phi, th = np.arccos(1 - 2 * k / n), math.pi * (1 + 5 ** 0.5) * k
    pts = np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)
    field = sum(rng.uniform(0.5, 1) * np.sin(pts @ rng.normal(0, 2.6, 3) + rng.uniform(0, tau)) for _ in range(7))
    land = pts[field > np.quantile(field, 0.64)]
    nodes = land[rng.choice(len(land), 11, replace=False)]
    links = [(0, 1), (0, 2), (0, 3), (0, 4), (1, 5), (2, 6), (3, 7), (5, 8), (6, 9), (7, 10), (4, 9)]
    speeds = rng.integers(1, 3, len(links))
    starts = rng.uniform(0, 1, len(links))

    def arc(a, b, m=90):
        om = math.acos(np.clip(a @ b, -1, 1))
        s_ = np.linspace(0, 1, m)[:, None]
        q = (np.sin((1 - s_) * om) * a + np.sin(s_ * om) * b) / math.sin(om)
        return q * (1 + (0.05 + 0.18 * om / math.pi) * np.sin(math.pi * s_))

    arcs = [arc(nodes[i], nodes[j]) for i, j in links]
    grid = []
    lin = np.linspace(0, tau, 220)
    for lat in np.radians([-35, 0, 35]):
        grid.append(np.stack([np.cos(lat) * np.cos(lin), np.full_like(lin, np.sin(lat)), np.cos(lat) * np.sin(lin)], 1))
    for lon in np.radians(np.arange(0, 180, 45)):
        grid.append(np.stack([np.cos(lin) * np.cos(lon), np.sin(lin), np.cos(lin) * np.sin(lon)], 1))
    tilt = 0.38
    ct, st = math.cos(tilt), math.sin(tilt)
    Rx = np.array([[1, 0, 0], [0, ct, -st], [0, st, ct]])
    orbit_a = np.linspace(0, tau, 200, endpoint=False)
    inc = 1.05
    orbit = 1.34 * np.stack([np.cos(orbit_a), np.sin(orbit_a) * math.sin(inc) * 0.35, np.sin(orbit_a) * math.cos(inc)], 1)
    ramp_land = np.array([" ", ".", ":", ":"])

    frames = []
    for fi in range(nframes):
        t = fi / nframes
        th_ = tau * t
        Ry = np.array([[math.cos(th_), 0, math.sin(th_)], [0, 1, 0], [-math.sin(th_), 0, math.cos(th_)]])
        R = Rx @ Ry
        cv = Canvas(H, W)
        frng = np.random.default_rng(fi * 104729 + 3)

        def hidden(q):  # behind the globe
            return (q[:, 2] < 0) & (q[:, 0] ** 2 + q[:, 1] ** 2 < 1)

        for g in grid:  # dotted, near side only
            q = g @ R.T
            r_, c_ = proj(q)
            keep = (q[:, 2] > 0.1) & (np.arange(len(q)) % 2 == 0)
            cv.put(r_[keep], c_[keep], ".", 0.2, _lut(lut_p, 0.35))
        q = land @ R.T
        front = q[:, 2] > 0.05
        r_, c_ = proj(q[front])
        dens = np.zeros((H, W))
        ri, ci = np.floor(r_).astype(int), np.floor(c_).astype(int)
        ok = (ri >= 0) & (ri < H) & (ci >= 0) & (ci < W)
        np.add.at(dens, (ri[ok], ci[ok]), 1)
        lr, lc = np.nonzero(dens)
        lv = 0.32 + 0.12 * np.minimum(dens[lr, lc], 3)
        cv.put(lr, lc, ramp_land[np.minimum(dens[lr, lc], 3).astype(int)], lv, _lut(lut_p, lv))
        # the rim of the globe
        r_, c_ = c_row - (rad + 0.35) * np.sin(lin), c_col + (rad + 0.35) * CELL_ASPECT * np.cos(lin)
        cv.line(r_, c_, 0.45, _lut(lut_p, 0.55))
        # satellite and its orbit
        qo = orbit @ np.array([[math.cos(0.4), -math.sin(0.4), 0], [math.sin(0.4), math.cos(0.4), 0], [0, 0, 1]]).T
        vis = ~hidden(qo)
        r_, c_ = proj(qo)
        dots = vis & (np.arange(len(qo)) % 3 == 0)
        cv.put(r_[dots], c_[dots], ".", 0.16, _lut(lut_s, 0.3))
        si = int(np.mod(2 * t, 1.0) * len(qo))
        if vis[si]:
            cv.put(r_[si], c_[si], "+", 0.95, np.array(light, float))
        # links and the packets riding them
        for li, a_ in enumerate(arcs):
            q = a_ @ R.T
            vis = ~hidden(q)
            r_, c_ = proj(q)
            v = np.where(q[:, 2] > 0, 0.36, 0.14)
            dots = vis & (np.arange(len(q)) % 2 == 0)
            cv.put(r_[dots], c_[dots], "·", v[dots], _lut(lut_s, v[dots] + 0.2))
            head = np.mod(speeds[li] * t + starts[li], 1.0)
            for j, (ch, v) in enumerate((("*", 1.0), ("+", 0.75), (".", 0.55), (".", 0.4))):
                idx = int((head - 0.025 * j) * (len(q) - 1))
                if 0 <= idx < len(q) and vis[idx]:
                    cv.put(r_[idx], c_[idx], ch, v, _lut(lut_s, v) if j else np.array(light, float))
        # nodes; the breached one gets a pulsing lock-on
        q = nodes @ R.T
        r_, c_ = proj(q)
        for i in range(len(nodes)):
            if q[i, 2] > 0.05:
                main = i == 0
                v = 0.98 if main else 0.8
                cv.put(r_[i], c_[i], "@" if main else "o", v, np.array(light, float) if main else _lut(lut_s, 0.85))
                if main and math.sin(tau * 6 * t) > -0.4:
                    for dc, ch in ((-2.5, "["), (2.5, "]")):
                        cv.put(r_[i], c_[i] + dc, ch, 0.97, _lut(lut_s, 0.95))
        chars, rgb = cv.ch, cv.rgb
        if 0.27 <= t < 0.285 or 0.71 <= t < 0.722:
            chars, rgb = glitch(chars, rgb, frng, bands=3, colour=np.array(light, float))
        frames.append((chars, np.clip(rgb, 0, 255).astype(np.uint8)))
    return frames


# ── scene: city breach ────────────────────────────────────────────────────────

def _hash(*args):
    import numpy as np
    x = sum(np.asarray(a, float) * k for a, k in zip(args, (12.9898, 78.233, 37.719, 4.581, 91.73)))
    return np.mod(np.sin(x) * 43758.5453, 1.0)


def render_breach(H, pal, nframes=320):
    """A night skyline in three parallax layers drifting past, windows
    twinkling, traffic streaking along the street. The broadcast tower in the
    middle pulses: radio rings roll across the sky and the city blacks out
    district by district, searchlights sweep the dark, then the lights come
    back building by building in the breach colour, with glitches, before
    it all resets."""
    import numpy as np
    W = round(H * 2.5)
    primary, secondary = accents(pal)
    dark, dim, light = pal[0], pal[8], pal[15]
    lut_p = gradient([mix(dark, primary, 0.3), primary, mix(primary, light, 0.55), light]).astype(float)
    lut_s = gradient([mix(dark, secondary, 0.3), secondary, mix(secondary, light, 0.55), light]).astype(float)
    tau = 2 * math.pi
    rng = np.random.default_rng(2077)
    street = H - 1                                  # traffic row
    base = H - 2                                    # bottom floor row
    tower_c = W // 2

    # layers: period (cols, also the pan per loop), height range, brightness,
    # window glyph
    layers = []
    for period, hmin, hmax, bright, glyph, wmin, wmax in ((16, 3, 7, 0.3, ".", 3, 5),
                                                          (24, 4, 10, 0.55, ":", 4, 6),
                                                          (48, 5, 14, 1.0, "#", 5, 8)):
        blds, x = [], 0
        while x < period - 3:
            w = int(rng.integers(wmin, wmax + 1))
            w = min(w, period - x)
            h = int(rng.integers(hmin, hmax + 1))
            blds.append(dict(x=x, w=w, h=h, seed=rng.uniform(0, 1000), dens=rng.uniform(0.35, 0.65),
                             mast=rng.random() < 0.25 and w >= 4))
            x += w + int(rng.integers(0, 2))
        layers.append(dict(period=period, blds=blds, bright=bright, glyph=glyph))

    stars = [(int(rng.integers(0, W)), int(rng.integers(0, H // 2)), rng.uniform(0, 1)) for _ in range(14)]
    cars = [(rng.uniform(0, 1), int(rng.integers(1, 4)) * (1 if k % 2 else -1)) for k in range(5)]

    T_OUT, T_BACK, T_RESET = 0.18, 0.5, 0.9         # blackout, restore, reset
    reach = W / 2 + 10
    frames = []
    for fi in range(nframes):
        t = fi / nframes
        frng = np.random.default_rng(fi * 2654435761 % (2 ** 32))
        chars = np.full((H, W), " ")
        rgb = np.zeros((H, W, 3))
        out_front = (t - T_OUT) / 0.14 * reach       # how far the blackout has spread
        back_front = (t - T_BACK) / 0.14 * reach     # ... and the breach lights
        resetting = t >= T_RESET

        def put(r, c, ch, col):
            if 0 <= r < H and 0 <= c < W:
                chars[r, c] = ch
                rgb[r, c] = col

        for c_, r_, ph in stars:
            if math.sin(tau * (2 * t + ph)) > -0.2:
                put(r_, c_, ".", _lut(lut_p, 0.3))
        # searchlights sweep the sky while the city is dark
        if T_OUT + 0.05 < t < T_BACK + 0.08:
            for k, (c0, sw) in enumerate(((W * 0.2, 1), (W * 0.8, -1))):
                ang = 0.5 * math.pi + sw * (0.35 + 0.3 * math.sin(tau * (3 * t + k * 0.3)))
                d = np.arange(1, 60, 0.5)
                rows, cols = base - d * math.sin(ang) / CELL_ASPECT, c0 + d * math.cos(ang)
                for r_, c_, ch in zip(rows, cols, dir_chars(np.gradient(cols), np.gradient(rows))):
                    if r_ >= 0:
                        put(int(r_), int(c_), str(ch), _lut(lut_s, 0.35))
        # the pulse: rings rolling out from the tower's top
        if T_OUT - 0.02 < t < T_OUT + 0.16:
            for k in range(2):
                rr = (t - T_OUT + 0.02) / 0.14 * reach - k * 4
                if rr > 1:
                    a = np.linspace(math.pi, tau, 90)
                    rows = 1.5 + rr * np.sin(a) / CELL_ASPECT * 0.9
                    cols = tower_c + rr * np.cos(a)
                    for r_, c_, ch in zip(rows, cols, dir_chars(np.gradient(cols), np.gradient(rows))):
                        if r_ >= 0:
                            put(int(r_), int(c_), str(ch), _lut(lut_s, 0.8 - 0.3 * k))
        # the tower: beacon, antenna, pod, lattice down to the street
        beacon = math.sin(tau * 10 * t) > 0 or (T_OUT - 0.03 < t < T_OUT + 0.03)
        put(0, tower_c, "*" if beacon else ".", np.array(light, float) if beacon else _lut(lut_s, 0.4))
        put(1, tower_c, "|", _lut(lut_p, 0.6))
        for c_, ch in zip((tower_c - 1, tower_c, tower_c + 1), "/|\\"):
            put(2, c_, ch, _lut(lut_p, 0.6))
        for c_, ch in zip(range(tower_c - 2, tower_c + 3), "[===]"):
            put(3, c_, ch, _lut(lut_s if back_front > 0 and not resetting else lut_p, 0.85))
        for r_ in range(4, base + 1):
            for c_, ch in zip((tower_c - 1, tower_c, tower_c + 1), ("|", "x" if r_ % 2 else "+", "|")):
                put(r_, c_, ch, _lut(lut_p, 0.42))

        for li, lay in enumerate(layers):
            period, bright = lay["period"], lay["bright"]
            offset = t * period                       # each layer pans one period per loop
            for b in lay["blds"]:
                for k in range(-1, W // period + 2):
                    x0 = int(math.floor(b["x"] + k * period - offset))
                    x1 = x0 + b["w"] - 1
                    if x1 < 0 or x0 >= W:
                        continue
                    top = base - b["h"]
                    dist = abs((x0 + x1) / 2 - tower_c)
                    dark_now = out_front > dist and back_front < dist and not resetting
                    breached = back_front > dist and not resetting
                    wall = _lut(lut_s if breached else lut_p, 0.32 * bright + 0.1)
                    if dark_now:
                        wall = wall * 0.5
                    lc, rc = max(x0, 0), min(x1, W - 1)
                    chars[top:base + 1, lc:rc + 1] = " "
                    for c_ in range(x0 + 1, x1):
                        put(top, c_, "_", wall)
                    for r_ in range(top + 1, base + 1):
                        put(r_, x0, "|", wall)
                        put(r_, x1, "|", wall)
                        floor = r_ - top
                        for c_ in range(x0 + 2, x1 - 1, 2):
                            h1 = _hash(b["seed"], floor, (c_ - x0) // 2, li)
                            lit = h1 < (0.75 if breached else b["dens"])
                            if _hash(h1, 3.3) < 0.08:
                                lit = math.sin(tau * (2 * t + h1 * 9)) > 0
                            near_front = abs(dist - out_front) < 2.5 or abs(dist - back_front) < 2.5
                            if near_front and not resetting:
                                lit = frng.random() < 0.5
                            if dark_now and not near_front:
                                lit = False
                            if lit:
                                lv = (0.55 + 0.4 * h1) * bright
                                put(r_, c_, lay["glyph"], _lut(lut_s if breached else lut_p, lv))
                    if b["mast"]:
                        mc = (x0 + x1) // 2
                        put(top - 1, mc, "|", wall)
                        if math.sin(tau * (4 * t + b["seed"])) > 0.3:
                            put(top - 2, mc, ".", _lut(lut_s, 0.9))

        # traffic: head- and tail-lights streaking both ways
        for c_ in range(W):
            put(street, c_, "_" if c_ % 4 else ".", _lut(lut_p, 0.2))
        for ph, sp in cars:
            pos = np.mod(ph + sp * t, 1.0) * (W + 8) - 4
            head, tail = (">", "-") if sp > 0 else ("<", "-")
            hc = int(pos)
            put(street, hc, "*", np.array(light, float))
            for j in range(1, 4):
                put(street, hc - j * np.sign(sp), tail if j < 3 else ".", _lut(lut_s, 0.8 - 0.2 * j))

        if abs(t - T_OUT) < 0.012 or abs(t - T_BACK) < 0.012 or resetting and t < T_RESET + 0.03:
            chars, rgb = glitch(chars, rgb, frng, bands=4, colour=_lut(lut_s, 0.95))
        frames.append((chars, np.clip(rgb, 0, 255).astype(np.uint8)))
    return frames


# ── scene: neural link ───────────────────────────────────────────────────────

def _octilinear(r0, c0, r1, c1, mode):
    """Cells (row, col, glyph) between two node cells, drawn the way ASCII
    graphs are: straight runs plus one-cell-per-row diagonals, with . ' `
    on the corners. mode 0: diagonal first, 1: straight first, 2: straight
    runs either side of the diagonal."""
    dr, dc = r1 - r0, c1 - c0
    sr, sc = (dr > 0) - (dr < 0), (dc > 0) - (dc < 0)
    ar, ac = abs(dr), abs(dc)
    slash = "\\" if sr == sc else "/"
    r, c, cells = r0, c0, []
    if ar == 0 or ac == 0:
        n = max(ar, ac)
        return [(r0 + k * sr, c0 + k * sc, "-" if ar == 0 else "|") for k in range(1, n)]
    if ac >= ar:
        h = ac - ar
        h1 = {0: 0, 1: h, 2: h // 2}[mode]
        for _ in range(h1):
            c += sc
            cells.append((r, c, "-"))
        if h1:  # a corner right beside the node is just part of the run
            cells[-1] = (r, c, "-" if h1 == 1 else "." if sr > 0 else "'")
        for _ in range(ar):
            r, c = r + sr, c + sc
            cells.append((r, c, slash))
        if h - h1:
            cells[-1] = (r, c, "-" if h - h1 == 1 else "." if sr < 0 else ("`" if sc > 0 else "'"))
            for _ in range(h - h1):
                c += sc
                cells.append((r, c, "-"))
    else:
        v = ar - ac
        v1 = {0: 0, 1: v, 2: v // 2}[mode]
        for _ in range(v1):
            r += sr
            cells.append((r, c, "|"))
        for _ in range(ac):
            r, c = r + sr, c + sc
            cells.append((r, c, slash))
        for _ in range(v - v1):
            r += sr
            cells.append((r, c, "|"))
    cells.pop()  # the far node
    return cells


def _crossings(a, b):
    """Integers m whose cell centre m + 0.5 lies between a and b, in travel order."""
    if b > a:
        return range(math.ceil(a - 0.5), math.ceil(b - 0.5))
    return range(math.floor(a - 0.5), math.floor(b - 0.5), -1)


def _curve_cells(rows, cols):
    """Densely sampled curve -> ordered cells with glyphs that follow it.
    Shallow stretches get one cell per column (_ . - ' by the height it
    crosses the cell at, or / \\ when it climbs), steep ones one per row."""
    out, seen = [], set()
    for i in range(len(rows) - 1):
        r0, c0, r1, c1 = rows[i], cols[i], rows[i + 1], cols[i + 1]
        dr, dc = r1 - r0, c1 - c0
        s = abs(dr) / max(abs(dc), 1e-9)
        slash = "\\" if dr * dc > 0 else "/"
        hits = []
        # near the diagonal both ways, or a run of steps either side of it
        # can slip between them and leave a gap
        if s <= 1.25:
            for m in _crossings(c0, c1):
                r = r0 + (m + 0.5 - c0) / dc * dr
                f = r - math.floor(r)
                ch = slash if s >= 0.45 else "'" if f < 0.3 else "-" if f < 0.6 else "." if f < 0.82 else "_"
                hits.append((math.floor(r), m, ch, f))
        if s > 0.8:
            hits += [(k, math.floor(c0 + (k + 0.5 - r0) / dr * dc), "|" if s >= 2.4 else slash, 0.5)
                     for k in _crossings(r0, r1)]
        for r, c, ch, f in hits:
            if (r, c) not in seen:
                seen.add((r, c))
                out.append([r, c, ch, f, i])
    # a climb that puts two slashes side by side on one row: the lower one is
    # really the foot of the step
    for a, b in zip(out, out[1:]):
        if a[0] == b[0] and a[2] in "/\\" and b[2] in "/\\":
            low = a if a[3] > b[3] else b
            low[2] = "_"
    return out


def render_neuralink(H, pal, nframes=240):
    """A neural network that boots up, wakes, syncs and goes back to sleep:
    a dot becomes a core, pathways grow out of it node by node, impulses run
    along them faster and faster, then one pulse from the core lights every
    connection and for a moment the network outlines the Arch logo. It folds
    back into the core, which pulses twice and dims to the dot it started as.
    The timeline is in frames at 20 fps (240 = 12 s)."""
    import numpy as np
    S, M = H - 1.4, 3                    # logo height in rows, side margin in columns
    W = math.ceil(S * CELL_ASPECT) + 2 * M + 1
    primary, secondary = accents(pal)
    dark, light = pal[0], pal[15]

    def table(c):
        g = gradient([mix(dark, c, 0.15), c, mix(c, light, 0.55), light])
        return [tuple(int(x) for x in row) for row in g]

    lut, lut_s = table(primary), table(secondary)

    def col(v, tab=lut):
        return tab[min(max(int(v * (len(tab) - 1) + 0.5), 0), len(tab) - 1)]

    rng = np.random.default_rng(2045)
    tau = 2 * math.pi

    def cell(x, y):  # logo units (its square box, 0..1, y down) -> (row, col), floats
        return 0.4 + y * S, M + x * S * CELL_ASPECT

    # ── layout: the Arch logo; the network's outer nodes sit on its outline ──
    outer = {
        "apex": (0.50, 0.00), "n1": (0.38, 0.29), "n2": (0.51, 0.40),   # the notch in the left side
        "lm": (0.18, 0.66), "lf": (0.00, 1.00), "li": (0.40, 0.83),     # left leg
        "top": (0.51, 0.58),                                            # top of the inner arch
        "ri": (0.61, 0.83), "rf": (1.00, 1.00), "rw": (0.74, 0.72),     # right leg and its wedge
        "rm": (0.80, 0.62), "ru": (0.64, 0.29),                         # right side
    }
    inner = {"core": (0.58, 0.48), "hu": (0.52, 0.19), "hl": (0.33, 0.56), "hr": (0.66, 0.45),
             "hll": (0.22, 0.83), "hrl": (0.74, 0.84)}
    tree = [("core", "hu"), ("hu", "apex"), ("hu", "n1"), ("hu", "ru"), ("core", "hl"),
            ("hl", "n2"), ("hl", "lm"), ("hl", "hll"), ("hll", "lf"), ("hll", "li"),
            ("core", "hr"), ("hr", "rm"), ("hr", "rw"), ("hr", "hrl"), ("hrl", "rf"),
            ("hrl", "ri"), ("core", "top")]
    # branches that grow during formation and are pruned again: (x, y), parent, frames lived
    ghosts = {"g1": ((1.05, 0.05), "hu", 12), "g2": ((-0.05, 0.40), "hl", 16),
              "g3": ((0.50, 0.97), "top", 10), "g4": ((1.06, 0.55), "hr", 14)}
    weak = [("hu", "hr"), ("hl", "hu"), ("hll", "n2")]

    # the outline, rasterised once; its nodes snap onto it
    p = arch_polygon()
    p = np.vstack([p, p[:1]])
    rows, cols = cell((p[:, 0] + 1) / 2, (1 - p[:, 1]) / 2)
    dense = [(r0 + (r1 - r0) * t, c0 + (c1 - c0) * t)
             for r0, c0, r1, c1 in zip(rows, cols, rows[1:], cols[1:])
             for t in np.arange(0, 1, 0.1 / max(abs(r1 - r0), abs(c1 - c0), 0.1))]
    loop_cells = _curve_cells(*map(np.array, zip(*dense)))
    pos, onodes = {}, []
    for name, (x, y) in outer.items():
        r, c = cell(x, y)
        j = min(range(len(loop_cells)), key=lambda j: (loop_cells[j][0] + 0.5 - r) ** 2
                + ((loop_cells[j][1] + 0.5 - c) / CELL_ASPECT) ** 2)
        pos[name] = tuple(loop_cells[j][:2])
        onodes.append((j, name))
    onodes.sort()
    for name, p in inner.items():
        pos[name] = tuple(math.floor(v) for v in cell(*p))
    for name, (p, _, _) in ghosts.items():
        pos[name] = tuple(math.floor(v) for v in cell(*p))
    logo_nodes = set(outer) | {"core"}

    curves = []
    for i, (ja, a) in enumerate(onodes):
        jb, b = onodes[(i + 1) % len(onodes)]
        span = range(ja + 1, jb if jb > ja else jb + len(loop_cells))
        curves.append(dict(a=a, b=b, cells=[loop_cells[j % len(loop_cells)][:3] for j in span]))

    # routes for the network's own connections, kept clear of nodes and of
    # each other where there is a choice
    taken = {}
    near_nodes = {(r, c + d) for r, c in pos.values() for d in (-1, 0, 1)}

    def route(a, b):
        best = None
        for mode in (0, 1, 2):
            cells = _octilinear(*pos[a], *pos[b], mode)
            score = sum(10 * ((r, c) in near_nodes) + 3 * ((r, c) in taken) for r, c, _ in cells) + 0.1 * mode
            if best is None or score < best[0]:
                best = (score, cells)
        for r, c, ch in best[1]:
            taken[(r, c)] = ch
        return best[1]

    depth = {k: rng.uniform(0.3, 1.0) for k in pos}
    depth["core"] = 1.0
    edges = []
    for a, b in tree:
        edges.append(dict(a=a, b=b, cells=route(a, b), kind="tree"))
    for g, (_, par, life) in ghosts.items():
        edges.append(dict(a=par, b=g, cells=route(par, g), kind="ghost", life=life))
    for a, b in weak:
        edges.append(dict(a=a, b=b, cells=route(a, b), kind="weak"))
    for e in edges:
        e["z"] = (depth[e["a"]] + depth[e["b"]]) / 2

    # ── timeline ──
    sc = H / 19                   # speeds in cells/frame, for the size this was tuned at
    BORN = 14                     # the dot has become the core
    ACT, GLOBAL, KILL = 78, 100, 124
    SYNC, V_SYNC, V_ZIP = 128, 2.6 * sc, 2.2 * sc
    COLLAPSE = 158
    PULSES = ((206, 0.25, 0.4), (222, 0.4, 0.55))   # frame, strength, ring speed

    children, parent_edge = {}, {}
    for i, e in enumerate(edges):
        if e["kind"] != "weak":
            children.setdefault(e["a"], []).append(i)
            parent_edge[e["b"]] = i
    t_birth = {"core": BORN}
    first = iter((18, 24, 30, 36))
    queue = ["core"]
    while queue:
        a = queue.pop(0)
        for j, i in enumerate(children.get(a, [])):
            e = edges[i]
            if a == "core":
                e["t0"], e["v"] = next(first), 0.6 * sc
            elif e["kind"] == "ghost":
                e["t0"], e["v"] = t_birth[a] + 1 + int(rng.integers(0, 4)), 1.1 * sc
            else:
                e["t0"], e["v"] = t_birth[a] + 3 + 4 * j + int(rng.integers(0, 3)), 1.1 * sc
            t_birth[e["b"]] = e["t0"] + (len(e["cells"]) + 1) / e["v"]
            if e["kind"] == "ghost":
                e["die"] = t_birth[e["b"]] + e["life"]
            queue.append(e["b"])
    for q, e in enumerate(x for x in edges if x["kind"] == "weak"):
        e["t0"], e["v"] = max(t_birth[e["a"]], t_birth[e["b"]]) + 4 + 3 * q, 1.0 * sc
        e["die"] = COLLAPSE + 2 * q

    dist = {"core": 0}
    for a, b in tree:  # parents come first in `tree`
        dist[b] = dist[a] + len(edges[parent_edge[b]]["cells"]) + 1
    dmax = max(dist.values())
    t_reach = {n: SYNC + d / V_SYNC for n, d in dist.items()}
    E0 = SYNC + dmax / V_SYNC - 2
    FLASH = E0 + 8
    v_ret = dmax / 30
    t_gone = {n: COLLAPSE + 4 + (dmax - d) / v_ret for n, d in dist.items()}
    for e in edges:
        if e["kind"] == "ghost":
            t_gone[e["b"]] = e["die"]
    leaves = [n for n in dist if n not in children]

    # ── impulses ──
    adj = {}
    for i, e in enumerate(edges):
        if e["kind"] != "ghost":
            adj.setdefault(e["a"], []).append(i)
            adj.setdefault(e["b"], []).append(i)
    act = {n: [] for n in pos}
    imps, heap, seq = [], [], itertools.count()

    def launch(i, frm, t0, speed, gen, mode):
        e = edges[i]
        fwd = frm == e["a"]
        imps.append((i, fwd, t0, speed, mode))
        heapq.heappush(heap, (t0 + (len(e["cells"]) + 1) / speed, next(seq),
                              e["b"] if fwd else e["a"], i, speed, gen, mode))

    srcs = sorted(adj)
    for f in range(ACT, KILL - 4):          # quickening towards the sync
        u = (f - ACT) / (KILL - ACT)
        if rng.random() < 0.1 + 0.5 * u * u:
            src = "core" if rng.random() < 0.3 else srcs[int(rng.integers(len(srcs)))]
            launch(adj[src][int(rng.integers(len(adj[src])))], src, f, (1.3 + 0.9 * u) * sc, 0, "spont")
            act[src].append(f)
    for i in children["core"]:               # one pulse from the core through everything
        launch(i, "core", GLOBAL, 2.0 * sc, 0, "global")
    act["core"].append(GLOBAL)
    for n in leaves:                         # at the collapse, every leaf sends its last one home
        launch(parent_edge[n], n, t_gone[n] - 4, 2.2 * sc, 0, "inward")
    forwarded = {}
    while heap:
        t, _, node, i, speed, gen, mode = heapq.heappop(heap)
        if mode != "inward" and t >= KILL:
            continue
        act[node].append(t)
        if mode == "spont" and gen < 5:
            for j in adj[node]:
                if j != i and rng.random() < 0.55 * 0.75 ** gen:
                    launch(j, node, t + 1, speed, gen + 1, "spont")
        elif mode == "global":
            for j in children.get(node, []):
                if edges[j]["kind"] == "tree":
                    launch(j, node, t + 1, speed, 0, "global")
        elif mode == "inward" and node != "core" and t - forwarded.get(node, -99) > 3:
            forwarded[node] = t
            launch(parent_edge[node], node, t + 0.5, 2.2 * sc, 0, "inward")

    def activation(n, f):
        return max((math.exp(-(f - t) / 3.0) for t in act[n] if 0 <= f - t < 12), default=0.0)

    # ── drifting particles ──
    cr, cc = pos["core"]
    parts = []
    for t in (16, 19, 23):                   # the first ones, near the newborn core
        a = rng.uniform(0, tau)
        parts.append(dict(t=t, r=cr + 0.5 + 1.7 * math.sin(a), c=cc + 0.5 + 3.6 * math.cos(a),
                          vr=0.02 * math.sin(a), vc=0.05 * math.cos(a), z=0.6))
    for _ in range(8):
        a = rng.uniform(0, tau)
        x, y = rng.uniform(0.1, 0.9), rng.uniform(0.1, 0.8)
        r, c = cell(x, y)
        sp = rng.uniform(0.02, 0.045)
        parts.append(dict(t=rng.uniform(32, 66), r=r, c=c, vr=sp * math.sin(a), vc=sp * CELL_ASPECT * math.cos(a),
                          z=rng.uniform(0.2, 1.0)))
    for p in parts:
        p["ta"] = COLLAPSE + 4 + rng.uniform(0, 18)
        p["ph"] = rng.uniform(0, tau)

    period = {n: rng.uniform(30, 70) for n in pos}
    phase = {n: rng.uniform(0, tau) for n in pos}

    def ramp(f, x0, x1):
        return min(max((f - x0) / (x1 - x0), 0.0), 1.0)

    PART, DOT, SOLID, PULSE, NODE = 1, 2, 3, 4, 5
    WHITE = col(1.0)
    frames = []
    for f in range(nframes):
        chs = [[" "] * W for _ in range(H)]
        val = [[0.0] * W for _ in range(H)]
        rgb = [[(0, 0, 0)] * W for _ in range(H)]
        lay = [[0] * W for _ in range(H)]

        def put(r, c, ch, v, colour, layer):
            if not (0 <= r < H and 0 <= c < W):
                return
            l0 = lay[r][c]
            if layer == SOLID and l0 == SOLID and chs[r][c] != ch:
                ch, v = "+", max(v, val[r][c])          # two connections cross
            elif layer < l0 or (layer == l0 and v <= val[r][c]):
                return
            chs[r][c], val[r][c], rgb[r][c], lay[r][c] = ch, v, colour, layer

        emph = ramp(f, E0, E0 + 5) * (1 - ramp(f, COLLAPSE, COLLAPSE + 6))
        flash = math.exp(-((f - FLASH) / 1.8) ** 2)
        hush = ramp(f, KILL - 2, KILL + 1) * (1 - ramp(f, SYNC, SYNC + 3))
        dim = 1 - 0.35 * hush

        # particles
        for p in parts:
            if f < p["t"] or f >= p["ta"] + 12:
                continue
            dt = min(f, p["ta"]) - p["t"]
            r = p["r"] + p["vr"] * dt + 0.25 * math.sin(0.07 * dt + p["ph"])
            c = p["c"] + p["vc"] * dt
            if f >= p["ta"]:                       # pulled into the core
                k = ramp(f, p["ta"], p["ta"] + 12) ** 2
                r, c = r + (cr + 0.5 - r) * k, c + (cc + 0.5 - c) * k
            v = (0.14 + 0.22 * p["z"]) * ramp(f, p["t"], p["t"] + 5) * dim * (1 - 0.6 * emph)
            put(math.floor(r), math.floor(c), ".", v, col(v), PART)

        # the network's connections
        for i, e in enumerate(edges):
            if "t0" not in e:
                continue
            n = len(e["cells"])
            k = min(n, (f - e["t0"]) * e["v"])
            if e["kind"] == "ghost" or e["kind"] == "weak":
                k = min(k, n - (f - e["die"]) * 1.4)
            else:
                k = min(k, n - (f - t_gone[e["b"]]) * v_ret)
            k = e["vis"] = max(int(k), 0)   # impulses ride only the visible part
            if not k:
                continue
            dotted = e["kind"] == "weak" or emph > 0.5
            base = (0.24 + 0.24 * e["z"]) * dim
            front = (f - SYNC) * V_SYNC - dist.get(e["a"], 0) if e["kind"] == "tree" else -1
            for j in range(k):
                r, c, ch = e["cells"][j]
                v = base
                if front >= j + 1 and f >= SYNC:   # energised by the sync pulse
                    v += 0.5 * math.exp(-(f - SYNC - (dist[e["a"]] + j + 1) / V_SYNC) / 6)
                if dotted:
                    if j % 2:
                        v = (0.2 * dim if e["kind"] == "weak" else 0.24) * (1 - 0.5 * emph)
                        put(r, c, "." if ch in "-_.'`" else ":", v, col(v), DOT)
                    continue
                put(r, c, ch, min(v, 1.0), col(min(v, 1.0)), SOLID)
            if e["kind"] == "tree" and 1 <= front < n + 1 and f < SYNC + dmax / V_SYNC + 2:
                r, c, _ = e["cells"][int(front) - 1]
                put(r, c, "*", 1.0, WHITE, PULSE)

        # the logo's outline: zips shut once the pulse reaches both ends
        if f >= SYNC:
            for cvd in curves:
                n = len(cvd["cells"])
                k1 = min(n, max(0.0, (f - t_reach[cvd["a"]]) * V_ZIP))
                k2 = min(n, max(0.0, (f - t_reach[cvd["b"]]) * V_ZIP))
                lim = (n + 1) / 2 * (1 - ramp(f, COLLAPSE, COLLAPSE + 8))
                if f >= COLLAPSE:
                    k1, k2 = min(k1, lim), min(k2, lim)
                k1, k2 = int(k1), int(k2)
                v = min(1.0, 0.7 + 0.3 * flash)
                for j, (r, c, ch) in enumerate(cvd["cells"]):
                    if j < k1 or j >= n - k2:
                        put(r, c, ch, v, col(v, lut_s if flash < 0.5 else lut), SOLID)
                if k1 + k2 < n and f < COLLAPSE:     # the zipping tips spark
                    for j in (k1 - 1, n - k2):
                        if 0 <= j < n and (j < k1 or j >= n - k2):
                            r, c, _ = cvd["cells"][j]
                            put(r, c, "*", 1.0, WHITE, PULSE)

        # impulses
        for i, fwd, t0, speed, mode in imps:
            if f < t0 or (mode != "inward" and f >= KILL):
                continue
            e = edges[i]
            n = len(e["cells"])
            s = (f - t0) * speed
            if s < 1 or s >= n + 1:
                continue
            j = int(s) - 1
            idx = j if fwd else n - 1 - j
            if idx >= e.get("vis", 0):
                continue
            r, c, _ = e["cells"][idx]
            put(r, c, "*", 1.0, WHITE, PULSE)
            if e["kind"] != "weak":
                for back in (1, 2):
                    jj = idx - back if fwd else idx + back
                    if 0 <= jj < e["vis"]:
                        r, c, ch = e["cells"][jj]
                        v = 0.9 - 0.18 * back
                        put(r, c, ch, v, col(v, lut_s), SOLID)

        # nodes
        for name, (r, c) in pos.items():
            if name == "core":
                continue
            tb = t_birth.get(name)
            if tb is None or f < tb or f >= t_gone[name] + 1:
                continue
            a = activation(name, f)
            v = (0.5 + 0.3 * depth[name] + 0.07 * math.sin(tau * f / period[name] + phase[name])) * dim
            ch = "o"
            if f < tb + 1:
                ch, v = ".", 0.4
            elif f < tb + 3:
                ch, v = "O", 0.95
            elif a > 0.45:
                ch, v = "O", 0.75 + 0.25 * a
            target = 0.9 if name in logo_nodes else 0.25
            v += (target - v) * emph
            if name in logo_nodes and flash > 0.35:
                ch, v = "O", 1.0
            g = f - t_gone[name]
            if g >= -2:
                ch, v = ("O", 0.95) if g < -1 else ("o", 0.6) if g < 0 else (".", 0.35)
            put(r, c, ch, v, col(v), NODE)

        # the core
        g = (f - 236) % 240
        if g < 16:
            ch, v = ".", 0.25 + 0.22 * math.sin(math.pi * g / 16)
        elif f < BORN:
            ch, v = ("o", 0.55) if f == BORN - 2 else ("O", 0.8)
        elif f >= 232:
            ch, v = ("O", 0.7) if f < 234 else ("o", 0.5)
        else:
            v = 0.8 + 0.2 * activation("core", f)
            v = max(v, 0.8 + 0.2 * ramp(f, KILL, SYNC) * (1 - ramp(f, SYNC + 2, SYNC + 8)))
            v = max(v, flash, 0.85 + 0.15 * ramp(f, COLLAPSE + 22, COLLAPSE + 34) * (1 - ramp(f, 196, 200)))
            if f >= 196:
                v = 0.72
                for pf, strength, _ in PULSES:
                    v += strength * math.exp(-((f - pf) / 2.2) ** 2)
            ch = "@"
        put(cr, cc, ch, min(v, 1.0), col(min(v, 1.0)), NODE + 1)
        for pf, strength, speed in PULSES:     # ripples off the sleeping core
            if pf + 1 <= f < pf + 9:
                rho = 1.6 + (f - pf - 1) * speed * 1.2      # in rows
                v = strength * 1.5 * (1 - (f - pf - 1) / 8)
                nq = 4 * round(rho * 2.2)
                for q in range(nq):
                    a = tau * (q + 0.5) / nq
                    put(math.floor(cr + 0.5 + rho * math.sin(a)),
                        math.floor(cc + 0.5 + rho * CELL_ASPECT * math.cos(a)), ".", v, col(v), PART)

        frames.append((np.array(chs), np.array(rgb, dtype=np.uint8)))
    return frames


# ── scene: the original frames ───────────────────────────────────────────────

def render_classic(H, pal, nframes=None):
    """The original animation (frames_pywal, recoloured by recolor_frames.py on
    every wallpaper change), cropped to its content."""
    import numpy as np
    cell_re = re.compile(r"\x1b\[38;2;(\d+);(\d+);(\d+)m([^\x1b]*)|\x1b\[[0-9;]*m|([^\x1b]+)")
    raw = []
    for path in sorted(CLASSIC_FRAMES.glob("*.txt")):
        rows = []
        for line in path.read_text(encoding="utf-8", errors="ignore").split("\n"):
            cells, col = [], (255, 255, 255)
            for mt in cell_re.finditer(line):
                if mt.group(4) is not None:
                    col = tuple(int(mt.group(j)) for j in (1, 2, 3))
                    cells += [(ch, col) for ch in mt.group(4)]
                elif mt.group(5) is not None:
                    cells += [(ch, col) for ch in mt.group(5)]
            rows.append(cells)
        raw.append(rows)
    if not raw:
        raise FileNotFoundError(f"no frames in {CLASSIC_FRAMES}")
    ink = [(y, x) for fr in raw for y, row in enumerate(fr) for x, (ch, _) in enumerate(row) if ch.strip()]
    y0, y1 = min(p[0] for p in ink), max(p[0] for p in ink)
    x0, x1 = min(p[1] for p in ink), max(p[1] for p in ink)
    W, h = x1 - x0 + 1, y1 - y0 + 1
    rows_out = max(H, h)
    top = (rows_out - h) // 2
    frames = []
    for fr in raw:
        chars = np.full((rows_out, W), " ")
        rgb = np.zeros((rows_out, W, 3), np.uint8)
        for y in range(y0, y1 + 1):
            row = fr[y] if y < len(fr) else []
            for x in range(x0, x1 + 1):
                if x < len(row):
                    chars[top + y - y0, x - x0] = row[x][0]
                    rgb[top + y - y0, x - x0] = row[x][1]
        frames.append((chars, rgb))
    return frames


def classic_stamp():
    files = sorted(CLASSIC_FRAMES.glob("*.txt"))
    return [len(files), max((f.stat().st_mtime_ns for f in files), default=0)]


# ── scene: your own art ──────────────────────────────────────────────────────

CUSTOM_FILE = CACHE / "custom"      # holds the path given to `splash custom FILE`
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def custom_path():
    try:
        return Path(CUSTOM_FILE.read_text().strip())
    except OSError:
        return None


def custom_stamp():
    p = custom_path()
    try:
        st = p.stat()
    except (OSError, AttributeError):
        return None
    return [str(p), st.st_mtime_ns, st.st_size]


def _text_art(path, pal):
    """A text file of ASCII art as rows of (char, colour or None). SGR colours
    are kept: the 16 terminal colours (as pywal has them), 256-colour and
    true colour."""
    grid = []
    for line in path.read_text(errors="replace").replace("\r", "").expandtabs(8).split("\n"):
        cur, row = None, []
        for m in re.finditer(r"\x1b\[([0-9;:]*)m|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|([^\x1b])", line):
            if m.group(2) is not None:
                row.append((m.group(2), cur))
                continue
            if m.group(1) is None:
                continue
            ps = [int(x or 0) for x in re.split("[;:]", m.group(1))] if m.group(1) else [0]
            i = 0
            while i < len(ps):
                p = ps[i]
                if p in (0, 39):
                    cur = None
                elif 30 <= p <= 37 or 90 <= p <= 97:
                    cur = pal[p - 30 if p < 90 else p - 82]
                elif p == 38 and i + 4 < len(ps) + 1 and ps[i + 1:i + 2] == [2]:
                    cur, i = tuple(ps[i + 2:i + 5]), i + 4
                elif p == 38 and ps[i + 1:i + 2] == [5] and i + 2 < len(ps):
                    n = ps[i + 2]
                    cur = pal[n] if n < 16 else None
                    i += 2
                i += 1
        grid.append(row)
    while grid and not "".join(ch for ch, _ in grid[-1]).strip():
        grid.pop()
    while grid and not "".join(ch for ch, _ in grid[0]).strip():
        grid.pop(0)
    return grid


def render_custom(H, pal, nframes=160):
    """Your own art (`splash custom FILE`): an image, sized to the info, or
    ASCII art from a text file at its own size, colours kept (plain text takes
    the palette). It breathes: an image swells very slightly from the bottom,
    the way a chest does; text art brightens and dims. And a soft band of
    light sweeps across it once a loop."""
    import numpy as np
    path = custom_path()
    if path is None or not path.is_file():
        raise ValueError("no custom art yet: run `splash custom FILE`")
    tau = 2 * math.pi
    primary, _ = accents(pal)
    lut = gradient([mix(pal[0], primary, 0.4), primary, mix(primary, pal[15], 0.6), pal[15]]).astype(float)
    if path.suffix.lower() in IMAGE_EXTS:
        from PIL import Image
        img = Image.open(path).convert("RGBA")
        sx, sy = 2, 4
        W = max(4, min(round(H * CELL_ASPECT * img.width / img.height), H * 3))
        hi = np.asarray(img.resize((W * sx, H * sy), Image.LANCZOS), float) / 255
        alpha = hi[..., 3]
        if alpha.min() > 0.99:  # no transparency: key out a flat background
            corners = hi[[0, 0, -1, -1], [0, -1, 0, -1], :3]
            if np.ptp(corners, 0).max() < 0.08:
                alpha = (np.abs(hi[..., :3] - corners.mean(0)).max(-1) > 0.1).astype(float)
        ys = np.arange(H * sy) + 0.5
        bases = []
        for fi in range(nframes):
            s = 1 + 0.02 * math.sin(tau * fi / nframes)          # breathing, anchored at the bottom
            src = np.clip(H * sy - (H * sy - ys) / s, 0, H * sy - 1).astype(int)
            rgb = hi[src, :, :3]
            cov, val, col, cx, cy = downsample(alpha[src] > 0.5, rgb @ [0.299, 0.587, 0.114],
                                               (rgb * 255).astype(np.uint8), H, W, sy, sx)
            bases.append((cell_chars(cov, val, cx, cy, " .:-=+*#%@"), col.astype(float)))
    else:
        grid = _text_art(path, pal)
        if not grid:
            raise ValueError(f"{path}: no art in it")
        h, w = len(grid), max(len(r) for r in grid)
        chars = np.full((h, w), " ")
        col = np.zeros((h, w, 3))
        dens = " .'`^,:;-~=+*o#%@"
        for r, row in enumerate(grid):
            for c, (ch, cc) in enumerate(row):
                chars[r, c] = ch
                col[r, c] = cc if cc is not None else _lut(lut, 0.35 + 0.6 * (dens.find(ch) + 1) / len(dens))
        bases = []
        for fi in range(nframes):
            bases.append((chars, col * (0.9 + 0.1 * (0.5 + 0.5 * math.sin(tau * fi / nframes)))))
    frames = []
    for fi, (chars, col) in enumerate(bases):
        h, w = chars.shape
        rr, cc = np.mgrid[0:h, 0:w]
        u = 0.7 * cc / w + 0.3 * rr / h                      # a diagonal sweep of light
        band = np.exp(-((u - (-0.25 + 1.5 * fi / nframes)) / 0.07) ** 2)[..., None]
        col = col + (255 - col) * 0.45 * band
        frames.append((chars, np.clip(col, 0, 255).astype(np.uint8)))
    return frames


SCENES = {
    "blackhole": (render_black_hole, lambda: None, "lensed black hole with a swirling accretion disk"),
    "arch": (render_arch, lambda: None, "the Arch logo as a spinning 3D emblem"),
    "arch3d": (render_arch3d, lambda: None, "the Arch emblem tumbling freely through space"),
    "rose": (render_rose, lambda: None, "a rose in a glass vase: it breathes, a petal falls"),
    "tux": (render_tux, lambda: None, "Tux as a hologram: built by a scan beam, turns, glitches out"),
    "darknet": (render_darknet, lambda: None, "holographic globe with data packets racing between nodes"),
    "breach": (render_breach, lambda: None, "night skyline blacked out and breached from the central tower"),
    "neuralink": (render_neuralink, lambda: None, "a neural network boots up, syncs into the Arch logo, goes dormant"),
    "classic": (render_classic, classic_stamp, "the original frames_pywal animation"),
    "custom": (render_custom, custom_stamp, "your own image or ASCII art: splash custom FILE"),
}


# ── cache ────────────────────────────────────────────────────────────────────

def crop_columns(frames):
    """Drop columns that stay blank in every frame, so the text starts GAP
    columns after the widest the art ever gets, as with fastfetch's logos."""
    import numpy as np
    used = np.zeros(frames[0][0].shape[1], bool)
    for chars, _ in frames:
        used |= (chars != " ").any(0)
    cols = np.nonzero(used)[0]
    if cols.size == 0:
        return frames
    keep = slice(cols[0], cols[-1] + 1)
    return [(chars[:, keep], rgb[:, keep]) for chars, rgb in frames]


def cache_path(name, rows, pal=None, japanese=None):
    """Where a scene's frames for this size and palette live. Keyed on this file
    too, so editing a scene re-renders it."""
    _, stamp, _ = SCENES[name]
    pal = pal or load_palette()
    src = Path(__file__).read_bytes()
    if jp.wanted() if japanese is None else japanese:
        src += Path(jp.__file__).read_bytes()
    key = hashlib.sha1(repr((VERSION, name, rows, pal, stamp(), src)).encode()).hexdigest()[:12]
    return CACHE / f"{name}-{rows}-{key}.frames"


def ensure_frames(name, rows, pal=None):
    pal = pal or load_palette()
    japanese = jp.wanted()
    path = cache_path(name, rows, pal, japanese)
    if path.exists():
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    # Several renders of one scene can start at once (each open splash recolours
    # itself after a wallpaper change, and wallpaper-sync.sh pre-renders):
    # the first renders, the rest wait for it and reuse the file.
    lock = path.with_suffix(".lock")
    with open(lock, "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if not path.exists():
            frames = crop_columns(SCENES[name][0](rows, pal))
            if japanese:
                frames = jp.japanise(name, frames)
            h, w = frames[0][0].shape
            body = "\n".join(row for chars, rgb in frames for row in encode(chars, rgb))
            tmp = path.with_suffix(f".tmp{os.getpid()}")
            tmp.write_text(f"SPLASH {VERSION} {w} {h} {len(frames)} {FPS}\n{body}\n", encoding="utf-8")
            tmp.replace(path)
        lock.unlink(missing_ok=True)
    old = sorted(CACHE.glob("*.frames"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in old[24:]:      # every scene, in Japanese and in ASCII
        p.unlink(missing_ok=True)
    return path


def load_frames(path):
    with open(path, encoding="utf-8") as f:
        _, _, w, h, n, fps = f.readline().split()
        w, h, n = int(w), int(h), int(n)
        lines = f.read().split("\n")
    return w, h, int(fps), [lines[i * h:(i + 1) * h] for i in range(n)]


# ── terminal side ────────────────────────────────────────────────────────────

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def term_size(fd):
    rows, cols, _, _ = struct.unpack("HHHH", fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8))
    return cols, rows


def clip_ansi(s, width):
    """Cut a coloured line to `width` visible columns, keeping its escapes."""
    out, used, i = [], 0, 0
    while i < len(s):
        mt = ANSI.match(s, i)
        if mt:
            out.append(mt.group())
            i = mt.end()
            continue
        ch = s[i]
        cw = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
        if used + cw > width:
            break
        out.append(ch)
        used += cw
        i += 1
    return "".join(out)


def fastfetch_info():
    """fastfetch's coloured info. splash.zsh pipes it in, because fastfetch
    reports its parent process as the shell; run it here only as a fallback."""
    if not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        try:
            text = subprocess.run(["fastfetch", "-c", str(HERE / "hud.jsonc"),
                                   "--pipe", "false", "--logo", "none"],
                                  capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            text = ""
    lines = text.replace("\r", "").split("\n")
    while lines and not ANSI.sub("", lines[-1]).strip():
        lines.pop()
    return [accent_sgr(line) for line in lines]


SGR = re.compile(r"\x1b\[([0-9;]*)m")


def accent_sgr(line):
    """hud.jsonc marks its accent with bright cyan (96). The palette's own slot
    can be nearly invisible (a dark colour 14), so paint it with the colour the
    scenes are drawn in instead, brightened to read as text."""
    r, g, b = mix(accents(load_palette())[0], (255, 255, 255), 0.25)

    def swap(m):
        params = m.group(1).split(";")
        if "96" not in params:
            return m.group(0)
        return "\x1b[" + ";".join(f"38;2;{r};{g};{b}" if p == "96" else p for p in params) + "m"
    return SGR.sub(swap, line)


ROWS_FILE = CACHE / "rows"


def cmd_draw(args):
    if args.scene == "custom" and custom_stamp() is None:
        sys.exit("splash: no custom art yet: run `splash custom FILE`")
    tty = os.open("/dev/tty", os.O_WRONLY | os.O_NOCTTY)
    cols, _ = term_size(tty)
    info = fastfetch_info()
    rows = max(14, min(len(info) or 19, 30))
    path = ensure_frames(args.scene, rows)
    ROWS_FILE.write_text(f"{rows}\n")  # what `prerender` renders for
    w, h, fps, frames = load_frames(path)
    text_w = cols - w - GAP - 1
    out = ["\x1b[H\x1b[2J"]
    if text_w < 24:  # too narrow for the logo: plain info, no animation
        out += [clip_ansi(line, cols - 1) + "\x1b[0m\n" for line in info]
        os.write(tty, "".join(out).encode())
        return
    right = [clip_ansi(line, text_w) for line in info]
    for i in range(max(h, len(info))):
        left = frames[0][i] if i < h else " " * w
        out.append(f"{left}\x1b[0m{' ' * GAP}{right[i] if i < len(right) else ''}\x1b[0m\n")
    os.write(tty, "".join(out).encode())
    # widest line drawn: narrower than that, the terminal would rewrap them
    width = w + GAP + max((len(ANSI.sub("", r)) for r in right), default=0)
    print(h, path, fps, width)


def _write_all(fd, data):
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view):]


def _frame_bytes(frames, top, left):
    # Each frame is one write: synchronized-update brackets so the terminal
    # paints it at once, and cursor save/restore around it so the prompt and
    # whatever the user is typing are left exactly as they were.
    data = []
    for rows in frames:
        parts = ["\x1b[?2026h\x1b7"]
        parts += [f"\x1b[{top + k};{left}H\x1b[0m{row}" for k, row in enumerate(rows)]
        parts.append("\x1b[0m\x1b8\x1b[?2026l")
        data.append("".join(parts).encode())
    return data


def cmd_play(args):
    # Draw from the background without job-control stops; die with the shell.
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    fd = os.open("/dev/tty", os.O_WRONLY | os.O_NOCTTY)
    current = Path(args.frames)
    w, h, fps, frames = load_frames(current)
    fps = args.fps or int(os.environ.get("SPLASH_FPS") or fps)
    data = _frame_bytes(frames, args.row, args.col)
    size = term_size(fd)
    shell_pgrp = os.getpgid(args.shell_pid)
    period = 1.0 / max(1, fps)
    i, due = 1 % len(data), time.monotonic()
    prefix = b""
    wanted, check_at, render, failed = None, 0.0, None, None

    def still_fits(cols, lines):
        """After a resize: the terminal keeps the screen anchored at the top
        while the cursor stays visible (waybar restarting on a wallpaper change
        resizes every tiled window twice), so the splash is still in place if
        no splash line had to rewrap and the prompt still fits."""
        try:
            bottom = int(Path(args.state).read_text().split()[0])
        except (OSError, ValueError, IndexError):
            bottom = h + 3
        return cols >= args.width and bottom < lines

    while True:
        due += period
        delay = due - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        else:
            due = time.monotonic()  # resumed after a pause: don't race to catch up
        if os.getppid() != args.shell_pid:
            return
        now = time.monotonic()

        new = term_size(fd)
        if new != size:
            stable_since = now
            while time.monotonic() - stable_since < 0.3:
                time.sleep(0.05)
                if term_size(fd) != new:
                    new, stable_since = term_size(fd), time.monotonic()
            if not still_fits(*new):
                return
            size, due = new, time.monotonic()
            # resizing drops the scroll region; pin the splash rows again
            prefix = f"\x1b7\x1b[{h + 1};{size[1]}r\x1b8".encode()

        # Follow the palette: a wallpaper change re-renders the frames in the
        # background (or picks up the ones wallpaper-sync.sh pre-rendered) and
        # they are swapped in without a pause.
        if args.scene and now >= check_at:
            check_at = now + 1.0
            try:
                target = cache_path(args.scene, h)
            except OSError:
                target = current
            if target != current and target == wanted:  # same answer twice: settled
                if target.exists():
                    nw, nh, _, nframes = load_frames(target)
                    if (nw, nh) == (w, h):
                        data = _frame_bytes(nframes, args.row, args.col)
                        i %= len(data)
                    current = target
                elif render is None and target != failed:
                    render = subprocess.Popen(
                        [sys.executable, __file__, "render", "--scene", args.scene, "--rows", str(h), "--quiet"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            wanted = target
            if render is not None and render.poll() is not None:
                render = None
                if not target.exists():
                    failed = target  # don't retry a scene that can't render

        try:
            if os.tcgetpgrp(fd) != shell_pgrp:
                continue  # a command owns the terminal
            _write_all(fd, prefix + data[i])
            prefix = b""
        except OSError:
            return
        i = (i + 1) % len(data)


def cmd_render(args):
    t0 = time.monotonic()
    pal = load_palette()
    path = ensure_frames(args.scene, args.rows, pal)
    if args.quiet:
        return
    w, h, fps, frames = load_frames(path)
    print(f"{args.scene}: {w}x{h}, {len(frames)} frames @ {fps} fps, "
          f"{path.stat().st_size // 1024} KiB, {time.monotonic() - t0:.2f}s -> {path}",
          file=sys.stderr)
    picks = [int(x) for x in args.frames.split(",")] if args.frames else [0, len(frames) // 4, len(frames) // 2]
    if args.text:
        for fi in picks:
            print(f"--- frame {fi}")
            for row in frames[fi]:
                print("|" + ANSI.sub("", row) + "|")
    if args.png:
        save_png(args.png, [frames[fi] for fi in picks], w, h, pal)


def cmd_custom(args):
    """Remember the art for the custom scene, after checking it loads."""
    path = Path(args.file).expanduser().resolve()
    if not path.is_file():
        sys.exit(f"splash: no such file: {path}")
    if path.suffix.lower() in IMAGE_EXTS:
        try:
            from PIL import Image
            Image.open(path).verify()
        except Exception as e:
            sys.exit(f"splash: can't read {path}: {e}")
    elif not _text_art(path, load_palette()):
        sys.exit(f"splash: {path}: no art in it")
    CACHE.mkdir(parents=True, exist_ok=True)
    CUSTOM_FILE.write_text(f"{path}\n")


def cmd_prerender(args):
    """Render every scene for the current palette at the size `splash` last
    used, so the next splash after a wallpaper change starts instantly."""
    try:
        rows = int(ROWS_FILE.read_text())
    except (OSError, ValueError):
        rows = 19
    pal = load_palette()
    for name in SCENES:
        if name == "custom" and custom_stamp() is None:
            continue
        try:
            ensure_frames(name, rows, pal)
        except Exception as e:  # one broken scene shouldn't stop the others
            print(f"prerender {name}: {e}", file=sys.stderr)


def save_png(out, frames, w, h, pal):
    """Contact sheet of frames, drawn with the terminal font, for previewing."""
    from PIL import Image, ImageDraw, ImageFont
    font_file = subprocess.run(["fc-match", "-f", "%{file}", "MesloLGS Nerd Font"],
                               capture_output=True, text=True).stdout
    font = ImageFont.truetype(font_file, 15)
    cw = round(font.getlength("M"))
    ch = round(cw * CELL_ASPECT)
    gap = 2 * cw
    img = Image.new("RGB", (len(frames) * (w * cw + gap) + gap, h * ch + 2 * gap), pal[0])
    dr = ImageDraw.Draw(img)
    seg = re.compile(r"\x1b\[38;2;(\d+);(\d+);(\d+)m|\x1b\[[0-9;]*m|([^\x1b])")
    for n, rows in enumerate(frames):
        ox = gap + n * (w * cw + gap)
        for y, row in enumerate(rows):
            col, x = (255, 255, 255), 0
            for mt in seg.finditer(row):
                if mt.group(1):
                    col = tuple(int(mt.group(j)) for j in (1, 2, 3))
                elif mt.group(4):
                    if mt.group(4) != " ":
                        dr.text((ox + x * cw, gap + y * ch), mt.group(4), font=font, fill=col)
                    x += 1
    img.save(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("draw")
    p.add_argument("--scene", default="arch", choices=SCENES)
    p = sub.add_parser("play")
    p.add_argument("--frames", required=True)
    p.add_argument("--shell-pid", type=int, required=True)
    p.add_argument("--scene", choices=SCENES, help="follow palette changes for this scene")
    p.add_argument("--width", type=int, default=0, help="widest splash line drawn")
    p.add_argument("--state", default="", help="file holding the prompt's last row")
    p.add_argument("--fps", type=int, default=0)
    p.add_argument("--row", type=int, default=1)
    p.add_argument("--col", type=int, default=1)
    p = sub.add_parser("render")
    p.add_argument("--scene", default="arch", choices=SCENES)
    p.add_argument("--rows", type=int, default=19)
    p.add_argument("--frames", default="")
    p.add_argument("--text", action="store_true")
    p.add_argument("--png")
    p.add_argument("--quiet", action="store_true")
    sub.add_parser("prerender")
    p = sub.add_parser("custom")
    p.add_argument("file")
    sub.add_parser("list")
    args = ap.parse_args()
    if args.cmd == "list":
        for name, (_, _, desc) in SCENES.items():
            print(f"{name:10} {desc}")
        return
    {"draw": cmd_draw, "play": cmd_play, "render": cmd_render, "prerender": cmd_prerender,
     "custom": cmd_custom}[args.cmd](args)


if __name__ == "__main__":
    main()
