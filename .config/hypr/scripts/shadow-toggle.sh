#!/usr/bin/env bash

. "$HOME/.config/hypr/jp/say.sh"   # say 日本語 English

CURRENT=$(hyprctl getoption decoration:shadow:enabled -j | jq '.bool')

if [ "$CURRENT" = "true" ]; then
    NEW=false
    STATE="$(say "オフ" "disabled")"
else
    NEW=true
    STATE="$(say "オン" "enabled")"
fi

hyprctl eval "hl.config({ decoration = { shadow = { enabled = $NEW } } })"
notify-send "$(say "影" "Shadows")" "$STATE" -t 800
