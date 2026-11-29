#!/bin/bash
# Writes ~/.cache/wal/colors-rofi-alpha.rasi from the current pywal palette:
# translucent panel colours, plus @color0..@color15 (pywal's own rofi theme
# doesn't define those, so config.rasi can't reference them otherwise).
COLORS=~/.cache/wal/colors
BG=$(sed -n '1p' "$COLORS" | sed 's/#//')
R=$((16#${BG:0:2}))
G=$((16#${BG:2:2}))
B=$((16#${BG:4:2}))

{
    echo '* {'
    echo "    bg-col-alpha: rgba($R, $G, $B, 60%);"
    echo "    bg-col-input: rgba($R, $G, $B, 55%);"
    echo "    bg-col-window: rgba($R, $G, $B, 92%);"
    i=0
    while read -r c; do
        echo "    color$i: $c;"
        i=$((i + 1))
    done < "$COLORS"
    echo '}'
} > ~/.cache/wal/colors-rofi-alpha.rasi.tmp && \
    mv ~/.cache/wal/colors-rofi-alpha.rasi.tmp ~/.cache/wal/colors-rofi-alpha.rasi
