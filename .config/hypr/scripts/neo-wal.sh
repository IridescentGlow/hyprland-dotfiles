#!/usr/bin/env bash
# Matrix rain for the dashboards: `neo`, coloured from the wallpaper.
#
#   - async columns, sparse droplets, a gradient that glows toward each head
#   - transparent background (colour file line 1 is "-1" = terminal default),
#     so it sits on the same blurred glass as the other panes
#   - wallpaper-sync.sh sends SIGUSR2; neo can't recolour live, so it is
#     restarted here with a fresh colour file (quitting with q still quits)
# Falls back to unimatrix until neo (`neo-matrix`) is installed. Extra args go to neo.
set -u

colorfile="${XDG_RUNTIME_DIR:-/tmp}/neo-wal-$$.colors"
trap 'rm -f "$colorfile"' EXIT

# The Arch/AUR package installs the binary as `neo-matrix`.
NEO="$(command -v neo-matrix || command -v neo || true)"
if [ -z "$NEO" ]; then
    read -r r g b < <("$HOME/.config/hypr/scripts/wal-accent.py")
    exec unimatrix -a -s 90 -l k -c "$(python3 - "$r" "$g" "$b" <<'PY'
import sys
r, g, b = map(int, sys.argv[1:4])
names = {"red": (230, 70, 70), "green": (80, 220, 100), "blue": (80, 140, 230), "cyan": (80, 220, 220),
         "magenta": (210, 90, 210), "yellow": (230, 210, 80), "white": (230, 230, 230)}
print(min(names, key=lambda n: sum((a - c) ** 2 for a, c in zip(names[n], (r, g, b)))))
PY
)"
fi

make_colors() {
    python3 - "$colorfile" <<'PY'
import colorsys, subprocess, sys, os
r, g, b = (int(v) / 255 for v in subprocess.check_output(
    [os.path.expanduser('~/.config/hypr/scripts/wal-accent.py')]).split())
h, _, _ = colorsys.rgb_to_hls(r, g, b)
lines = ["neo_color_version 1", "-1"]          # -1 = keep the terminal's own (translucent) background
stops = [(0.22, 0.85), (0.32, 0.88), (0.42, 0.9), (0.52, 0.85), (0.62, 0.75), (0.78, 0.55), (0.92, 0.30)]
for i, (light, sat) in enumerate(stops):
    rr, gg, bb = colorsys.hls_to_rgb(h, light, sat)
    lines.append("%d,%d,%d,%d" % (232 + i, rr * 1000, gg * 1000, bb * 1000))
open(sys.argv[1], "w").write("\n".join(lines) + "\n")
PY
}

restart=0
on_usr2() { restart=1; kill "$neo_pid" 2>/dev/null; }
trap on_usr2 USR2

while :; do
    restart=0
    make_colors
    "$NEO" -C "$colorfile" --colormode=32 -M 1 -a -S 16 -d 0.5 --maxdpc 2 -b 0 -G 2 \
        --shortpct 60 -l 1,1500 --charset=katakana --chars=0x30,0x39 "$@" </dev/tty &
    neo_pid=$!
    wait "$neo_pid"
    # `wait` returns early when the trap fires; make sure neo is really gone.
    kill "$neo_pid" 2>/dev/null; wait "$neo_pid" 2>/dev/null
    [ "$restart" = 1 ] || break
done
