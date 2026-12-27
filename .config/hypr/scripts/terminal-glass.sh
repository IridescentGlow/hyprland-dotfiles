#!/usr/bin/env bash
# Liquid-glass terminals on/off (SUPER+ALT+G).
#
# Hyprland's half (HyprGlass, or acrylic blur without it; the terminal
# rim/rounding rule) lives in config/terminal-glass.lua; this flips it and does
# kitty's half: the terminal's own background opacity, which only kitty can
# change. Sockets come from `listen_on` in kitty.conf, one per kitty process
# (plus the now-playing one).
#
#   terminal-glass.sh [toggle]    flip it (the keybind does this)
#   terminal-glass.sh on|off      force a state
#   terminal-glass.sh kitty PID   glass opacity for one new terminal
#                                 (Hyprland calls this when one opens)
#   terminal-glass.sh chroma [toggle|on|off]
#                                 the glass's chroma rim (SUPER+SHIFT+ALT+G)
. "$HOME/.config/hypr/jp/say.sh"   # say 日本語 English
set -u

GLASS_OPACITY=0.15      # HyprGlass dims and tints the backdrop itself
FALLBACK_OPACITY=0.35   # acrylic blur needs more of kitty's background for text
MARKER="${XDG_RUNTIME_DIR:-/tmp}/terminal-glass.on"   # written by terminal-glass.lua while on
CHROMA_OFF="${XDG_RUNTIME_DIR:-/tmp}/terminal-glass-chroma.off"   # likewise, while the rim is off
KITTY_CONF="$HOME/.config/kitty/kitty.conf"
SOCKETS="${TERMINAL_GLASS_SOCKETS:-/tmp/kitty-socket-* /tmp/kitty-now-playing}"

# what kitty.conf asks for, so "off" puts terminals back exactly there
normal_opacity() { awk '$1 == "background_opacity" { v = $2 } END { print v ? v : 1 }' "$KITTY_CONF"; }

set_opacity() {   # set_opacity OPACITY SOCKET...
    local opacity=$1 sock; shift
    for sock in "$@"; do
        [ -S "$sock" ] || continue   # left behind by a dead kitty
        timeout 2 kitty @ --to "unix:$sock" set-background-opacity --all "$opacity" >/dev/null 2>&1 &
    done
    wait
}

# a paused or missing plugin has no hyprctl command: "unknown request"
plugin_loaded() { hyprctl hyprglass status 2>/dev/null | grep -q '^hyprglass'; }
glass_opacity() { if plugin_loaded; then echo "$GLASS_OPACITY"; else echo "$FALLBACK_OPACITY"; fi; }

case "${1:-toggle}" in
    kitty)
        sock="/tmp/kitty-socket-${2:?usage: terminal-glass.sh kitty PID}"
        for _ in $(seq 20); do [ -S "$sock" ] && break; sleep 0.1; done   # kitty may map before it listens
        set_opacity "$(glass_opacity)" "$sock"
        exit 0 ;;
    chroma)
        case "${2:-toggle}" in
            on)     chroma=true ;;
            off)    chroma=false ;;
            toggle) if [ -e "$CHROMA_OFF" ]; then chroma=true; else chroma=false; fi ;;
            *) echo "usage: terminal-glass.sh chroma [toggle|on|off]" >&2; exit 2 ;;
        esac
        if ! out=$(hyprctl eval "assert(TerminalGlass.set_chroma($chroma), 'needs HyprGlass with the chroma_warp patch: run scripts/hyprglass-build.sh')") || [ "$out" != ok ]; then
            notify-send "Glass chroma rim" "${out##*: }" -u critical -t 4000
            echo "terminal-glass: $out" >&2
            exit 1
        fi
        state=$([ "$chroma" = true ] && say オン on || say オフ off)
        [ "$chroma" = true ] && [ ! -e "$MARKER" ] && state="on (shows once glass is on)"
        notify-send "$(say "硝子の虹彩" "Glass chroma rim")" "$state" -t 1200
        exit 0 ;;
    on)     want=true ;;
    off)    want=false ;;
    toggle) if [ -e "$MARKER" ]; then want=false; else want=true; fi ;;
    *) echo "usage: terminal-glass.sh [toggle|on|off|kitty PID|chroma [toggle|on|off]]" >&2; exit 2 ;;
esac

if ! out=$(hyprctl eval "TerminalGlass.set($want)") || [ "$out" != ok ]; then
    notify-send "Terminal glass" "Hyprland refused: $out" -u critical -t 3000
    echo "terminal-glass: $out" >&2
    exit 1
fi

# shellcheck disable=SC2086 # $SOCKETS is a glob
if [ "$want" = true ]; then
    if plugin_loaded; then
        set_opacity "$GLASS_OPACITY" $SOCKETS
        notify-send "$(say "液体硝子" "Terminal glass")" "$(say "オン" "on")" -t 800
    else
        set_opacity "$FALLBACK_OPACITY" $SOCKETS
        notify-send "Terminal glass" "on (acrylic: HyprGlass isn't loaded, run scripts/hyprglass-build.sh)" -t 4000
    fi
else
    set_opacity "$(normal_opacity)" $SOCKETS
    notify-send "$(say "液体硝子" "Terminal glass")" "$(say "オフ" "off")" -t 800
fi
