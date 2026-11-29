#!/usr/bin/env bash
# Give kitty windows that are on the LG TV a smaller font; never touch laptop terminals.
#
# Uses kitty remote control (the per-process socket from kitty.conf `listen_on`)
# plus Hyprland's own client/monitor info. Live only: no config is edited and no
# terminal is restarted - the shell and whatever runs in it just see a resize.
#
#   tv-kitty-font.sh [apply] [SIZE]   TV kitty windows -> SIZE pt (default 8; kitty.conf is 9)
#   tv-kitty-font.sh reset            TV kitty windows -> the font_size from kitty.conf
#   tv-kitty-font.sh status           every kitty window: monitor, grid size, whether it is a TV one
#
# Run it after opening new terminals on the TV (they start at the shared 9pt).
set -euo pipefail

TV_OUTPUT="HDMI-A-1"
DEFAULT_SIZE="8"

cmd="${1:-apply}"; size="${2:-$DEFAULT_SIZE}"
[[ $cmd =~ ^[0-9]+(\.[0-9]+)?$ ]] && { size="$cmd"; cmd="apply"; }
case $cmd in apply|reset|status) ;; *) echo "usage: ${0##*/} [apply [SIZE]|reset|status]" >&2; exit 2;; esac
[[ $size =~ ^[0-9]+(\.[0-9]+)?$ ]] && awk -v s="$size" 'BEGIN{exit !(s>=5 && s<=20)}' \
    || { echo "SIZE must be a number between 5 and 20 (got '$size')" >&2; exit 2; }

tv_id=$(hyprctl monitors -j | jq -r --arg o "$TV_OUTPUT" '.[] | select(.name==$o) | .id')
[[ -n $tv_id ]] || { echo "$TV_OUTPUT is not connected" >&2; exit 1; }

changed=0
while read -r pid mon; do
    sock="unix:/tmp/kitty-socket-$pid"
    grid=$(kitty @ --to "$sock" ls 2>/dev/null | jq -r '.[0].tabs[0].windows[0] | "\(.columns)x\(.lines)"') || grid="no socket"
    if [[ $mon == "$tv_id" ]]; then where="TV    "; else where="laptop"; fi
    if [[ $mon == "$tv_id" && $cmd != status ]]; then
        if [[ $cmd == apply ]]; then target="$size"; else target="0"; fi   # 0 = configured size
        if kitty @ --to "$sock" set-font-size "$target" 2>/dev/null; then
            changed=$((changed + 1)); sleep 0.3
            grid="$grid -> $(kitty @ --to "$sock" ls | jq -r '.[0].tabs[0].windows[0] | "\(.columns)x\(.lines)"')"
        else
            grid="$grid (set-font-size FAILED)"
        fi
    fi
    printf '%-7s pid %-8s %s\n' "$where" "$pid" "$grid"
done < <(hyprctl clients -j | jq -r '.[] | select(.class=="kitty") | "\(.pid) \(.monitor)"')

if [[ $cmd != status ]]; then
    msg="$cmd: $changed TV terminal(s) updated; laptop terminals untouched"
    echo "$msg"
    # started from a keybind there is no terminal to print to
    if [[ ! -t 1 ]] && command -v notify-send >/dev/null; then notify-send "TV terminals" "$msg" -t 1500; fi
fi
