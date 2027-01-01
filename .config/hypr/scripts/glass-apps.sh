#!/usr/bin/env bash
# The apps' half of the liquid glass: what only their own settings can change.
# config/terminal-glass.lua runs it on every switch (SUPER+ALT+G) and at login;
# the rest (which windows, which colours turn to glass) is in that file. All
# follow while they run, and off is exactly what they were without glass.
#
#   Zed      its theme goes clear (theme_overrides in settings.json)
#   Vesktop  its theme lays less black over the window (vesktop-glass.css)
#   Spotify  its backgrounds go to the one flat colour that turns to glass
#
#   glass-apps.sh [keys]     keys = the glass plugin can take that colour out
MARKER="${XDG_RUNTIME_DIR:-/tmp}/terminal-glass.on"
ZED="${ZED_SETTINGS:-$HOME/.config/zed/settings.json}"
XPUI="$(awk -F'= *' '/^spotify_path/ { print $2 }' "$HOME/.config/spicetify/config-xpui.ini" 2>/dev/null)"
XPUI="${SPOTIFY_XPUI:-${XPUI%/}/Apps/xpui}"
on=false; [ -e "$MARKER" ] && on=true

# Overrides for a theme that isn't in use do nothing, so off = another name. The
# pinned folder title would lie over the files when it is clear, so glass unpins it.
# Written in place: Zed watches the file.
if [ -f "$ZED" ]; then
    new=$(ON=$on perl -0pe '
        if ($ENV{ON} eq "true") { s/("theme_overrides":\s*\{\s*"[^"(]*?) \(glass off\)"/$1"/; s/("sticky_scroll":\s*)true/$1false/ }
        else                    { s/("theme_overrides":\s*\{\s*"[^"(]*?)"(\s*:)/$1 (glass off)"$2/; s/("sticky_scroll":\s*)false/$1true/ }' "$ZED")
    [ -n "$new" ] && [ "$new" != "$(cat "$ZED")" ] && printf '%s\n' "$new" > "$ZED"
fi

"$(dirname "$(readlink -f "$0")")/vesktop-wallpaper.sh" &

if [ -d "$XPUI/wallpaper-sync" ]; then
    glass=$on; [ "${1:-}" = keys ] || glass=false
    printf '{"glass": %s}\n' "$glass" > "$XPUI/wallpaper-sync/glass.json"
fi

# Without glass, Hyprland lets go of Spotify once it has repainted. It looks at the
# file every 0.4 s; one started before that version of its extension, every 2.
$on && exit 0
wait=0.9
if pid=$(pgrep -xo spotify); then
    started=$(( $(date +%s) - $(ps -o etimes= -p "$pid") ))
    [ "$started" -lt "$(stat -c %Y "$XPUI/extensions/dribbblish-dynamic.js" 2>/dev/null || echo 0)" ] && wait=2.6
    # on a workspace nobody sees it repaints about once a second
    seen=$(hyprctl monitors -j | jq -c '[.[] | .activeWorkspace.name, .specialWorkspace.name]')
    hyprctl clients -j | jq -e --argjson seen "$seen" 'any(.[]; (.class | test("^[Ss]potify$")) and (.workspace.name | IN($seen[])))' >/dev/null || wait=6
    sleep "$wait"
fi
hyprctl eval 'TerminalGlass.settle()' >/dev/null
