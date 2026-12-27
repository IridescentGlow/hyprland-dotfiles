#!/usr/bin/env bash
# Japanese text across the desktop. SUPER+ALT+J. It stands alone where an icon,
# a number or the place says the rest; next to English where that must be read.
#
#   jp.sh [toggle|on|off]   switch it, everywhere
#   jp.sh apply             put the current state back in place (after editing labels)
#   jp.sh status
#
# On = the file ~/.local/state/jp-mode exists. Two kinds of place read it:
#   themselves, each time they start: the lock screen, the splash, the prompt,
#     the wallpaper switcher, yazi, and every script's notifications (say.sh)
#   through this script, which points <app>/labels.* at labels-jp.* or
#     labels-en.*: waybar, rofi, wlogout, fastfetch, kitty (open ones too); and
#     edits swaync, btop's clock, Vesktop (live), Spotify (live) and Firefox's
#     New Tab (its next start)
# Fonts: Dela Gothic One for large text, Noto Sans CJK JP Black for small.
set -u
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
CONF="$HOME/.config"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}"
MARK="$STATE/jp-mode"

apply() {
    local m=en; [ -e "$MARK" ] && m=jp
    ln -sfn "labels-$m.jsonc" "$CONF/waybar/labels.jsonc"
    ln -sfn "labels-$m.rasi"  "$CONF/rofi/labels.rasi"
    ln -sfn "layout-$m"       "$CONF/wlogout/layout"
    ln -sfn "config-$m.jsonc" "$CONF/fastfetch/config.jsonc"
    ln -sfn "labels-$m.conf"  "$CONF/kitty/labels.conf"
    if [ $m = jp ]; then ln -sfn style-jp.css "$CONF/wlogout/style.css"; else rm -f "$CONF/wlogout/style.css"; fi

    # terminals already open, except those started with a picture of their own
    local sock pid image=none; [ $m = jp ] && image="$CONF/kitty/margin-jp.png"
    for sock in /tmp/kitty-socket-*; do
        pid=${sock##*-}
        [ -S "$sock" ] && [ -r "/proc/$pid/cmdline" ] || continue
        grep -qa 'background_image=' "/proc/$pid/cmdline" && continue
        timeout 2 kitty @ --to "unix:$sock" set-background-image --all --configured --layout clamped "$image" >/dev/null 2>&1 &
    done

    local clock=%X; [ $m = jp ] && clock=%H時%M分
    sed -i --follow-symlinks "s/^clock_format = .*/clock_format = \"$clock\"/" "$CONF/btop/btop.conf"

    # swaync: written in place, and only these three strings
    local title="Notifications" clear="󰎟 Clear" empty="No Notifications"
    [ $m = jp ] && { title="通知"; clear="󰎟 消去"; empty="通知なし"; }
    local tmp; tmp=$(mktemp)
    jq --arg t "$title" --arg c "$clear" --arg e "$empty" '.["text-empty"] = $e | .["widget-config"].title.text = $t | .["widget-config"].title["button-text"] = $c' \
        "$CONF/swaync/config.json" > "$tmp" && [ -s "$tmp" ] && cat "$tmp" > "$CONF/swaync/config.json"
    rm -f "$tmp"
    pgrep -x swaync >/dev/null && swaync-client -R >/dev/null 2>&1

    python3 "$HERE/css.py" "$m"
    # Spotify's extension polls this folder (see spotify-theme-wallpaper.sh)
    local sp; sp="$(awk -F'= *' '/^spotify_path/ { print $2 }' "$CONF/spicetify/config-xpui.ini" 2>/dev/null)"
    sp="${sp%/}/Apps/xpui/wallpaper-sync"
    [ -d "$sp" ] && printf '{"jp": %s}\n' "$([ $m = jp ] && echo true || echo false)" > "$sp/jp.json"

    # the splash scenes, so the next one starts at once
    [ -f "$CONF/fastfetch/splash/splash.py" ] && \
        setsid -f nice -n 10 python3 "$CONF/fastfetch/splash/splash.py" prerender </dev/null >/dev/null 2>&1

    pkill -USR2 -x waybar       # reloads its config and style in place
    return 0
}

case "${1:-toggle}" in
    toggle) if [ -e "$MARK" ]; then want=off; else want=on; fi ;;
    on|off) want=$1 ;;
    apply)  apply; exit ;;
    status) [ -e "$MARK" ] && echo on || echo off; exit ;;
    *)      sed -n '2,7s/^# \{0,1\}//p' "$0" >&2; exit 2 ;;
esac
mkdir -p "$STATE"
if [ $want = on ]; then touch "$MARK"; else rm -f "$MARK"; fi
apply
sleep 0.6      # a notification sent while swaync reloads is lost
if [ $want = on ]; then notify-send -t 1800 "日本語モード" "オン"
else notify-send -t 1800 "Japanese text" "Off"; fi
