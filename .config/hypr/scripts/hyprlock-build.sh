#!/usr/bin/env bash
# Builds our patched hyprlock (liquid-glass cards, animated backgrounds: the
# patch next to this script) for the installed hyprlock version and installs it
# to ~/.local/lib/hyprlock, where lockscreen.sh looks for it. No sudo; the
# system's hyprlock is untouched and still used if this build stops working.
# Run it after a hyprlock or Hyprland library update.
set -euo pipefail

SRC="$HOME/.local/src/hyprlock"   # a build checkout: local changes in it are discarded
DEST="$HOME/.local/lib/hyprlock/hyprlock"
PATCH="$(dirname "$(readlink -f "$0")")/hyprlock-glass-video.patch"

[ -s "$PATCH" ] || { echo "hyprlock-build: $PATCH is missing or empty." >&2; exit 1; }
[ -d "$SRC/.git" ] || git clone -q https://github.com/hyprwm/hyprlock "$SRC"
version=$(hyprlock --version | grep -oE 'v?[0-9]+\.[0-9]+\.[0-9]+' | head -n1)
tag="v${version#v}"
git -C "$SRC" rev-parse -q --verify "refs/tags/$tag" >/dev/null || git -C "$SRC" fetch -q --tags origin
git -C "$SRC" checkout -q -f --detach "$tag"
if ! git -C "$SRC" apply "$PATCH"; then
    echo "hyprlock-build: the patch no longer applies to hyprlock $tag; nothing installed." >&2
    exit 1
fi
cmake -S "$SRC" -B "$SRC/build" -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$SRC/build" -j"$(nproc)"
"$SRC/build/hyprlock" --version >/dev/null
mkdir -p "$(dirname "$DEST")"
install -m755 "$SRC/build/hyprlock" "$DEST.new"
mv "$DEST.new" "$DEST"
echo "hyprlock-build: installed $tag with glass and video to $DEST"
