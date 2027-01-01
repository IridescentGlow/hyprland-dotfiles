#!/usr/bin/env bash
# Make Vesktop's theme background follow the wallpaper -- or get out of the way.
#
# Called by wallpaper-sync.sh. Writes a managed block into Vesktop's QuickCSS;
# Vesktop watches that file and restyles live, so no restart is needed.
#
# Two modes, remembered in $STATE_DIR/mode (default: image):
#
#   image        the wallpaper is inlined as the theme background.
#   transparent  no background at all. The window is see-through, so the real
#                wallpaper shows through, blurred by Hyprland exactly like
#                kitty. Needs Vencord's `transparent` setting (a restart, done
#                once and harmless to leave on in image mode).
#
# The block overrides the background variable of whichever theme is enabled:
#   --app-bg            Translucence
#   --background-image  ClearVision
#
# Why a data: URI in image mode: Discord's page can't load file:// images, and
# vesktop:// only serves Vesktop's own bundled files. So the wallpaper is
# cropped to the screen's shape (themes draw it `cover` + `center`, so the
# centre slice of an ultrawide is what you'd see anyway) and inlined as a
# small JPEG.
#
# While liquid glass is on (SUPER+ALT+G) neither applies: the window goes
# see-through and lighter (vesktop-glass.css). glass-apps.sh runs this on every
# switch; off puts back the mode you had.
#
# Anything you type in QuickCSS outside the markers is left alone.
#
# Usage:
#   vesktop-wallpaper.sh [/path/to/image]                apply in the current mode
#   vesktop-wallpaper.sh --mode image|transparent [img]  switch mode, then apply
# The image defaults to the current wallpaper (~/.cache/wal/current_wallpaper).
set -u

QUICKCSS="${VESKTOP_QUICKCSS:-$HOME/.config/vesktop/settings/quickCss.css}"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/vesktop-wallpaper"
WIDTH=1920
HEIGHT=1200   # internal screen is 16:10; 'cover' trims further if the window is narrower

if [ "${1:-}" = "--mode" ]; then
    case "${2:-}" in
        image|transparent) ;;
        *) echo "usage: vesktop-wallpaper.sh [--mode image|transparent] [/path/to/image]" >&2; exit 2 ;;
    esac
    mkdir -p "$STATE_DIR" && printf '%s\n' "$2" > "$STATE_DIR/mode"
    shift 2
fi
MODE="$(cat "$STATE_DIR/mode" 2>/dev/null || true)"
[ "$MODE" = transparent ] || MODE=image
GLASS_CSS="$(dirname "$(readlink -f "$0")")/vesktop-glass.css"

WALLPAPER="${1:-$(readlink -f "$HOME/.cache/wal/current_wallpaper" 2>/dev/null)}"

# Vesktop was never set up on this machine: nothing to do.
[ -f "$QUICKCSS" ] || exit 0

# One at a time, and the glass is looked up once it is our turn, so after quick
# presses the last one wins.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/vesktop-wallpaper.lock"
flock -w 10 9 || exit 1
[ -e "${XDG_RUNTIME_DIR:-/tmp}/terminal-glass.on" ] && [ -f "$GLASS_CSS" ] && MODE=glass

jpg=""
if [ "$MODE" = image ]; then
    [ -f "$WALLPAPER" ] || { echo "vesktop-wallpaper: no such file: $WALLPAPER" >&2; exit 1; }
    jpg="$(mktemp --suffix=.jpg)" || exit 1
    trap 'rm -f "$jpg"' EXIT
    magick "$WALLPAPER" -resize "${WIDTH}x${HEIGHT}^" -gravity center \
        -extent "${WIDTH}x${HEIGHT}" -strip -interlace none -quality 75 "jpeg:$jpg" \
        || { echo "vesktop-wallpaper: magick failed on $WALLPAPER" >&2; exit 1; }
fi

# Edited in place on purpose: Vesktop watches the file's inode, and replacing
# it with a rename would silently stop live updates.
python3 - "$QUICKCSS" "$MODE" "$jpg" "$GLASS_CSS" <<'EOF'
import base64, hashlib, re, sys

path, mode, jpg, glass = sys.argv[1:5]

if mode in ("transparent", "glass"):
    ident = mode
    body = (
        ":root {\n"
        "  --background-image: none !important; /* ClearVision */\n"
        "  --app-bg: none !important; /* Translucence */\n"
        "}\n"
        # The theme's own layers are translucent shading; this clears the page
        # underneath so the window itself is what shows through.
        "html, body, #app-mount { background: transparent !important; }\n"
    )
    if mode == "glass":
        css = open(glass, encoding="utf-8").read()
        ident += "-" + hashlib.sha1(css.encode()).hexdigest()[:12]
        body += css
else:
    data = open(jpg, "rb").read()
    ident = hashlib.sha1(data).hexdigest()[:12]
    body = (
        ":root {\n"
        f'  --wallpaper-sync-img: url("data:image/jpeg;base64,{base64.b64encode(data).decode()}");\n'
        "  --app-bg: var(--wallpaper-sync-img) !important; /* Translucence */\n"
        "  --background-image: var(--wallpaper-sync-img) !important; /* ClearVision */\n"
        "}\n"
    )

block = (
    f"/* wallpaper-sync:begin {ident} (managed by vesktop-wallpaper.sh; edits inside are overwritten) */\n"
    f"{body}"
    "/* wallpaper-sync:end */\n"
)
managed = re.compile(r"/\* wallpaper-sync:begin .*?/\* wallpaper-sync:end \*/\n?", re.S)

with open(path, "r+", encoding="utf-8") as f:
    old = f.read()
    if f"wallpaper-sync:begin {ident} " in old:
        sys.exit(0)  # already in this state; don't wake Vesktop
    if managed.search(old):  # where it already is, so the rest of the file stays as it was
        new = managed.sub(lambda _: block, old, count=1)
    else:
        rest = old.rstrip("\n")
        new = (rest + "\n\n" if rest else "") + block
    f.seek(0)
    f.write(new)
    f.truncate()
EOF
