-- Liquid-glass terminals, apps, swaync and rofi, toggled with SUPER + ALT + G
-- (scripts/terminal-glass.sh).
--
-- Glass = the HyprGlass plugin (github.com/hyprnux/hyprglass, built and
-- installed by scripts/hyprglass-build.sh): a refracting slab under each kitty
-- window, with a lit bevel and a specular highlight. Its global switch is off,
-- so only windows tagged `hyprglass_enabled` get glass; the rule below adds
-- that tag to kitty while glass is on.
--
-- Without the plugin (not built yet, or paused after a Hyprland update it was
-- not rebuilt for: run scripts/hyprglass-build.sh) glass falls back to
-- Hyprland 0.57's `acrylic` blur. That one is compositor-wide (there is no
-- per-window variant rule), so every blurred surface gets the material.
--
-- Either way the rule gives terminals no border, rounder corners and focus by
-- opacity (the glass itself stays at full strength: HyprGlass ignores opacity
-- rules), and the script lowers kitty's own background opacity so the glass
-- shows through.
--
-- No shadows while on, on every window: HyprGlass samples its backdrop through
-- Hyprland's shadow pass, so a `no_shadow` rule on kitty turns the glass black.
-- Instead the shadow colour goes fully transparent and comes back when glass
-- is off. The plugin also keeps decoration.shadow.enabled on while glass is on,
-- so SUPER+ALT+S does nothing visible until then.
--
-- Global, not local: `hyprctl eval` runs in this same Lua state and needs it.
-- A config reload builds a fresh state, so "on" is also kept in a runtime file
-- and re-applied below; otherwise saving any config file would drop Hyprland
-- out of glass while kitty stayed see-through. A new login starts off.
local PLUGIN = "/home/Luminara/.local/lib/hyprland/hyprglass.so"

local so = io.open(PLUGIN, "r")
if so then
    so:close()
    hl.plugin.load(PLUGIN)
end

local hg = hl.plugin.hyprglass
if hg then
    -- Tuning: hg.preset("pomme", { ... }) overrides single values of the
    -- built-in look; the options are in ~/.local/src/hyprglass/README.md.
    hg.config({
        enabled        = false,     -- only windows tagged hyprglass_enabled
        default_theme  = "dark",
        default_preset = "pomme",   -- the Apple look-alike
        -- swaync gets glass with the terminals (TerminalGlass.set switches
        -- `enabled`). The control-centre panel and each notification card get
        -- their own glass edge (contour), cut where their 6 % backgrounds are:
        -- the cutoff the ignore_alpha blur rules in aesthetics.lua use. Glass
        -- replaces Hyprland's blur there while on. Only the listed namespaces
        -- get it.
        layers = { enabled = false, mask_mode = "contour", mask_threshold = 0.04 },
    })
    hg.layer("swaync-control-center")
    hg.layer("swaync-notification-window")
    -- Waybar's islands, and the tooltips that open when you hover them. Edges in
    -- px: the islands are 32 px tall, the tooltips any size.
    -- refraction_strength 1.0 pulls the edge's picture from 50 px further in. Keep
    -- it at 0.6 or less here: past that the lower edges read from above the top
    -- of the screen, which is black.
    hg.preset("bar",     { inherits = "pomme", blur_strength = 0.6, edge_thickness_px = 5, refraction_strength = 0.5, refraction_flow = 0.0, refraction_spread = 0.0 })
    hg.preset("tooltip", { inherits = "pomme", blur_strength = 0.9, edge_thickness_px = 10, refraction_strength = 0.6, refraction_flow = 0.0, refraction_spread = 0.0 })
    hg.layer("waybar", { preset = "bar", mask_threshold = 0.02, mask_feather = 0.05, popups = { enabled = true, preset = "tooltip", mask_mode = "contour", mask_threshold = 0.1 } })
    -- Rofi's layer is the whole screen, so contour here too: the glass takes the
    -- outline of what rofi draws. Its picture is opaque, so it shows only in the
    -- apps panel, whose own background thins out (rofi/generate_transparency.sh).
    -- Clearer than the terminals, and bent much harder and deeper at the edges.
    hg.preset("rofi", {
        inherits            = "pomme",
        blur_strength       = 0.25,
        refraction_strength = 5.0,
        edge_thickness      = 0.085,
        bevel_strength      = 0.8,
        specular_strength   = 1.0,
        dark                = { brightness = 1.05, contrast = 1.0, tint_color = 0x10101024 },
    })
    hg.layer("rofi", { preset = "rofi", mask_threshold = 0.02 })

    -- Apps. Most can't draw a see-through background, so ours is taken out for
    -- them (our patch, scripts/hyprglass-app-glass.patch): in these windows the
    -- listed background colours turn to glass, exactly these and nothing near them.
    -- What is drawn over them (text, lines, shadows) keeps its exact coverage, a
    -- plain area up to `range` lighter becomes a fainter card; the rest stays solid.
    -- `opacity` = how dark the glass is: raise it if text is hard to read.
    -- chroma: the app's theme is ours and paints one odd green for us, so its tint
    -- alone tells background from content (Spotify: GLASS in dribbblish-dynamic.js).
    -- shadows: the app draws wide soft shadows; they stay shadows on the glass.
    -- Zed and Vesktop need no key, they are see-through by themselves; their themes
    -- are lightened for the glass by scripts/glass-apps.sh. Browsers are left out on purpose.
    -- Without the glass tag a window is not touched, so off is the app as it was.
    if hg.key then
        hg.key("^[Ss]potify$",                { colors = { 0x004018 }, chroma = true, opacity = 0.3 })
        hg.key("^org\\.gnome\\.Nautilus$",     { colors = { 0x1d1d20, 0x222226, 0x252529, 0x28282a, 0x28282c, 0x2e2e32 }, shadows = true, opacity = 0.2 })
        hg.key("^com-cburch-logisim-",        { colors = { 0x2b2b2b, 0x303234, 0x303338, 0x3c3f41, 0x46494b, 0x4e5052 }, opacity = 0.45 })
        hg.key("^org\\.telegram\\.desktop$",  { colors = { 0x0e1621, 0x17212b, 0x18191d, 0x181818, 0x212121, 0x282e33 }, opacity = 0.3 })
        hg.key("^md\\.obsidian\\.Obsidian$",  { colors = { 0x1e1e1e, 0x262626, 0x363636 }, opacity = 0.3 })
        hg.key("^discord$",                   { colors = { 0x070709, 0x121214, 0x1a1a1e, 0x1e1f22, 0x2b2d31, 0x313338 }, opacity = 0.3 })
    end
end

local runtime = os.getenv("XDG_RUNTIME_DIR") or "/tmp"

TerminalGlass = {
    active = false,
    plugin = hg ~= nil,
    script = "/home/Luminara/.config/hypr/scripts/terminal-glass.sh",
    marker = runtime .. "/terminal-glass.on",
    rofi   = "/home/Luminara/.config/rofi/generate_transparency.sh",
    apps_sh = "/home/Luminara/.config/hypr/scripts/glass-apps.sh",

    -- Chroma rim on the glass, SUPER + SHIFT + ALT + G: the edge bends the
    -- backdrop harder and splits it, red strongest, green dimmer, blue faint,
    -- brightest under an arc that circles each terminal. Our patch
    -- (scripts/hyprglass-chroma-warp.patch), not upstream. On by default;
    -- switching it off lasts until logout, like glass itself. Off costs
    -- nothing; on redraws glass terminals at `fps` while they are on screen.
    chroma = {
        active = false,
        warp   = 0.8,   -- strength, 0..1
        speed  = 1.0,   -- how fast it moves
        fps    = 30,
        marker = runtime .. "/terminal-glass-chroma.off",   -- present = switched off
    },

    -- compositor-wide while on; off restores what you had
    hidden_shadow = { color = 0x00000000 },

    -- fallback material, only used without the plugin
    blur = {
        variant = "acrylic",
        size    = 5,
        passes  = 3,
        acrylic = {
            refraction = 30,    -- px the backdrop bends at the edges
            bulb       = 60,    -- width of the curved edge
            clarity    = 0.45,  -- sharp backdrop let through; higher = clearer, lower = frostier (text)
            aberration = 0.03,
            tint       = "rgba(eef5ff1a)",
        },
    },
}

-- Rule effects only apply while it is enabled; the kitty opacity rule in
-- aesthetics.lua comes back by itself when it is switched off.
TerminalGlass.rule = hl.window_rule({
    name        = "terminal-glass",
    enabled     = false,
    match       = { class = "^(kitty)$" },
    tag         = hg and "+hyprglass_enabled" or nil,
    opacity     = "1.0 0.7",    -- focused, unfocused
    rounding    = 18,
    border_size = 0,
})

-- The apps' glass: as the terminals', but they fade less when unfocused, since
-- there is more to read in them. Fullscreen (a film, a talk) stays solid.
TerminalGlass.apps = hl.window_rule({
    name        = "app-glass",
    enabled     = false,
    match       = { class = "^([Ss]potify|com-cburch-logisim-.*|dev\\.zed\\.Zed|org\\.telegram\\.desktop|org\\.gnome\\.Nautilus|md\\.obsidian\\.Obsidian|discord|vesktop)$" },
    tag         = (hg and hg.key) and "+hyprglass_enabled" or nil,
    opacity     = "1.0 0.85",
    rounding    = 18,
    border_size = 0,
})

-- Spotify's theme has to repaint itself for the glass, and back (GLASS in its
-- dribbblish-dynamic.js), which takes it a moment. On its way in, the plugin leaves it
-- alone until it is painted; on its way out it is held: dark where it is still green,
-- itself again as soon as it isn't. glass-apps.sh then ends that with settle().
TerminalGlass.spotify_hold = hl.window_rule({
    name    = "spotify-hold",
    enabled = false,
    match   = { class = "^[Ss]potify$" },
    tag     = "+hyprglass_key_hold",
})

function TerminalGlass.settle()
    TerminalGlass.spotify_hold:set_enabled(false)
end

local function snapshot(tbl, prefix)
    local out = {}
    for k, v in pairs(tbl) do
        if type(v) == "table" then
            out[k] = snapshot(v, prefix .. k .. ".")
        else
            out[k] = hl.get_config(prefix .. k)
        end
    end
    return out
end

function TerminalGlass.set(on)
    if on == TerminalGlass.active then return end
    if on then
        local overrides = { shadow = TerminalGlass.hidden_shadow }
        if not TerminalGlass.plugin then overrides.blur = TerminalGlass.blur end
        -- remember what glass overrides, so off restores your values, not defaults
        TerminalGlass.saved = snapshot(overrides, "decoration.")
        hl.config({ decoration = overrides })
        local f = io.open(TerminalGlass.marker, "w")
        if f then f:close() end
    else
        hl.config({ decoration = TerminalGlass.saved })
        TerminalGlass.saved = nil
        os.remove(TerminalGlass.marker)
    end
    TerminalGlass.rule:set_enabled(on)
    if hg and hg.key then
        TerminalGlass.apps:set_enabled(on)
        TerminalGlass.spotify_hold:set_enabled(not on)
    end
    if hg then hg.config({ layers = { enabled = on } }) end   -- swaync and rofi
    TerminalGlass.active = on
    hl.exec_cmd(TerminalGlass.rofi)   -- reads the marker written above
    TerminalGlass.tell_apps()   -- Zed, Vesktop and Spotify, likewise
end

-- Spotify may only go green when there is something to take the green out.
function TerminalGlass.tell_apps()
    hl.exec_cmd(TerminalGlass.apps_sh .. ((hg and hg.key) and " keys" or ""))
end

function TerminalGlass.toggle()
    TerminalGlass.set(not TerminalGlass.active)
    return TerminalGlass.active
end

-- false when the plugin can't do it (missing, paused, or built without the
-- patch): pcall, since an unknown option is a Lua error.
function TerminalGlass.set_chroma(on)
    local c = TerminalGlass.chroma
    if not hg or not pcall(hg.config, {
        chroma_warp       = on and c.warp or 0,
        chroma_warp_speed = c.speed,
        chroma_warp_fps   = c.fps,
    }) then
        return false
    end
    if on then
        os.remove(c.marker)
    else
        local f = io.open(c.marker, "w")
        if f then f:close() end
    end
    c.active = on
    return true
end

-- Terminals opened while glass is on start at kitty.conf's opacity; give them
-- the glass one too.
hl.on("window.open", function(w)
    if TerminalGlass.active and w and w.class == "kitty" then
        hl.exec_cmd(TerminalGlass.script .. " kitty " .. w.pid)
    end
end)

local was_on = io.open(TerminalGlass.marker, "r")
if was_on then
    was_on:close()
    TerminalGlass.set(true)
else
    hl.exec_cmd(TerminalGlass.rofi)   -- a new login starts without glass
    TerminalGlass.tell_apps()
end

local chroma_off = io.open(TerminalGlass.chroma.marker, "r")
if chroma_off then chroma_off:close() end
TerminalGlass.set_chroma(not chroma_off)
