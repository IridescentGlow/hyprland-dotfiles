#!/usr/bin/env bash
# Builds the liquid wallpaper renderer for wallpaper-parallax.py, which falls
# back to drawing without the pointer effect if it is missing.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
out="$HOME/.local/lib/hypr/liquid-wallpaper.so"
mkdir -p "$(dirname "$out")"
gcc -O2 -Wall -Wextra -fPIC -shared liquid.c -o "$out.new" $(pkg-config --cflags --libs epoxy) -lm
mv "$out.new" "$out"
echo "installed $out"
