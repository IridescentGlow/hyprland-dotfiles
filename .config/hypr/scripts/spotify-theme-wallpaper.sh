#!/usr/bin/env bash
# On/off switch for "Spotify's Dribbblish colours follow the desktop wallpaper".
# The reverse direction (wallpaper follows the cover) is spotify-wallpaper-toggle.sh.
#
# DribbblishDynamic picks its accent (and its blurred backdrop) from an image
# with Vibrant -- normally the album cover. Its extension
# (~/.config/spicetify/Extensions/dribbblish-dynamic.js) polls
# wallpaper-sync/state.json in Spotify's xpui folder; this writes that file and
# a small copy of the wallpaper next to it, so Spotify restyles live.
#
#   spotify-theme-wallpaper.sh             flip it (SUPER+SHIFT+ALT+W)
#   spotify-theme-wallpaper.sh on|off      force a state
#   spotify-theme-wallpaper.sh sync [img]  wallpaper-sync.sh: new wallpaper, if on
#
# The choice is remembered across logins in ~/.local/state/spotify-theme-wallpaper/.
# A Spotify update (or `spicetify apply`) wipes the xpui folder; Spotify is
# then stock until the next toggle or wallpaper change.
. "$HOME/.config/hypr/jp/say.sh"   # say 日本語 English
set -u

STATE="${XDG_STATE_HOME:-$HOME/.local/state}/spotify-theme-wallpaper"
FLAG="$STATE/on"
SPOTIFY="$(awk -F'= *' '/^spotify_path/ { print $2 }' "$HOME/.config/spicetify/config-xpui.ini" 2>/dev/null)"
OUT="${SPOTIFY%/}/Apps/xpui/wallpaper-sync"

# state.json is what the extension polls: written whole, then moved into
# place, so it never reads half a file.
write_state() {
    printf '%s\n' "$1" > "$OUT/.state.json.tmp" && mv -f "$OUT/.state.json.tmp" "$OUT/state.json"
}

publish() {   # publish /path/to/wallpaper
    local wallpaper=$1 id
    [ -f "$wallpaper" ] || { echo "spotify-theme-wallpaper: no such file: $wallpaper" >&2; return 1; }
    # Small is plenty: Vibrant samples it and the backdrop is blurred by 50px.
    magick "$wallpaper" -resize '960x600^' -gravity center -extent 960x600 -strip -quality 85 \
        "jpeg:$OUT/.wallpaper.jpg.tmp" \
        || { echo "spotify-theme-wallpaper: magick failed on $wallpaper" >&2; return 1; }
    mv -f "$OUT/.wallpaper.jpg.tmp" "$OUT/wallpaper.jpg"
    id=$(sha1sum "$OUT/wallpaper.jpg" | cut -c1-12)   # the extension reloads when this changes
    write_state "{\"mode\": \"wallpaper\", \"id\": \"$id\"}"
}

current_wallpaper() { readlink -f "$HOME/.cache/wal/current_wallpaper" 2>/dev/null; }

if [ ! -d "${OUT%/wallpaper-sync}" ]; then
    # Spotify isn't spicetified (or isn't installed): nothing to theme.
    [ "${1:-toggle}" = sync ] && exit 0
    notify-send -t 2500 "Spotify theme" "No Spicetify xpui folder at ${OUT%/wallpaper-sync}"
    exit 1
fi
mkdir -p "$OUT" "$STATE"

case "${1:-toggle}" in
    sync)
        [ -e "$FLAG" ] || exit 0
        publish "${2:-$(current_wallpaper)}"
        exit ;;
    on)  want=on ;;
    off) want=off ;;
    toggle) if [ -e "$FLAG" ]; then want=off; else want=on; fi ;;
    *) echo "usage: $0 [toggle|on|off|sync [image]]" >&2; exit 2 ;;
esac

if [ "$want" = on ]; then
    publish "$(current_wallpaper)" || exit 1
    touch "$FLAG"
    msg="$(say "壁紙の色に連動" "Colours follow the wallpaper")"
else
    rm -f "$FLAG" "$OUT/wallpaper.jpg"
    write_state '{"mode": "cover"}'
    msg="$(say "ジャケットの色に連動" "Colours follow the album art")"
fi
notify-send -t 1500 "$(say "音楽の配色" "Spotify theme")" "$msg"
