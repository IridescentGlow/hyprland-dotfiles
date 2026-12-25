# Fastfetch Config 

───────────────────────────────────────────────  
 °˖* ૮( • ᴗ ｡)っ🍸 shheersh - Dionysus vers. 1.0   
 ───────────────────────────────────────────────  

## Custom animated **Fastfetch**.


![Fastfetch Demo Gif](../../assets/demo-fastfetch.gif)  
---

##  Features
  - Minimal info layout 
  - **Animated `splash`**: an ASCII scene plays beside fastfetch's info, and the prompt stays usable while it does
  - Follows the pywal palette, and recolours live when the wallpaper changes
  - Fast load: each scene is rendered once per size and palette, then cached

![Fastfetch Demo Png](../../assets/demo-fastfetch.png)

```
fastfetch/  
├── config.jsonc         fastfetch's info layout
├── splash/  
│   ├── splash.py        renders, caches and plays the scenes
│   └── splash.zsh       the `splash` command and its shell hooks
├── recolor_frames.py    tints frames_compressed/ with pywal (the classic scene)
└── frames_compressed/  
```

## Usage
Add to your `~/.zshrc` (zsh only):
```
source ~/.config/fastfetch/splash/splash.zsh
```
Then:
```
splash               the default scene: arch, or $SPLASH_SCENE if set
splash <scene>       arch | arch3d | rose | blackhole | tux | darknet | breach | neuralink | classic
splash custom FILE   animate your own image or ASCII art (colours kept); it
                     breathes and a band of light sweeps across it
splash list          what each scene is
splash stop          freeze the animation where it is
```
Keep typing while it plays. It pauses while a command runs, and stops once
output scrolls it away or the screen is cleared, like a normal fastfetch.

Needs `python3` with numpy and Pillow (`pacman -S python-numpy python-pillow`).
Colours come from `~/.cache/wal/colors`, with a built-in palette if pywal
isn't set up.

**Note:** frames are cached in `~/.cache/splash`. `hypr/scripts/wallpaper-sync.sh`
runs `splash.py prerender` after `wal`, so the next splash starts instantly with
the new colours; a scene renders itself on first use otherwise (about a second).
