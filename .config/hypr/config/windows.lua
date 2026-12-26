local suppressMaximizeRule = hl.window_rule({
    -- Ignore maximize requests from all apps. You'll probably like this.
    name           = "suppress-maximize-events",
    match          = { class = ".*" },

    suppress_event = "maximize",
})
-- suppressMaximizeRule:set_enabled(false)

hl.window_rule({
    -- Fix some dragging issues with XWayland
    name     = "fix-xwayland-drags",
    match    = {
        class      = "^$",
        title      = "^$",
        xwayland   = true,
        float      = true,
        fullscreen = false,
        pin        = false,
    },

    no_focus = true,
})

-- Layer rules also return a handle.
-- local overlayLayerRule = hl.layer_rule({
--     name  = "no-anim-overlay",
--     match = { namespace = "^my-overlay$" },
--     no_anim = true,
-- })
-- overlayLayerRule:set_enabled(false)

-- Hyprland-run windowrule
hl.window_rule({
    name  = "move-hyprland-run",
    match = { class = "hyprland-run" },

    move  = "20 monitor_h-120",
    float = true,
})

-- Portal dialogs (the "where do you want to save this?" chooser that
-- scripts/screenshot.sh opens, plus any app's file picker) should hover over
-- the layout instead of tiling into it and shoving everything aside.
hl.window_rule({
    name   = "float-portal-dialogs",
    match  = { class = "^xdg-desktop-portal-gtk$" },

    float  = true,
    center = true,
    size   = "900 600",
})

-- nmtui (scripts/nmtui.sh): the window is invisible, only the dialog shows.
hl.window_rule({
    name        = "nmtui-dialog",
    match       = { class = "^nmtui$" },

    float       = true,
    center      = true,
    size        = "760 640",
    border_size = 0,
    rounding    = 0,
    no_blur     = true,
    no_shadow   = true,
    opacity     = "1.0 1.0",
})
