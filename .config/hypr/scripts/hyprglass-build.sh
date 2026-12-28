#!/usr/bin/env bash
# Builds the HyprGlass plugin (liquid-glass terminals, config/terminal-glass.lua)
# for the running Hyprland and loads it. Run it after a Hyprland update: until
# then the old build pauses itself and SUPER+ALT+G falls back to acrylic blur.
#
# Builds against the system's Hyprland headers (/usr/include/hyprland), so it
# needs neither sudo nor hyprpm. Which HyprGlass release goes with which
# Hyprland comes from the pins in the repo's hyprpm.toml.
#
# Our two changes to upstream are the patches next to this script, applied to
# every build in this order: the animated iridescent rim (`chroma_warp`), and
# app glass (`hg.key`: an app's flat background colour becomes glass). If a new
# release changed the code they touch, the build stops here instead of
# installing a plugin without them (the old one keeps working meanwhile).
set -euo pipefail

REPO=https://github.com/hyprnux/hyprglass
SRC="$HOME/.local/src/hyprglass"   # a build checkout: local changes in it are discarded
DEST="$HOME/.local/lib/hyprland/hyprglass.so"   # loaded by config/terminal-glass.lua
HERE=$(dirname "$(readlink -f "$0")")
PATCHES=("$HERE/hyprglass-chroma-warp.patch" "$HERE/hyprglass-app-glass.patch")

[ -d "$SRC/.git" ] || git clone -q "$REPO" "$SRC"
git -C "$SRC" fetch -q --tags origin

read -r commit version < <(hyprctl version -j | jq -r '"\(.commit) \(.version)"')
pin=$(git -C "$SRC" show origin/main:hyprpm.toml | grep -F "\"$commit\"" | grep -oE '[0-9a-f]{40}' | tail -1 || true)
if [ -z "$pin" ]; then
    echo "hyprglass-build: no HyprGlass release for Hyprland $version ($commit) yet; try again in a few days." >&2
    exit 1
fi

git -C "$SRC" checkout -q -f --detach "$pin"
git -C "$SRC" clean -qfd src   # files an earlier patch added
release=$(git -C "$SRC" describe --tags --always | sed 's/^v//')
for patch in "${PATCHES[@]}"; do
    if ! git -C "$SRC" apply "$patch"; then
        echo "hyprglass-build: $(basename "$patch") no longer applies to HyprGlass $release; nothing installed." >&2
        exit 1
    fi
done
release="$release+chromawarp+appglass"
make -C "$SRC" clean >/dev/null
make -C "$SRC" -j"$(nproc)" HYPRGLASS_VERSION="$release"

# rename, never overwrite: Hyprland still has the old file mapped
install -Dm755 "$SRC/hyprglass.so" "$DEST.new"
mv -f "$DEST.new" "$DEST"

hyprctl plugin unload "$DEST" >/dev/null 2>&1 || true
hyprctl plugin load "$DEST"
hyprctl reload >/dev/null   # re-runs terminal-glass.lua, which configures the plugin
echo "hyprglass-build: HyprGlass $release loaded for Hyprland $version"
