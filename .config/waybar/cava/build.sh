#!/usr/bin/env bash
# Builds the visualiser module to ~/.local/lib/waybar/cava.so (config.jsonc,
# "cffi/cava"). Only needed again after editing cava.c, or if a Waybar update
# changes its module interface. Restart Waybar afterwards.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
dest="$HOME/.local/lib/waybar"
mkdir -p "$dest"
# shellcheck disable=SC2046 # word splitting wanted
cc -O2 -Wall -shared -fPIC -o "$dest/cava.so.new" cava.c $(pkg-config --cflags --libs gtk+-3.0) -lm
mv "$dest/cava.so.new" "$dest/cava.so"
echo "installed $dest/cava.so"
