#!/usr/bin/env bash
# Wallswitch launcher: indexes the wallpaper folders, renders any missing
# thumbnails, then opens the Quickshell carousel on the focused monitor.
# Running it while the carousel is open closes it (so one key toggles it).
#
# Choosing a wallpaper hands off to ~/.config/hypr/scripts/wallpaper-sync.sh,
# the single entry point that also re-themes wal, waybar, kitty, etc.
set -u

CONFIG=wallswitch
DIRS=(
    "$HOME/Pictures/wallpapers/wallpapers"
    "$HOME/Pictures/system/ultra-wide-wallpapers"
)
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/wallswitch"
INDEX="${XDG_RUNTIME_DIR:-/tmp}/wallswitch.tsv"

# Toggle: close a carousel that's already open (with its fade-out; killing it
# is the fallback). `qs list -j` prints plain text when nothing is running.
if qs list -c "$CONFIG" -j 2>/dev/null | jq -e 'length > 0' >/dev/null 2>&1; then
    qs ipc -c "$CONFIG" call wallswitch close >/dev/null 2>&1 || qs kill -c "$CONFIG"
    exit 0
fi

mkdir -p "$CACHE"

# path<TAB>thumb, one per wallpaper. The thumb name hashes path+mtime+size,
# so editing or replacing a wallpaper renders a fresh thumbnail.
for dir in "${DIRS[@]}"; do
    [ -d "$dir" ] || continue
    find "$dir" -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' \
        -o -iname '*.png' -o -iname '*.webp' -o -iname '*.gif' \) -print0 | sort -z |
    while IFS= read -r -d '' f; do
        key=$(stat -c '%n:%Y:%s' -- "$f" | md5sum | cut -c1-16)
        printf '%s\t%s\n' "$f" "$CACHE/$key.jpg"
    done
done > "$INDEX"

if [ ! -s "$INDEX" ]; then
    notify-send "Wallswitch" "No wallpapers found" -t 2000
    exit 1
fi

# Render missing thumbnails in parallel. 900px tall is enough for the hero
# card; [0] takes the first frame of a gif. Written via a temp file so an
# interrupted run never leaves a half-written thumbnail behind.
awk -F'\t' '{ print $1 "\t" $2 }' "$INDEX" |
while IFS=$'\t' read -r src thumb; do
    [ -s "$thumb" ] || printf '%s\0%s\0' "$src" "$thumb"
done | xargs -0 -r -n2 -P"$(nproc)" sh -c \
    'magick -quiet "$0[0]" -auto-orient -resize x900\> -strip -quality 90 "$1.tmp.jpg" && mv "$1.tmp.jpg" "$1"'

# Drop thumbnails of wallpapers that no longer exist.
find "$CACHE" -maxdepth 1 -name '*.jpg' -print0 |
    grep -zvxFf <(cut -f2 "$INDEX") | xargs -0 -r rm -f

# Pre-scale every wallpaper for the parallax daemon in the background, so
# applying one never waits on a full-resolution decode (only new or changed
# wallpapers actually do any work).
cut -f1 "$INDEX" | tr '\n' '\0' | nice -n 10 xargs -0 \
    "$HOME/.config/hypr/scripts/wallpaper-parallax.py" --warm >/dev/null 2>&1 &

WALLSWITCH_INDEX="$INDEX" \
WALLSWITCH_CURRENT="$(readlink -f "$HOME/.cache/wal/current_wallpaper" 2>/dev/null)" \
WALLSWITCH_MONITOR="$(hyprctl monitors -j 2>/dev/null | jq -r '.[] | select(.focused) | .name')" \
    exec qs -c "$CONFIG" -n -d
