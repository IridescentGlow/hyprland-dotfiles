#!/usr/bin/env bash
# cybervis-clean (single-colour matrix rain) coloured from the wallpaper. The
# colour file is refreshed -- and running instances nudged with SIGUSR2 -- by
# wallpaper-sync.sh, so the rain changes colour when the wallpaper does.
export CYBERVIS_RGB_FILE="${XDG_RUNTIME_DIR:-/tmp}/cybervis-accent"
"$HOME/.config/hypr/scripts/wal-accent.py" > "$CYBERVIS_RGB_FILE"
exec "$HOME/.local/bin/cybervis-clean" "$@"
