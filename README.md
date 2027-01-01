# Hyprland Dotfiles

My personal Hyprland rice — Lua-based config, wallpaper/color sync, custom keybinds, and a themed swaync/waybar setup.

![Workspace 1 dashboard, blue theme](screenshots/dashboard-blue2.png)

## Table of Contents

- [Dependencies](#dependencies)
- [Wallpaper & Color Sync](#wallpaper--color-sync)
- [Waybar](#waybar)
- [SwayNotificationCenter (swaync)](#swaynotificationcenter-swaync)
- [Workspace 1 — Tiled Dashboard Layout](#workspace-1--tiled-dashboard-layout)
- [Toggle Scripts](#toggle-scripts)
- [Liquid-Glass Terminals](#liquid-glass-terminals)
- [Lock Screen](#lock-screen)
- [Japanese Mode](#japanese-mode)
- [Animated & Liquid Wallpapers](#animated--liquid-wallpapers)
- [Window Rules & Transparency](#window-rules--transparency)
- [Terminal (kitty) Tricks](#terminal-kitty-tricks)
- [GRUB Theme](#grub-theme)
- [SDDM Theme (Pixie)](#sddm-theme-pixie)
- [Notes on the Hyprland Lua Config](#notes-on-the-hyprland-lua-config)

---

## Dependencies

```bash
sudo pacman -S waypaper swww jq btop cava unimatrix yazi tty-clock
yay -S python-pywal
```

Other tools referenced below: `swaync`, `waybar`, `kitty`, `pipes.sh`, `fastfetch`.

---



## Wallpaper & Color Sync

Wallpapers are set via `waypaper`/`swww`, with `pywal` regenerating a color palette from each new wallpaper and syncing it to waybar and the Hyprland active border color.

- `SUPER + SHIFT + [0-9]` — quick wallpaper switch only (no color sync)
- `SUPER + CTRL + ALT + [2-9]` — full sync: sets wallpaper → regenerates pywal palette → updates Hyprland border color
- `SUPER + ALT + [2-9]` — wallpaper + pywal + waybar restart (keeps waybar colors current)

Script: `~/.config/hypr/scripts/wallpaper-sync.sh`

The whole workspace-1 dashboard (see below) re-themes automatically with whatever palette pywal generates:

| | | |
|---|---|---|
| ![Blue 1](screenshots/dashboard-blue1.png) | ![Amber](screenshots/dashboard-amber.png) | ![Green 1](screenshots/dashboard-green1.png) |
| ![Sakura](screenshots/dashboard-sakura.png) | ![Purple](screenshots/dashboard-purple1.png) | ![Blue 2](screenshots/dashboard-blue2.png) |
| ![Green 2](screenshots/dashboard-green2.png) | ![Purple2](screenshots/dashboard-purple2.png) | |

---

## Waybar

Using the **Nova-dark** theme/colors from the [HyprNova](https://github.com/JaKooLit) dotfiles collection, with pywal-driven colors layered in via `colors-waybar.css`.

- `SUPER + B` — toggle waybar on/off (also adjusts swaync's control-center margin/height to compensate for the reserved space, see below)
- Clicking the network icon opens `nmtui` as a floating dialog without its blue backdrop (`hypr/scripts/nmtui.sh`, colours in `newt/colors`).
- `style.css` isn't in this repo. For the glass islands and tooltips, give yours thin backgrounds. For the visualiser's colour, import `~/.cache/wal/colors-bright.css` and use `@bright` on `#cava-bars`.

---

## SwayNotificationCenter (swaync)

Custom "frosted glass" theme — blurred, low-opacity background instead of a solid dark panel, blue accent color throughout. Includes an mpris media widget, notification list, and a DND toggle.

![Swaync notification panel](screenshots/waybar-swaync.png)

Key fixes made along the way:
- Hyprland layer rule `match` must be a **table** (`{ namespace = "..." }`), not a bare string — this was the root cause of blur/animation silently not applying.
- `ignore_alpha` needs a small non-zero threshold (not `0`) to avoid blurring the entire transparent window bounding box.
- The `control-center-height` config field doesn't reliably work in this swaync version — actual panel height is fixed to full monitor height regardless of the config value, so margin-top/bottom are used instead to compensate for waybar's reserved space.

---

## Workspace 1 — Tiled Dashboard Layout

A dwindle-tiled dashboard that launches automatically on boot: fastfetch (custom ASCII art), yazi, `tty-clock`, `unimatrix`, and cava, arranged via sequential `preselect` split direction dispatchers. Colors across every panel — including the fastfetch ASCII, clock, and cava bars — automatically re-theme with whatever pywal generates from the current wallpaper (see the gallery under [Wallpaper & Color Sync](#wallpaper--color-sync) above).

```
┌──────────────┬─────────────┐
│              │ yazi        │
│ fastfetch    ├─────────────┤
│              │ tty-clock   │
│              ├─────────────┤
│              │ unimatrix   │
├──────────────┼─────────────┤
│              │ cava        │
└──────────────┴─────────────┘
```

---

## Toggle Scripts

Live, reload-free toggles using `hyprctl eval` (required instead of the legacy `hyprctl keyword` since this config uses the Lua provider):

| Script | Bind | Effect |
|---|---|---|
| `blur-adjust.sh size up/down` | `SUPER + Up/Down` | Increase/decrease blur size |
| `blur-adjust.sh passes up/down` | `SUPER + Right/Left` | Increase/decrease blur passes |
| `shadow-toggle.sh` | — | Toggle window shadows on/off |
| `border-toggle.sh` | `SUPER + B` * | Toggle window borders on/off (remembers last size) |
| `waybar-toggle.sh` | `SUPER + B` * | Toggle waybar + adjust swaync margins to match |

\* Note: these two currently share the same bind — reassign one before use.

---

## Liquid-Glass Terminals

Apple-style liquid glass on kitty (and, with the same toggle, swaync, Rofi's apps panel, and Waybar's islands and tooltips), from the [HyprGlass](https://github.com/hyprnux/hyprglass) plugin (`pomme` preset), plus a local patch that adds a **chroma rim**: the glass bends the backdrop harder toward the edges (and broadly across the pane), and that bend splits into a red fringe, a dimmer green one and a faint blue one, brightest under an arc that circles each terminal.

| Bind | Effect |
|---|---|
| `SUPER + ALT + G` | Glass on/off (`terminal-glass.sh`) |
| `SUPER + SHIFT + ALT + G` | Chroma rim on/off (`terminal-glass.sh chroma`) |

While glass is on, terminals lose their border, show focus by opacity (`1.0` / `0.7`) and kitty's background drops to `0.15`; window shadows go fully transparent (HyprGlass draws through Hyprland's shadow pass, so they can't be removed outright). Off puts everything back. Both states survive config reloads until logout.

**Install / after every Hyprland update:** `~/.config/hypr/scripts/hyprglass-build.sh`. It builds the HyprGlass release pinned to the running Hyprland against the system headers (no sudo, no hyprpm), applies `hyprglass-chroma-warp.patch` and `hyprglass-app-glass.patch`, installs to `~/.local/lib/hyprland/hyprglass.so` and reloads. Needs `git`, `make`, `gcc`, `jq`. Until it's run, an outdated build pauses itself and `SUPER + ALT + G` falls back to Hyprland's own `acrylic` blur.

Tuning lives in `config/terminal-glass.lua` (`chroma.warp`, `chroma.speed`, `chroma.fps`). The rim redraws glass terminals at 30 fps only while they're on screen; off, it costs nothing.

### Glass behind apps

The same toggle puts glass behind Files, Zed, Spotify, Logisim, Telegram, Obsidian, Discord and Vesktop. Most apps can't draw a see-through background, so `hyprglass-app-glass.patch` takes theirs out: `hg.key("window class", { colors = { 0x1d1d20 }, opacity = 0.2 })` in `config/terminal-glass.lua` lists an app's background colours, and those turn to glass while text, shadows and cards keep their exact coverage and pictures stay solid. Off, the windows aren't touched at all.

- **Add an app:** its class from `hyprctl clients`, its background colours from a screenshot (up to 12), one `hg.key` line, and its class in the `app-glass` rule. Raise `opacity` if text is hard to read. Try it on a bright wallpaper.
- **Zed** has a see-through theme instead: `theme_overrides` in its `settings.json`, for the *Transparent Prism* theme. `scripts/glass-apps.sh` switches it.
- **Vesktop** is see-through already, but its ClearVision theme lays black over the window. `scripts/vesktop-glass.css` thins that, lightens the faint text and frosts the menus; `scripts/vesktop-wallpaper.sh` puts it in QuickCSS while glass is on and takes it out again after. To make the glass darker, raise `--background-shading` there.
- **Spotify** needs [Spicetify](https://spicetify.app) with the DribbblishDynamic theme and the extension in `.config/spicetify/Extensions`. Its glass mode paints one flat green that the plugin keys out like a green screen.
- **Cost:** some GPU while a glass window scrolls, nothing while it is still.

---

## Lock Screen

A glass dashboard on a patched `hyprlock`: weather, now playing with a live visualiser, system levels, GitHub activity, and two sci-fi cards, **Ship AI** (reacts to your music) and **Data Core** (your last 64 days of contributions as a twisting cube). Card colours come from the wallpaper, and animated wallpapers keep playing behind it.

![Lock screen cards](screenshots/lockscreen-cards.png)

- **Install:** `~/.config/hypr/scripts/hyprlock-build.sh` builds hyprlock with `hyprlock-glass-video.patch` into `~/.local/lib/hyprlock`. Without it, `lockscreen.sh` falls back to the stock hyprlock.
- **Needs:** Adwaita Sans, `playerctl`, `cava`, `jq`, `python-pillow`, and a logged-in `gh` for the GitHub card.
- **Swap the top-right card:** set `$fxcard` and `$fxtitle` in `hyprlock.conf` to one of `lockscreen/shaders/scifi/` and use the same name on the `scifi.py` line in `lockscreen.sh`.
- **Quote of the day:** from *The Climber* most often, then *Monster*, *Attack on Titan*, *Steins;Gate*, *Death Note*, *Jujutsu Kaisen*, Dostoevsky, Kafka and Marcus Aurelius, in vertical Japanese on the left and English on the right. The more quotes a title has, the more often it comes up. Add your own to `lockscreen/quotes.json`; `lockscreen/quote.py show 7` prints the one a week from now.

---

## Japanese Mode

`SUPER + ALT + J` (`hypr/jp/jp.sh`) turns the desktop's labels Japanese: Waybar (labels and the date), Rofi, swaync and the scripts' notifications, the wallpaper switcher, the lock screen, the splash, `fastfetch`, kitty (small vertical text in the empty left padding), yazi, btop's clock, fzf and the prompt, plus Vesktop, Firefox's new tab, toolbar and sidebar, and the shell's own words (`sudo`, `less`, `time`, an unknown command). Japanese stands alone where an icon, a number or the place already says the rest; the power menu, warnings and weather conditions keep their English.

The desktop itself is lettered with the micro-season (七十二候): the old calendar names 72 phases of about five days each after what happens in nature, like 麋角解, "the elk shed their antlers", in the last days of December. `jp/season.py` prints today's.

The animated splash scenes are drawn in Japanese characters too: katakana for the lines, kanji that suit the scene for the solid parts. `splash jp` switches just those between Japanese and ASCII.

- **Needs:** [Dela Gothic One](https://fonts.google.com/specimen/Dela+Gothic+One) for the large text and `noto-fonts-cjk` for the small and the lock screen.
- **Change the words:** edit the `labels-jp.*`, `layout-jp` and `config-jp.jsonc` files, or `jp/css.py` for Vesktop and Firefox, then run `jp.sh apply`. The words on Rofi's picture and in kitty's padding are images: change them in `jp/art.py` and run it.
- **Your own scripts:** source `jp/say.sh`, then `say 日本語 English` prints the one for the current mode.
- **Prompt:** with Powerlevel10k, put `${_jp_day}` in a segment to show the weekday kanji. `${P9K_CONTENT//s/$_jp_unit[s]}` (also `d`, `h`, `m`) in `POWERLEVEL9K_COMMAND_EXECUTION_TIME_CONTENT_EXPANSION` gives `3秒`.
- **Login screen:** `sudo ~/.config/hypr/jp/sddm.sh on|off` does the same for the decorative labels of SDDM's Samaritan theme. The toggle doesn't touch it.

---

## Animated & Liquid Wallpapers

`wallpaper-parallax.py` pans the wallpaper with workspaces and also plays GIFs, videos and layered scenes. Moving the cursor over the wallpaper bends it like liquid; build that part with `scripts/liquid-wallpaper/build.sh`. Firefox's new tab page (from its next start) follows the wallpaper too, and so can Spotify (`SUPER + SHIFT + ALT + W`).

With a VA-API driver installed (`intel-media-driver` on Intel), videos decode on the GPU. They stop decoding while fullscreen windows cover every monitor.

Waybar's cava bars are a small native module: build it with `~/.config/waybar/cava/build.sh`.

---

## Window Rules & Transparency

Opacity window rules (`0.85` active / `0.75` inactive) applied to: Firefox, kitty, Zed, Spotify, Dolphin — paired with global blur for a frosted-glass look.

---

## Terminal (kitty) Tricks

- **Image-only kitty window** — launches with no shell prompt, no visible cursor, just a background image:
  ```bash
  kitty -o background_image=/path/to/image.jpg -o background_image_layout=cscaled \
        -o window_padding_width=0 -e sh -c 'printf "\e[?25l"; clear; sleep infinity'
  ```
- Custom fastfetch ASCII art with randomized bold keyboard characters (`# @ % & $ *`) — visible in the top-left panel of every dashboard screenshot above.

---

## GRUB Theme

Custom bordered boot menu using assets borrowed from GRUB's bundled `starfield` theme, background image, `gfxterm` output mode required for any of this to render (easy to silently miss).

---

## SDDM Theme (Pixie)

Modified the [pixie-sddm](https://github.com/xCaptaiN09/pixie-sddm) theme:
- Removed the avatar circle and login arrow button (`visible: false` in `Main.qml`)
- Removed the dark card background entirely (`color: "transparent"`), fixed the card's stale height/centering math
- Scaled down all hardcoded `font.pixelSize` values (the theme's `fontSize` config option isn't actually wired up in the QML — has no effect)
- Removed the top-left date text and top-right power/suspend/restart icon row (`PowerBar` component) for a cleaner, minimal login screen

---

## Notes on the Hyprland Lua Config

Since Hyprland 0.55+, config is Lua-based (`hyprland.lua`), which changes some things from older guides:

- `hyprctl keyword ...` **does not work** — use `hyprctl eval "hl.config({ ... })"` instead.
- `exec_cmd`'s workspace-assignment rules match by spawned PID — apps that fork into a separate GUI process (common with Electron apps) can silently fail to get assigned; use a `hl.window_rule` matched by `class` as a reliable fallback.
- `~` is not expanded when paths are wrapped in single quotes inside a shell string passed to `exec_cmd` — use absolute paths, or wrap the whole thing in `sh -c "..."`.
- Layer rules require `match = { namespace = "..." }` (a table), not a bare string.
