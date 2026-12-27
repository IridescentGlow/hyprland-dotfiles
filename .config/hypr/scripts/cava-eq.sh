#!/usr/bin/env bash
# Run cava with ~/.config/cava/eq.conf, but with the bar gradient built from the
# current pywal palette (so it follows whatever wallpaper-sync.sh last set).
# Any extra arguments are passed straight to cava.
set -u
. "$HOME/.config/hypr/jp/say.sh"   # say 日本語 English

# --toggle: flip between the wallpaper gradient and plain white, live.
white_flag="$HOME/.cache/cava-eq-white"
if [ "${1:-}" = "--toggle" ]; then
    if [ -e "$white_flag" ]; then rm -f "$white_flag"; msg="$(say "壁紙の色" "Cava: wallpaper colours")"
    else touch "$white_flag"; msg="$(say "白" "Cava: plain white")"; fi
    "$0" --regen
    notify-send "$(say "音楽波形" "Visualizer")" "$msg" -t 1200
    exit 0
fi

# --regen: called by wallpaper-sync.sh. Rewrites the generated config of every
# running instance from the new palette, then SIGUSR2 makes cava reload colours.
if [ "${1:-}" = "--regen" ]; then
    for f in "${XDG_RUNTIME_DIR:-/tmp}"/cava-eq-*.conf; do
        [ -f "$f" ] || continue
        "$0" --write "$f" && pkill -USR2 -f "cava -p $f"
    done
    exit 0
fi

# --dash: dashboard panes use cava's stock smoothing (no noise_reduction override).
tag=""
if [ "${1:-}" = "--dash" ]; then tag="dash-"; shift; fi

base="$HOME/.config/cava/eq.conf"
colors="$HOME/.cache/wal/colors"
out="${XDG_RUNTIME_DIR:-/tmp}/cava-eq-${tag}$$.conf"
if [ "${1:-}" = "--write" ]; then out="$2"; else trap 'rm -f "$out"' EXIT; fi

python3 - "$base" "$colors" "$out" "$([ -e "$white_flag" ] && echo 1)" <<'PY'
import colorsys, re, sys
base, colors, out, white = sys.argv[1:5]
cfg = open(base).read()
try:
    # One hue family: the wallpaper's accent colour, deep at the bottom and
    # glowing near-white at the tip, with a slight hue drift for depth.
    import subprocess, os
    r, g, bl = (int(v) / 255 for v in subprocess.check_output(
        [os.path.expanduser('~/.config/hypr/scripts/wal-accent.py')]).split())
    h, _, _ = colorsys.rgb_to_hls(r, g, bl)
    pts = []
    for i in range(8):
        t = i / 7
        hue = (h - 0.025 + 0.05 * t) % 1.0
        light = 0.58 + 0.38 * t ** 1.2          # light pastel base -> near white
        sat = 0.80 - 0.55 * t ** 1.5
        pts.append(colorsys.hls_to_rgb(hue, light, sat))
    if white:
        pts = [(1.0, 1.0, 1.0)] * 8
    for i, c in enumerate(pts, 1):
        hexc = '#%02x%02x%02x' % tuple(round(v * 255) for v in c)
        cfg = re.sub(r"^gradient_color_%d = .*$" % i, "gradient_color_%d = '%s'" % (i, hexc), cfg, flags=re.M)
except Exception as e:                                 # fall back to the file's own gradient
    print('cava-eq: using default gradient (%s)' % e, file=sys.stderr)
if 'cava-eq-dash-' in out:
    cfg = re.sub(r"^noise_reduction = .*\n", "", cfg, flags=re.M)
open(out, 'w').write(cfg)
PY

[ "${1:-}" = "--write" ] && exit 0
cava -p "$out" "$@"
