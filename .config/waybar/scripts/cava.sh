#!/usr/bin/env bash
# Tiny audio visualiser for waybar: streams cava as block characters and prints
# an empty line (so waybar hides the module) while nothing is playing.
# Don't inherit the wallpaper-sync lock (fd 9) from whoever started waybar.
exec 9>&-
cfg="${XDG_RUNTIME_DIR:-/tmp}/waybar-cava.conf"
cat > "$cfg" <<CFG
[general]
bars = 12
framerate = 30
[input]
method = pipewire
source = auto
[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 7
bar_delimiter = 59
CFG
trap 'kill 0' EXIT
# waybar doesn't reap script children when it exits; stop when it goes away.
( while kill -0 "$PPID" 2>/dev/null; do sleep 2; done; kill 0 ) &
cava -p "$cfg" | awk -F';' '
BEGIN { split("▁ ▂ ▃ ▄ ▅ ▆ ▇ █", g, " ") }
{
  out = ""; sum = 0
  for (i = 1; i <= NF; i++) if ($i != "") { out = out g[$i + 1]; sum += $i }
  print (sum == 0 ? "" : out); fflush()
}'
