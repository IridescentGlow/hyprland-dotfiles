#!/usr/bin/env bash
# nmtui as a floating dialog: newt's full-screen backdrop and its shadow are
# drawn in the terminal's own background (~/.config/newt/colors), and this
# kitty's background is fully see-through (config/windows.lua, class nmtui).
export NEWT_COLORS_FILE="$HOME/.config/newt/colors"
exec kitty --class nmtui --title nmtui -o background_opacity=0 -o background_blur=0 -o background_image=none \
    -o listen_on=none -o cursor_trail=0 nmtui
