#!/usr/bin/env bash
# The apps' half of the liquid glass: what only their own settings can change.
# config/terminal-glass.lua runs it on every switch (SUPER+ALT+G) and at login;
# the rest (which windows, which colours turn to glass) is in that file. The
# app follows while it runs, and off is exactly what it was without glass.
#
#   Zed      its theme goes clear (theme_overrides in settings.json)
MARKER="${XDG_RUNTIME_DIR:-/tmp}/terminal-glass.on"
ZED="${ZED_SETTINGS:-$HOME/.config/zed/settings.json}"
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
