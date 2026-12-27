#!/usr/bin/env bash
# The single entry point for changing the wallpaper.
#
# Everything that reacts to the wallpaper is refreshed here, in one place, so
# no caller can accidentally change the image without also updating the theme:
#
#   parallax surface -> what you actually see (wipes to the new image); it is
#                       the only wallpaper layer
#   current_wallpaper-> the symlink rofi shows in its left-hand pane
#   wal              -> regenerates ~/.cache/wal/* (waybar, rofi, kitty, ...)
#   kitty            -> every open kitty gets the palette as its *default*, so
#                       programs that reset the terminal (pipes.sh, `reset`)
#                       come back to the new colours, not the ones kitty
#                       started with
#   waybar           -> restarted so it picks up the regenerated CSS
#
# Usage: wallpaper-sync.sh /path/to/image
. "$HOME/.config/hypr/jp/say.sh"   # say 日本語 English
set -u

WALLPAPER="${1:-}"
SCRIPTS="$HOME/.config/hypr/scripts"
RUNTIME="${XDG_RUNTIME_DIR:-/tmp}"

if [ -z "$WALLPAPER" ]; then
    echo "usage: wallpaper-sync.sh /path/to/image" >&2
    exit 2
fi

# Resolve to an absolute path; rofi and wal both need a real file.
WALLPAPER="$(readlink -f -- "$WALLPAPER")"
if [ ! -f "$WALLPAPER" ]; then
    notify-send "Wallpaper not found" "$WALLPAPER" -u critical -t 3000
    echo "wallpaper-sync: no such file: $WALLPAPER" >&2
    exit 1
fi

# ---- 1. the visible wallpaper -------------------------------------------
# Straight away, before the lock: the wipe never waits for a previous run's
# re-theming. The parallax surface is the only wallpaper layer; it restores
# its own image at login.
"$SCRIPTS/wallpaper-parallax.py" --set "$WALLPAPER"

# Remember the newest request. A run that is no longer the newest by the time
# it gets the lock skips the theming -- the newer run will do it -- so quick
# successive picks always end with the last one's palette, and don't queue
# up a full re-theme each.
REQUEST="$RUNTIME/wallpaper-sync.latest"
printf '%s\n' "$WALLPAPER" > "$REQUEST"

# One theming run at a time, so the palette files are never written by two
# runs at once.
exec 9>"$RUNTIME/wallpaper-sync.lock"
flock -w 60 9 || { echo "wallpaper-sync: another run is stuck" >&2; exit 1; }
[ "$(cat "$REQUEST" 2>/dev/null)" = "$WALLPAPER" ] || exit 0

# ---- 2. colours ----------------------------------------------------------
# A GIF or video is themed from one frame: wal, rofi and the browser/Spotify
# backdrops below all want a still image. A layered wallpaper's file is
# already its flattened preview.
#
# Each animated wallpaper gets its OWN frame file: wal caches a palette per
# image *path*, so one shared frame file made every GIF after the first come
# back with that first GIF's colours (and the terminals never changed).
mkdir -p "$HOME/.cache/wal/frames"
THEME="$WALLPAPER"
case "${WALLPAPER,,}" in
    *.gif|*.mp4|*.webm|*.mkv|*.mov)
        key=$(stat -c '%n:%Y:%s' -- "$WALLPAPER" | md5sum | cut -c1-16)
        THEME="$HOME/.cache/wal/frames/$key.png"
        if [ ! -s "$THEME" ]; then
            case "${WALLPAPER,,}" in
                *.gif) magick "${WALLPAPER}[0]" "$THEME.tmp.png" ;;
                # a second in, past any fade-in from black
                *) ffmpeg -v error -ss 1 -i "$WALLPAPER" -frames:v 1 -y "$THEME.tmp.png" ;;
            esac && mv "$THEME.tmp.png" "$THEME"
        fi
        if [ ! -s "$THEME" ]; then
            notify-send "Wallpaper" "cannot read a frame of $(basename "$WALLPAPER")" -u critical -t 3000
            exit 1
        fi
        # keep the newest 40 frames
        ls -1t "$HOME/.cache/wal/frames/"*.png 2>/dev/null | tail -n +41 | xargs -r rm -f ;;
esac

# rofi's left pane renders this symlink directly.
ln -sfn "$THEME" "$HOME/.cache/wal/current_wallpaper"

# rofi has no background-position, so it always anchors an image at the left
# edge -- which on an ultrawide means you only ever see the far left of it.
# Pre-crop a centred slice instead, so the middle of the wallpaper shows.
#
# The slice is deliberately a little TALLER than the pane's 350:494 aspect.
# config.rasi scales it with `width`, so it fills the pane horizontally and
# overflows vertically (cropped). If it were shorter, scaling to width would
# leave a vertical gap and rofi tiles gaps -- which is what made the image
# look duplicated.
#
# Runs alongside wal (it only needs the image). jpeg:size lets libjpeg decode
# a huge JPEG straight at a fraction of its size instead of all of it.
magick -define jpeg:size=1400x2060 "$THEME" -resize 700x1030^ -gravity center \
    -extent 700x1030 "$HOME/.cache/wal/rofi-wallpaper.png" 2>/dev/null &

# Regenerates ~/.cache/wal/{colors,colors-waybar.css,colors-rofi-dark.rasi,...}
# -n skips setting the desktop wallpaper (we already did that ourselves).
if ! wal -i "$THEME" -n -q; then
    notify-send "pywal failed" "$(basename "$WALLPAPER")" -u critical -t 3000
    echo "wallpaper-sync: wal failed on $WALLPAPER" >&2
    exit 1
fi

# ---- 3. everything that reads those colours ------------------------------
# These only read the regenerated palette and don't depend on each other, so
# they run concurrently; the run (and the lock) ends when all have finished.

# rofi's translucent panel colours, derived from the new palette.
[ -x "$HOME/.config/rofi/generate_transparency.sh" ] && \
    "$HOME/.config/rofi/generate_transparency.sh" &

# wal only recolours open terminals *live* (escape sequences). A terminal
# reset -- which pipes.sh does, as does `reset` -- throws live changes away and
# falls back to the palette kitty started with. --configured moves that
# baseline too. Sockets come from `listen_on` in kitty.conf; ones left behind
# by dead processes simply fail and are skipped.
for sock in /tmp/kitty-socket-*; do
    [ -S "$sock" ] || continue
    timeout 3 kitty @ --to "unix:$sock" set-colors --all --configured \
        "$HOME/.cache/wal/colors-kitty.conf" >/dev/null 2>&1 &
done

# fastfetch splash: recolour the classic frames, then pre-render every splash
# scene for the new palette so the next `splash` starts instantly. That part
# is detached (setsid -f): it takes a few seconds and nothing waits on it.
# Splashes already playing recolour themselves.
{
    [ -f "$HOME/.config/fastfetch/recolor_frames.py" ] && \
        python3 "$HOME/.config/fastfetch/recolor_frames.py" >/dev/null 2>&1
    [ -f "$HOME/.config/fastfetch/splash/splash.py" ] && \
        setsid -f nice -n 10 python3 "$HOME/.config/fastfetch/splash/splash.py" prerender \
            </dev/null >/dev/null 2>&1 9>&-
} &

[ -x "$SCRIPTS/btop-pywal-theme.sh" ] && "$SCRIPTS/btop-pywal-theme.sh" &

# Hyprland's active window border, from colour 5 of the new palette.
BORDER_COLOR=$(sed -n '5p' "$HOME/.cache/wal/colors" | tr -d '#')
if [ -n "$BORDER_COLOR" ]; then
    hyprctl eval "hl.config({ general = { col = { active_border = 'rgb($BORDER_COLOR)' } } })" >/dev/null &
fi

# Running cava / cybervis dashboards pick up the new palette live.
{
    "$SCRIPTS/wal-accent.py" > "$RUNTIME/cybervis-accent"
    pkill -USR2 -x cybervis-clean 2>/dev/null
    pkill -USR2 -f 'bash .*neo-wal.sh' 2>/dev/null
} &
"$SCRIPTS/cava-eq.sh" --regen 9>&- &

# Firefox (Pywalfox extension) re-reads the new palette, if installed.
command -v pywalfox >/dev/null && timeout 5 pywalfox update >/dev/null 2>&1 9>&- &

# Vesktop's theme background becomes the new wallpaper. It restyles live from
# its QuickCSS file, so nothing needs restarting.
[ -x "$SCRIPTS/vesktop-wallpaper.sh" ] && "$SCRIPTS/vesktop-wallpaper.sh" "$THEME" &

# Firefox's New Tab / Home page background. Firefox only loads it at startup,
# so a running Firefox shows it from its next start.
[ -x "$SCRIPTS/firefox-wallpaper.sh" ] && "$SCRIPTS/firefox-wallpaper.sh" "$THEME" &

# Spotify's Dribbblish colours, when they follow the wallpaper (SUPER+SHIFT+ALT+W).
# Live: the theme's extension polls for it.
[ -x "$SCRIPTS/spotify-theme-wallpaper.sh" ] && "$SCRIPTS/spotify-theme-wallpaper.sh" sync "$THEME" &

# The palette's strongest hue, brightened: waybar's visualiser (@bright).
bright="$HOME/.cache/wal/colors-bright.css"
python3 "$HOME/.config/hypr/lockscreen/lockdata.py" barcss > "$bright.tmp" && mv "$bright.tmp" "$bright"

# waybar reads its CSS only at startup, so it has to be restarted.
"$SCRIPTS/waybar-restart.sh" &

wait
notify-send "$(say "壁紙を変更" "Wallpaper updated")" "$(basename "$WALLPAPER")" -t 1500
