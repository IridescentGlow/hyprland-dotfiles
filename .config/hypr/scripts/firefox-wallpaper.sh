#!/usr/bin/env bash
# Make Firefox's New Tab / Home page show the desktop wallpaper.
#
# Called by wallpaper-sync.sh on every wallpaper change. Writes a screen-sized
# copy of the wallpaper into the profile's chrome/ folder, plus a managed block
# in chrome/userContent.css that draws it behind the New Tab page, on top of
# whatever wallpaper Firefox itself is set to. Keep a *dark* Firefox wallpaper
# selected (New Tab > pencil icon) so the page's text stays light.
#
# Firefox reads userContent.css (and the user.js pref that enables it) only at
# startup, and it loads a user stylesheet's image once per run and never
# re-checks it (tested on 160: new tabs, Ctrl+R and fresh file names all kept
# the first image). On its own that means a running Firefox only shows a new
# wallpaper from its next start.
#
# --install-live fixes that: it puts a small autoconfig script into Firefox's
# install folder (root-owned, so it asks for sudo once). From the next Firefox
# start, that script checks the image every second and, when it changes, swaps
# in a style sheet whose image URL Firefox has never seen, so open and new
# tabs repaint with the new wallpaper straight away. Package updates leave it
# alone (pacman doesn't own the files).
#
# Usage:
#   firefox-wallpaper.sh [/path/to/image]   apply (default: ~/.cache/wal/current_wallpaper)
#   firefox-wallpaper.sh --off              remove it; Firefox's own wallpaper is back
#   firefox-wallpaper.sh --install-live     let a running Firefox follow changes (sudo, once)
#   firefox-wallpaper.sh --uninstall-live   remove that again
# FIREFOX_PROFILE=<dir> targets another profile (default: the one Firefox starts with).
# FIREFOX_DIR=<dir> targets another Firefox install (default: the one on PATH).
set -u

WIDTH=1920
HEIGHT=1200   # internal screen is 16:10; 'cover' trims further on other shapes
IMAGE_NAME="wallpaper-sync.jpg"

# ---- live updates (autoconfig) ------------------------------------------
# defaults/pref/*.js are read as default prefs; these point Firefox at the
# .cfg below and let it run with chrome privileges (no sandbox).
live_pref() {
    cat <<'EOF'
// Loads wallpaper-sync.cfg (installed by firefox-wallpaper.sh --install-live).
pref("general.config.filename", "wallpaper-sync.cfg");
pref("general.config.obscure_value", 0);
pref("general.config.sandbox_enabled", false);
EOF
}

# The first line of an autoconfig file is skipped, so it must be a comment.
live_cfg() {
    cat <<'EOF'
// wallpaper-sync.cfg -- installed by ~/.config/hypr/scripts/firefox-wallpaper.sh --install-live
//
// Keeps the New Tab / Home wallpaper in step with the desktop while Firefox
// runs. firefox-wallpaper.sh rewrites <profile>/chrome/wallpaper-sync.jpg on
// every wallpaper change. Firefox would keep showing the copy it loaded first,
// so this checks the file's mtime every second and, when it changes,
// registers a user style sheet whose image URL carries that mtime: a URL
// Firefox has never loaded, so the new picture is read from disk. The new
// sheet goes in before the old one comes out, so pages never flash plain.
try {
  const Ci = Components.interfaces;
  const sss = Components.classes["@mozilla.org/content/style-sheet-service;1"]
    .getService(Ci.nsIStyleSheetService);
  let path = null, url = null, shown = null, sheet = null, timer = null;

  const show = stamp => {
    let next = null;
    if (stamp !== null) {
      const css = `@-moz-document url("about:newtab"), url("about:home") {
  html body {
    background-image: url("${url}?v=${stamp}") !important;
    background-size: cover !important;
    background-position: center !important;
    background-attachment: fixed !important;
  }
}`;
      next = Services.io.newURI("data:text/css;charset=utf-8," + encodeURIComponent(css));
      sss.loadAndRegisterSheet(next, sss.USER_SHEET);
    }
    if (sheet && sss.sheetRegistered(sheet, sss.USER_SHEET)) {
      sss.unregisterSheet(sheet, sss.USER_SHEET);
    }
    sheet = next;
    shown = stamp;
  };

  // One stat a second. IOUtils isn't defined in autoconfig's scope, and a
  // fresh nsIFile each time means nothing answers from a cached stat.
  const check = () => {
    try {
      let stamp = null;   // no image (firefox-wallpaper.sh --off): no sheet
      try {
        const file = Components.classes["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
        file.initWithPath(path);
        if (file.exists()) stamp = file.lastModifiedTime;
      } catch (e) {}
      if (stamp !== shown) show(stamp);
    } catch (e) {
      Components.utils.reportError(e);
    }
  };

  const start = () => {
    const file = Services.dirsvc.get("ProfD", Ci.nsIFile);
    file.append("chrome");
    file.append("wallpaper-sync.jpg");
    path = file.path;
    url = Services.io.newFileURI(file).spec;
    timer = Components.classes["@mozilla.org/timer;1"].createInstance(Ci.nsITimer);
    timer.initWithCallback(check, 1000, Ci.nsITimer.TYPE_REPEATING_SLACK);
    check();
  };

  const onStartup = () => {
    Services.obs.removeObserver(onStartup, "final-ui-startup");
    start();
  };
  Services.obs.addObserver(onStartup, "final-ui-startup");
} catch (e) {
  Components.utils.reportError(e);
}
EOF
}

# Firefox's install folder: where /usr/bin/firefox leads (on Arch that's a
# small launcher script, not a symlink, so look in the usual places too).
firefox_dir() {
    local bin d
    bin=$(command -v firefox) || return 1
    for d in "$(dirname "$(readlink -f "$bin")")" /usr/lib/firefox /usr/lib64/firefox /opt/firefox; do
        [ -f "$d/omni.ja" ] && { echo "$d"; return 0; }
    done
    return 1
}

case "${1:-}" in
    --install-live|--uninstall-live)
        FX="${FIREFOX_DIR:-$(firefox_dir)}" || { echo "firefox-wallpaper: Firefox install not found" >&2; exit 1; }
        [ -f "$FX/omni.ja" ] || { echo "firefox-wallpaper: not a Firefox install: $FX" >&2; exit 1; }
        as_owner() { if [ -w "$FX" ]; then "$@"; else sudo "$@"; fi; }
        if [ "$1" = "--uninstall-live" ]; then
            as_owner rm -f "$FX/defaults/pref/wallpaper-sync.js" "$FX/wallpaper-sync.cfg" || exit 1
            echo "Removed. Restart Firefox to drop it."
        else
            live_pref | as_owner install -Dm644 /dev/stdin "$FX/defaults/pref/wallpaper-sync.js" &&
            live_cfg  | as_owner install -Dm644 /dev/stdin "$FX/wallpaper-sync.cfg" || exit 1
            echo "Installed. Restart Firefox once; after that its New Tab follows the wallpaper live."
        fi
        exit 0 ;;
esac

# The profile Firefox actually starts with: the Default= of its [Install…]
# section, not the [Profile…] one marked Default=1.
find_profile() {
    local dir rel
    for dir in "$HOME/.config/mozilla/firefox" "$HOME/.mozilla/firefox"; do
        [ -f "$dir/profiles.ini" ] || continue
        rel=$(awk -F= '/^\[Install/ { i = 1; next } /^\[/ { i = 0 } i && $1 == "Default" { print $2; exit }' "$dir/profiles.ini")
        [ -n "$rel" ] || continue
        case $rel in /*) echo "$rel" ;; *) echo "$dir/$rel" ;; esac
        return 0
    done
    return 1
}

PROFILE="${FIREFOX_PROFILE:-$(find_profile)}" || exit 0   # Firefox never set up: nothing to do
[ -d "$PROFILE" ] || { echo "firefox-wallpaper: no such profile: $PROFILE" >&2; exit 1; }
CHROME="$PROFILE/chrome"

OFF=false
if [ "${1:-}" = "--off" ]; then OFF=true; shift; fi

if ! $OFF; then
    WALLPAPER="${1:-$(readlink -f "$HOME/.cache/wal/current_wallpaper" 2>/dev/null)}"
    [ -f "$WALLPAPER" ] || { echo "firefox-wallpaper: no such file: $WALLPAPER" >&2; exit 1; }
    mkdir -p "$CHROME"
    # Written next to the final name, then moved over it: a New Tab opening
    # mid-write never sees half an image.
    tmp="$CHROME/.$IMAGE_NAME.tmp"
    magick "$WALLPAPER" -resize "${WIDTH}x${HEIGHT}^" -gravity center -extent "${WIDTH}x${HEIGHT}" \
        -strip -quality 88 "jpeg:$tmp" \
        && mv -f "$tmp" "$CHROME/$IMAGE_NAME" \
        || { rm -f "$tmp"; echo "firefox-wallpaper: magick failed on $WALLPAPER" >&2; exit 1; }

    pref='user_pref("toolkit.legacyUserProfileCustomizations.stylesheets", true);'
    grep -qxF "$pref" "$PROFILE/user.js" 2>/dev/null || {
        printf '%s\n%s\n' "// lets chrome/userContent.css load (firefox-wallpaper.sh)" "$pref" >> "$PROFILE/user.js"
    }
else
    rm -f "$CHROME/$IMAGE_NAME"
fi

# The managed block never changes between wallpapers (the image keeps its
# name), so after the first run this only rewrites the file when it has to.
[ -f "$CHROME/userContent.css" ] || $OFF || : > "$CHROME/userContent.css"
[ -f "$CHROME/userContent.css" ] || exit 0
python3 - "$CHROME/userContent.css" "$OFF" "$IMAGE_NAME" <<'EOF'
import re, sys

path, off, image = sys.argv[1], sys.argv[2] == "true", sys.argv[3]

# Relative URL: it resolves against chrome/, where the image lives.
block = (
    "/* wallpaper-sync:begin (managed by firefox-wallpaper.sh; edits inside are overwritten) */\n"
    '@-moz-document url("about:newtab"), url("about:home") {\n'
    "  body {\n"
    f'    background-image: url("{image}") !important;\n'
    "    background-size: cover !important;\n"
    "    background-position: center !important;\n"
    "    background-attachment: fixed !important;\n"
    "  }\n"
    "}\n"
    "/* wallpaper-sync:end */\n"
)
managed = re.compile(r"/\* wallpaper-sync:begin .*?/\* wallpaper-sync:end \*/\n?", re.S)

old = open(path, encoding="utf-8").read()
rest = managed.sub("", old).rstrip("\n")
new = rest + "\n" if rest else ""
if not off:
    new = (rest + "\n\n" if rest else "") + block
if new != old:
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
EOF
