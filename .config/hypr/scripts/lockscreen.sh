#!/usr/bin/env bash
# Don't use hyprlock-minimal.conf: its `path = screenshot` background renders
# a fully black lock screen here (fractional scale + hybrid Intel/NVIDIA).
#
# hyprlock.conf is a dashboard fed by lockscreen/lockdata.py. Its colours come
# from the current pywal palette, so write them first; weather and GitHub are
# refreshed in the background and fill in as soon as they arrive.
#
# It runs the locally patched hyprlock (scripts/hyprlock-build.sh: glass cards,
# animated backgrounds) when that build is installed and starts; otherwise the
# stock one, with the patched build's keys taken out of the config.
pgrep -x hyprlock >/dev/null && exit 0   # already locked

DATA="$HOME/.config/hypr/lockscreen/lockdata.py"
CACHE="$HOME/.cache/hyprlock"
CONF="$HOME/.config/hypr/hyprlock.conf"
PATCHED="$HOME/.local/lib/hyprlock/hyprlock"
mkdir -p "$CACHE"
JP="$HOME/.config/hypr/jp"
[ -e "${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode" ] && labels=lock-jp.conf || labels=lock-en.conf
ln -sfn "$JP/$labels" "$CACHE/labels.conf"

# Everything that has to be drawn before the lock shows, side by side: the
# colours and, in them, the quote; the grid and the placeholder cover (images
# show their file until their first reload, and the grid's is minutes away).
read -r width height < <(hyprctl monitors -j 2>/dev/null | jq -r '.[] | select(.focused) | "\(.width / .scale | floor) \(.height / .scale | floor)"')
[ "${width:-0}" -gt 0 ] 2>/dev/null || { width=1920; height=1200; }
{
    python3 "$DATA" colors > "$CACHE/colors.conf.tmp" &&
        mv "$CACHE/colors.conf.tmp" "$CACHE/colors.conf"
    python3 "$HOME/.config/hypr/lockscreen/quote.py" draw "$width" "$height" > "$CACHE/quote.conf.tmp" &&
        mv "$CACHE/quote.conf.tmp" "$CACHE/quote.conf"
} & drawing=$!
python3 "$DATA" gh gridimg >/dev/null 2>&1 & drawing="$drawing $!"
python3 "$DATA" art >/dev/null 2>&1 & drawing="$drawing $!"

# The right-hand column sits 40 px from the right edge of the focused monitor
# (300 px cards; text 18 px inside them).
# The cards' chroma rim follows the terminals' (SUPER+SHIFT+ALT+G).
[ -e "${XDG_RUNTIME_DIR:-/tmp}/terminal-glass-chroma.off" ] && chroma=0 || chroma=0.8
w=$((width - 322))
printf '$col1r = %d\n$col2 = %d\n$col2t = %d\n$chroma = %s\n' $((322 - width)) $((width - 340)) "$w" "$chroma" > "$CACHE/layout.conf"
# columns inside the right-hand cards
printf '$col2sb = %d\n$col2s1 = %d\n$col2s2 = %d\n$col2s3 = %d\n' $((w + 62)) $((w + 98)) $((w + 150)) $((w + 198)) >> "$CACHE/layout.conf"

# An animated wallpaper keeps playing behind the lock: `video` links to it.
wall=$(head -n1 "${XDG_STATE_HOME:-$HOME/.local/state}/hypr-wallpaper-parallax/wallpaper" 2>/dev/null)
case "${wall,,}" in
    *.gif|*.mp4|*.webm|*.mkv|*.mov) [ -f "$wall" ] && ln -sfn "$wall" "$CACHE/video" ;;
    *) rm -f "$CACHE/video" ;;
esac

# Decode it on the Intel GPU (HYPRLOCK_VAAPI, read by the patched hyprlock) if
# this very file has been seen to play that way; checked behind the first lock.
driver=/usr/lib/dri/iHD_drv_video.so
if [ -e "$CACHE/video" ] && [ -e "$driver" ]; then
    for n in /sys/class/drm/renderD*; do
        [ "$(cat "$n/device/vendor" 2>/dev/null)" = 0x8086 ] && node=/dev/dri/${n##*/} && break
    done
    key="$(stat -c '%n:%Y:%s' -- "$wall" "$driver" | md5sum) ${node:-}"
    if [ "$(cat "$CACHE/vaapi-ok" 2>/dev/null)" = "$key" ]; then
        export HYPRLOCK_VAAPI=$node
    elif [ -n "${node:-}" ]; then
        { nice -n 10 timeout 10 ffmpeg -v error -xerror -hwaccel vaapi -hwaccel_device "$node" -hwaccel_output_format vaapi \
            -i "$wall" -an -frames:v 5 -vf 'scale_vaapi=w=640:h=400:force_original_aspect_ratio=increase:format=nv12,hwdownload,format=nv12' \
            -f null - </dev/null >/dev/null 2>&1 && printf '%s\n' "$key" > "$CACHE/vaapi-ok"; } &
    fi
fi

# The desktop's copy is hidden while locked, so pause its decoder instead of
# decoding the video twice. Resumed on the way out, whatever happens.
daemon=$(pgrep -f 'python3 .*/wallpaper-parallax\.py$' | head -n1)
paused=$([ -n "$daemon" ] && pgrep -P "$daemon" -x ffmpeg)
if [ -n "$paused" ] && [ -e "$CACHE/video" ]; then
    kill -STOP $paused 2>/dev/null
else
    paused=""
fi

# Live numbers for the sci-fi cards, once a second while locked.
python3 "$HOME/.config/hypr/lockscreen/scifi.py" ai city datacore system music </dev/null >/dev/null 2>&1 &
feeder=$!

cleanup() {
    kill "$feeder" 2>/dev/null
    [ -n "$paused" ] && kill -CONT $paused 2>/dev/null
}
trap cleanup EXIT

for section in weather github calendar; do
    setsid -f python3 "$DATA" refresh "$section" </dev/null >/dev/null 2>&1
done

wait $drawing
if [ -x "$PATCHED" ] && "$PATCHED" --version >/dev/null 2>&1; then
    "$PATCHED" -c "$CONF"
else
    grep -vE '^\s*(video|video_fps|glass[a-z_]*|shader[a-z0-9_]*|audio_[a-z]*)\s*=' "$CONF" > "$CACHE/hyprlock-stock.conf"
    hyprlock -c "$CACHE/hyprlock-stock.conf"
fi
