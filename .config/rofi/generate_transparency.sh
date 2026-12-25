#!/bin/bash
# Writes ~/.cache/wal/colors-rofi-alpha.rasi from the current pywal palette:
# translucent panel colours, plus @color0..@color15 (pywal's own rofi theme
# doesn't define those, so config.rasi can't reference them otherwise).
#
# While the terminals' liquid glass is on (SUPER+ALT+G) the apps panel is glass
# too: HyprGlass draws it, so rofi's own background nearly disappears. The
# border (a colour from the wallpaper) stays. terminal-glass.lua reruns this on every switch.
COLORS=~/.cache/wal/colors
BG=$(sed -n '1p' "$COLORS" | sed 's/#//')
R=$((16#${BG:0:2}))
G=$((16#${BG:2:2}))
B=$((16#${BG:4:2}))

if [ -e "${XDG_RUNTIME_DIR:-/tmp}/terminal-glass.on" ]; then
    PANEL=5; INPUT=22; BORDER=3
else
    PANEL=60; INPUT=55; BORDER=3
fi

{
    echo '* {'
    echo "    bg-col-alpha: rgba($R, $G, $B, $PANEL%);"
    echo "    bg-col-input: rgba($R, $G, $B, $INPUT%);"
    echo "    panel-border: ${BORDER}px;"
    echo "    bg-col-window: rgba($R, $G, $B, 92%);"
    i=0
    while read -r c; do
        echo "    color$i: $c;"
        i=$((i + 1))
    done < "$COLORS"
    echo '}'
} > ~/.cache/wal/colors-rofi-alpha.rasi.tmp && \
    mv ~/.cache/wal/colors-rofi-alpha.rasi.tmp ~/.cache/wal/colors-rofi-alpha.rasi
