-- LG TV on HDMI-A-1.
--
-- The TV's EDID lists 1280x720@60 as "preferred", but that is a CTA (TV-class)
-- timing: the TV overscans it (crops ~1-2% on every side) and rescales it onto
-- its 1366x768 panel (banding on fine detail). 1360x768 is a PC-class timing
-- the TV maps ~1:1 with no overscan - verified with a test pattern.
--
-- Kept out of monitors.lua on purpose: scale-toggle.sh rewrites *every*
-- `scale = "..."` line in that file, which would clobber this one.
-- position = "auto" keeps the TV to the right of the laptop panel whatever the
-- laptop scale is. Rollback: ~/Documents/System/backups/lg-tv-display_*/restore.sh
--
-- scale 0.8 = chosen for a smaller UI (logical 1700x960). For this mode Hyprland only
-- keeps scales whose logical size is whole pixels: below 1.0 that is just 0.8; 0.95 and
-- 0.90 silently snap back to 1.0 (unless debug:disable_scale_checks, which looked soft).
-- Browser text is soft at 0.8; the sharp alternative is scale 1.0 + per-app sizes.
-- Back to scale 1.0: ~/Documents/System/backups/lg-tv-scale-kitty_*/restore.sh
hl.monitor({
    output   = "HDMI-A-1",
    mode     = "1360x768@59.80",
    position = "auto",
    scale    = "0.8",
})
