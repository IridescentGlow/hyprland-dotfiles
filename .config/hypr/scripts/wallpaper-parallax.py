#!/usr/bin/env python3
"""
Smooth parallax wallpaper for Hyprland.

Renders the wallpaper into a gtk4-layer-shell surface on the `bottom` layer
(above whatever awww/swww has on `background`, below every real window) and
slides it horizontally when the active workspace changes. The image is a
single GPU texture that gets re-blitted at a new offset each frame, driven by
a critically-damped spring, so the motion is continuous at the monitor's
refresh rate rather than a series of discrete crops.

  daemon:        wallpaper-parallax.py
  change image:  wallpaper-parallax.py --set /path/to/image.jpg
  nudge/retune:  wallpaper-parallax.py --reload
  pre-scale:     wallpaper-parallax.py --warm /path/a.jpg /path/b.png ...

Layered wallpapers (multi-layer parallax, the hyprlax idea): an image with a
`<name>.layers/layers.json` next to it. The image itself is the flattened
preview (what the switcher, pywal and rofi use); the daemon draws the layers
instead, back to front, each panning `shift_multiplier` times as far as a
plain image would -- small for the distance, above 1 for the foreground:

  {"layers": [{"file": "0-sky.png", "shift_multiplier": 0.1}, ...]}

A layer needs shift_multiplier x the pan travel of spare width; the layer
with the least spare for its speed decides how far the whole scene pans.

GIFs and videos (.mp4 .webm .mkv .mov) pan like any image: ffmpeg decodes
them on a loop in a thread, and each frame becomes the texture of a single
moving layer. GIFs keep their native size and are scaled up with nearest-
neighbour (pixel art stays crisp); videos are scaled to the screen by ffmpeg
-- on the Intel GPU through VA-API when intel-media-driver is installed --
and handed over as NV12 (BT.709), a third of the bytes of RGB. Decoding
stops once another wallpaper has wiped over it, and pauses while a
fullscreen window hides it on every monitor.

Moving the pointer over the wallpaper pushes it around like a thick liquid,
which then settles (a small fluid simulation on the GPU, liquid-wallpaper/).
It costs nothing while the pointer is elsewhere. PARALLAX_LIQUID=0 turns it
off, and without the built library the wallpaper is drawn as before.

Tunables live in CONFIG below. Each also reads an env var, which is read once
at startup -- so to try a setting, restart the daemon with it set:

  wallpaper-parallax.py --quit
  PARALLAX_PAN_PER_WS=300 wallpaper-parallax.py &

Edit CONFIG to make a value stick, since autostart launches it with no env.
"""

import os
import socket
import sys


# ----------------------------------------------------------- fast client ----
# --set/--reload/--quit only write one line to the daemon's socket. Doing that
# before importing GTK makes a wallpaper change start ~100 ms sooner.

def _socket_path():
    # Same place GLib.get_user_runtime_dir() resolves to.
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp",
                        "hypr-wallpaper-parallax.sock")


def send_command(command):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2.0)
            s.connect(_socket_path())
            s.sendall((command + "\n").encode())
        return 0
    except OSError as exc:
        print(f"parallax daemon not reachable ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__" and len(sys.argv) > 1:
    _flag = sys.argv[1]
    if _flag == "--set":
        if len(sys.argv) < 3:
            print("usage: wallpaper-parallax.py --set <image>", file=sys.stderr)
            sys.exit(2)
        sys.exit(send_command("img " + os.path.abspath(os.path.expanduser(sys.argv[2]))))
    if _flag == "--reload":
        sys.exit(send_command("reload"))
    if _flag == "--quit":
        sys.exit(send_command("quit"))


import ctypes

# gtk4-layer-shell must be loaded before GTK initialises the Wayland display,
# otherwise its protocol hook never gets installed.
ctypes.CDLL("libgtk4-layer-shell.so.0")

import atexit
import fcntl
import glob
import hashlib
import itertools
import json
import math
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
gi.require_version("Gtk4LayerShell", "1.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    Gio,
    GLib,
    Graphene,
    Gsk,
    Gtk,
)
from gi.repository import Gtk4LayerShell as LayerShell  # noqa: E402

try:  # GLib.unix_signal_add moved namespaces in newer pygobject
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix  # noqa: E402

    unix_signal_add = GLibUnix.signal_add
except (ValueError, ImportError):
    unix_signal_add = GLib.unix_signal_add


# ---------------------------------------------------------------- config ----

def _env(name, default, cast=float):
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return cast(raw)
    except ValueError:
        return default


CONFIG = {
    # Horizontal travel per workspace step, in logical pixels. The whole point
    # of the effect -- bigger is more dramatic. The image is scaled up if it
    # isn't wide enough to cover the full travel.
    "pan_per_ws": _env("PARALLAX_PAN_PER_WS", 180.0),

    # Highest workspace that still moves the wallpaper. Workspace N sits at the
    # far end of the pan; anything above it is clamped there.
    "workspaces": int(_env("PARALLAX_WORKSPACES", 10, int)),

    # Spring constants for the pan. `stiffness` sets how fast it travels,
    # `damping_ratio` how it arrives: 1.0 glides to a stop with no overshoot,
    # ~0.75 adds a little bounce. Raise stiffness for a snappier feel.
    "stiffness": _env("PARALLAX_STIFFNESS", 180.0),
    "damping_ratio": _env("PARALLAX_DAMPING", 1.0),

    # Seconds for the wipe when the wallpaper image itself changes. The new
    # image is revealed by a hard edge sweeping left to right.
    "wipe_duration": _env("PARALLAX_WIPE", 0.45),

    # Zoom past cover-fit. 1.0 means the image is never scaled up beyond what
    # it takes to fill the screen, so nothing is cropped to make room for the
    # pan -- instead the pan shrinks to whatever width the image actually has
    # spare. Raise it only if you want more motion out of a 16:9 image and
    # don't mind losing some top and bottom.
    "max_zoom": _env("PARALLAX_MAX_ZOOM", 1.0),

    # Animated wallpapers: frame-rate cap (videos are often 60 fps), and how
    # far past cover fit one may zoom to get some pan -- 16:9 pixel-art GIFs
    # have little spare width on a 16:10 screen. Costs that much top/bottom.
    "anim_fps": _env("PARALLAX_ANIM_FPS", 30.0),
    "anim_max_zoom": _env("PARALLAX_ANIM_ZOOM", 1.2),

    # The pointer's liquid warp. `liquid` = how far the picture follows the
    # flow (0 = off), `liquid_limit` = the furthest it may shift, in logical
    # pixels, `liquid_radius` = the size of the pointer's touch in screen
    # heights, `liquid_relax` = how fast it settles (per second).
    "liquid": _env("PARALLAX_LIQUID", 0.045),
    "liquid_limit": _env("PARALLAX_LIQUID_LIMIT", 55.0),
    "liquid_radius": _env("PARALLAX_LIQUID_RADIUS", 0.034),
    "liquid_relax": _env("PARALLAX_LIQUID_RELAX", 2.6),
}

LIQUID_LIB = os.path.expanduser("~/.local/lib/hypr/liquid-wallpaper.so")

STATE_DIR = os.path.join(
    GLib.get_user_state_dir(), "hypr-wallpaper-parallax"
)
STATE_FILE = os.path.join(STATE_DIR, "wallpaper")

FALLBACK_WALLPAPERS = [
    os.path.expanduser("~/Pictures/system/ultra-wide-wallpapers/earth-from-space.jpg"),
    os.path.expanduser("~/.cache/wal/current_wallpaper"),
    os.path.expanduser("~/Pictures/wallpaper3.jpg"),
]


def control_socket_path():
    runtime = GLib.get_user_runtime_dir()
    return os.path.join(runtime, "hypr-wallpaper-parallax.sock")


def smoothstep(t):
    """Ease the wipe edge in and out so it starts and stops without a jolt."""
    t = min(1.0, max(0.0, t))
    return t * t * (3.0 - 2.0 * t)


def log(*a):
    print("[parallax]", *a, file=sys.stderr, flush=True)


DEBUG = bool(os.environ.get("PARALLAX_DEBUG"))


def dlog(*a):
    if DEBUG:
        print("[parallax:dbg]", *a, file=sys.stderr, flush=True)


# ------------------------------------------------------------ hyprland ipc ---

def hypr_socket_dir():
    runtime = GLib.get_user_runtime_dir()
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig:
        path = os.path.join(runtime, "hypr", sig)
        if os.path.isdir(path):
            return path
    # Launched without the env var (manual start, systemd unit): pick the
    # most recently created instance directory.
    candidates = [p for p in glob.glob(os.path.join(runtime, "hypr", "*")) if os.path.isdir(p)]
    if not candidates:
        return None
    return max(candidates, key=os.path.getmtime)


def hypr_query(command):
    """Send a request over Hyprland's .socket.sock and return the reply."""
    sock_dir = hypr_socket_dir()
    if not sock_dir:
        return None
    path = os.path.join(sock_dir, ".socket.sock")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.0)
            s.connect(path)
            s.sendall(command.encode())
            chunks = []
            while True:
                data = s.recv(65536)
                if not data:
                    break
                chunks.append(data)
        return b"".join(chunks).decode(errors="replace")
    except OSError as exc:
        log("hyprctl query failed:", exc)
        return None


def active_workspace_per_monitor():
    """{connector_name: workspace_id} for every monitor Hyprland knows about."""
    raw = hypr_query("j/monitors")
    if not raw:
        return {}
    try:
        monitors = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    out = {}
    for mon in monitors:
        ws = mon.get("activeWorkspace") or {}
        wid = ws.get("id")
        if isinstance(wid, int):
            out[mon.get("name")] = wid
    return out


def hidden_by_fullscreen():
    """True when every monitor shows a fullscreen window (not a maximised one,
    which leaves the bar and gaps): nothing of the wallpaper is visible then."""
    try:
        shown = {(m.get("specialWorkspace") or {}).get("id") or m["activeWorkspace"]["id"]
                 for m in json.loads(hypr_query("j/monitors") or "[]")}
        full = {c["workspace"]["id"] for c in json.loads(hypr_query("j/clients") or "[]")
                if int(c.get("fullscreen") or 0) >= 2}
    except (ValueError, KeyError, TypeError):
        return False
    return bool(shown) and shown <= full


# ------------------------------------------------------------ liquid warp ----

def load_liquid():
    """The renderer built by liquid-wallpaper/build.sh, or None."""
    if CONFIG["liquid"] <= 0:
        return None
    try:
        lib = ctypes.CDLL(LIQUID_LIB)
    except OSError as exc:
        log("no liquid effect:", exc)
        return None
    f, p, i = ctypes.c_float, ctypes.c_void_p, ctypes.c_int
    ids = ctypes.POINTER(ctypes.c_uint)
    lib.liquid_new.restype, lib.liquid_new.argtypes = p, [f]
    for name, args in (
        ("free", [p]), ("clear", [p]), ("begin", []), ("delete", [ids]),
        ("step", [p] + [f] * 10),
        ("upload", [ids, i, i, i, i, ctypes.c_char_p]),
        ("draw", [p, ids, i] + [f] * 11),
    ):
        fn = getattr(lib, "liquid_" + name)
        fn.restype, fn.argtypes = None, args
    return lib


class LiquidArea:
    """A GtkGLArea drawing a ParallaxSurface's scenes through the fluid."""

    SETTLE = 2.4        # seconds after the last push until it is still again

    def __init__(self, surface, lib):
        self.surface, self.lib, self.sim = surface, lib, None
        self.failed = False
        self._textures = {}            # id(layer) -> [layer, ids, kind, shown texture]
        self._dt = 0.0
        self._at = None                # pointer, 0..1, y up; None = not over us
        self._from = None              # where the last step left it
        self._idle = self.SETTLE
        self.area = Gtk.GLArea()
        self.area.set_allowed_apis(Gdk.GLAPI.GLES)
        self.area.set_required_version(3, 0)
        self.area.set_auto_render(False)
        self.area.set_can_target(False)
        self.area.connect("realize", self._on_realize)
        self.area.connect("unrealize", self._on_unrealize)
        self.area.connect("render", self._on_render)
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", self._on_enter)
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        surface.add_controller(motion)

    # -- pointer -----------------------------------------------------------

    def _point(self, x, y):
        w, h = max(self.surface.get_width(), 1), max(self.surface.get_height(), 1)
        return x / w, 1.0 - y / h

    def _on_enter(self, _c, x, y):
        self._at = self._from = self._point(x, y)     # arriving is no push

    def _on_motion(self, _c, x, y):
        self._at = self._point(x, y)
        if self._from is None:
            self._from = self._at
        if self._at != self._from:
            self._idle = 0.0
            self.surface._start_ticking()

    def _on_leave(self, _c):
        self._at = self._from = None

    def tick(self, dt):
        """Called every frame while something moves; False once it is still."""
        if self.failed or self._idle >= self.SETTLE:
            return False
        self._idle += dt
        self._dt += dt
        return True

    # -- GL ----------------------------------------------------------------

    def _on_realize(self, area):
        area.make_current()
        w, h = max(self.surface.get_width(), 1), max(self.surface.get_height(), 1)
        if area.get_error() is None:
            self.sim = self.lib.liquid_new(w / h if h > 1 else 1.6)
        if not self.sim:
            log("no liquid effect: OpenGL is not usable")
            self.failed = True
            self.surface.queue_draw()

    def _on_unrealize(self, area):
        area.make_current()
        if area.get_error() is None:
            for _, ids, _, _ in self._textures.values():
                self.lib.liquid_delete(ids)
            if self.sim:
                self.lib.liquid_free(self.sim)
        self._textures.clear()
        self.sim = None

    def _upload(self, layer):
        """The layer's GL texture, filled again if its picture changed."""
        entry = self._textures.get(id(layer))
        animated = isinstance(layer, AnimatedSource)
        shown = layer.serial if animated else layer
        if entry is None:
            kind = (1 if layer.video else 2) if animated else 0
            entry = self._textures[id(layer)] = [layer, (ctypes.c_uint * 2)(), kind, None]
        if entry[3] == shown:
            return entry
        if animated:
            data, stride = (ctypes.c_char * len(layer.frame)).from_buffer(layer.frame), layer.w if layer.video else layer.w * 4
        else:
            down = Gdk.TextureDownloader.new(shown)
            down.set_format(Gdk.MemoryFormat.R8G8B8A8_PREMULTIPLIED)
            raw, stride = down.download_bytes()
            data = raw.get_data()
        self.lib.liquid_upload(entry[1], entry[2], layer.get_width(), layer.get_height(), stride, data)
        entry[3] = shown
        return entry

    def _step(self):
        dt, self._dt = min(self._dt, 1.0 / 30.0), 0.0
        if dt <= 0.0:
            return
        if self._idle >= self.SETTLE:
            self.lib.liquid_clear(self.sim)
            return
        a, b = self._from, self._at
        push = grip = 0.0
        vx = vy = 0.0
        if a is not None and a != b:
            aspect = self.surface.get_width() / max(self.surface.get_height(), 1)
            vx, vy = (b[0] - a[0]) * aspect / dt, (b[1] - a[1]) / dt
            speed = math.hypot(vx, vy)
            push = min(1.0, 3.0 / max(speed, 1e-6))   # a flick is no gale
            grip = 1.0 - math.exp(-dt * 26.0)
            self._from = b
        a, b = a or (0.0, 0.0), b or (0.0, 0.0)
        self.lib.liquid_step(self.sim, dt, *a, *b, vx * push, vy * push, grip,
                             CONFIG["liquid_radius"], CONFIG["liquid_relax"])

    def _on_render(self, area, _context):
        s = self.surface
        width, height = s.get_width(), s.get_height()
        if not self.sim or width <= 0 or height <= 0:
            return False
        self._step()
        self.lib.liquid_begin()
        live = set()
        for scene, x0, x1 in s.visible_scenes(width):
            for layer, shift in scene:
                live.add(id(layer))
                if isinstance(layer, AnimatedSource) and layer.frame is None:
                    continue              # first frame not decoded yet
                rect = s._draw_rect(layer, shift, width, height)
                if rect is None:
                    continue
                _, ids, kind, _ = self._upload(layer)
                self.lib.liquid_draw(self.sim, ids, kind, width, height, area.get_scale_factor(),
                                     rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height(),
                                     x0, x1, CONFIG["liquid"], CONFIG["liquid_limit"])
        for key in [k for k in self._textures if k not in live]:
            self.lib.liquid_delete(self._textures.pop(key)[1])
        return True


# -------------------------------------------------------------- the widget ---

class ParallaxSurface(Gtk.Widget):
    """Draws a panorama scene at an animated horizontal offset."""

    __gtype_name__ = "ParallaxSurface"

    def __init__(self, loader):
        super().__init__()
        self._loader = loader

        # A scene is a tuple of (texture, shift) layers, back to front. A
        # plain image is one layer moving with the pan (shift 1.0); a layered
        # wallpaper's layers move at their own speeds, which is the depth; a
        # GIF or video is one AnimatedSource layer whose texture keeps changing.
        self._scene = None
        self._prev_scene = None
        self._wipe = 1.0          # 0 = old image fully covering, 1 = wipe done

        self._path = None         # wallpaper we want to be showing
        self._applied_path = None # wallpaper the current texture came from
        self._wipe_next = False   # wipe the next image swap?

        self._position = 0.0      # workspace position, 0 .. 1
        self._pan = 0.0           # current offset, logical px
        self._pan_target = 0.0
        self._velocity = 0.0

        self._tick_id = None
        self._last_frame_us = None
        self._snapshotted = False
        self._dbg_samples = []

        lib = load_liquid()
        self._liquid = LiquidArea(self, lib) if lib else None
        if self._liquid:
            self._liquid.area.set_parent(self)

    def dispose_children(self):
        if self._liquid:
            self._liquid.area.unparent()
            self._liquid = None

    def redraw(self):
        if self._liquid and not self._liquid.failed:
            self._liquid.area.queue_render()
        else:
            self.queue_draw()

    # -- geometry ----------------------------------------------------------

    @property
    def wanted_travel(self):
        steps = max(CONFIG["workspaces"] - 1, 1)
        return CONFIG["pan_per_ws"] * steps

    def _cover(self, texture, width, height):
        """Pure cover fit: the smallest scale that fills the screen.

        No extra zoom is applied, so nothing is cropped beyond what covering a
        1.6:1 screen with this image inevitably costs.
        """
        tw, th = texture.get_width(), texture.get_height()
        if tw <= 0 or th <= 0 or width <= 0 or height <= 0:
            return None
        scale = max(width / tw, height / th) * CONFIG["max_zoom"]
        cap = getattr(texture, "pan_zoom_cap", 1.0)
        if cap > 1.0:
            # an animation may zoom a little further, just enough to pan
            wanted = (width + self.wanted_travel) / (tw * scale)
            scale *= min(max(wanted, 1.0), cap)
        return scale, tw * scale, th * scale

    def travel_for(self, scene, width, height):
        """How far we can actually pan without zooming in past cover fit.

        A 21:9 panorama has thousands of spare pixels; a 16:9 image has only a
        few hundred. We use whatever is there rather than zooming to invent
        more, so the image is never cropped harder than cover fit requires.
        A layer moving at `shift` needs shift x travel of spare width, so in a
        layered scene the layer with the least spare for its speed decides.
        """
        if not scene:
            return 0.0
        travel = self.wanted_travel
        for texture, shift in scene:
            if shift <= 0.0:
                continue      # a layer that never moves needs no spare width
            fit = self._cover(texture, width, height)
            if fit is None:
                return 0.0
            travel = min(travel, max(fit[1] - width, 0.0) / shift)
        return travel

    def _draw_rect(self, texture, shift, width, height):
        """Where to blit `texture` so it covers the widget at the current pan."""
        fit = self._cover(texture, width, height)
        if fit is None:
            return None
        _, dw, dh = fit

        slack = max(dw - width, 0.0)
        # pan runs -travel/2 .. +travel/2; 0 is the centre of the image.
        x = -slack / 2.0 - self._pan * shift
        x = min(0.0, max(width - dw, x))
        y = -(dh - height) / 2.0
        return Graphene.Rect.alloc().init(x, y, dw, dh)

    def _draw_scene(self, snapshot, scene, width, height):
        for layer, shift in scene or ():
            if isinstance(layer, AnimatedSource):
                texture, filt = layer.texture, layer.filter
                if texture is None:
                    continue          # first frame not decoded yet
            else:
                texture, filt = layer, Gsk.ScalingFilter.TRILINEAR
            rect = self._draw_rect(layer, shift, width, height)
            if rect is not None:
                snapshot.append_scaled_texture(texture, filt, rect)

    def visible_scenes(self, width):
        """(scene, left, right) for what is on screen: two during a wipe."""
        wiping = self._prev_scene is not None and self._wipe < 1.0
        edge = width * smoothstep(self._wipe) if wiping else width
        if wiping:
            yield self._prev_scene, edge, width
        if self._scene:
            yield self._scene, 0, edge

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        if self._liquid and not self._liquid.failed:
            self.snapshot_child(self._liquid.area, snapshot)
            return
        if not self._snapshotted:
            self._snapshotted = True
            dlog("first snapshot", width, height, "scene:", self._scene)
        if width <= 0 or height <= 0:
            return

        bounds = Graphene.Rect.alloc().init(0, 0, width, height)
        snapshot.push_clip(bounds)

        wiping = self._prev_scene is not None and self._wipe < 1.0
        edge = width * smoothstep(self._wipe) if wiping else 0.0

        # The outgoing scene stays put; the new one is revealed over it by a
        # hard edge travelling left to right. No dissolve, no fade. Each is
        # clipped to its own side of the edge, so a scene with nothing drawn
        # yet (an animation before its first frame) never shows the other.
        if wiping:
            snapshot.push_clip(Graphene.Rect.alloc().init(edge, 0, width - edge, height))
            self._draw_scene(snapshot, self._prev_scene, width, height)
            snapshot.pop()

        if self._scene:
            if wiping:
                snapshot.push_clip(Graphene.Rect.alloc().init(0, 0, edge, height))
            self._draw_scene(snapshot, self._scene, width, height)
            if wiping:
                snapshot.pop()

        snapshot.pop()

    # -- state changes -----------------------------------------------------

    def set_workspace(self, workspace_id, animate=True):
        n = CONFIG["workspaces"]
        wid = workspace_id
        if wid < 1:
            wid = 1
        elif wid > n:
            wid = n
        self._position = (wid - 1) / max(n - 1, 1)        # 0 .. 1
        self._update_target(animate=animate)

    def _update_target(self, animate=True):
        """Recompute the pan target. Travel depends on the current image."""
        travel = self.travel_for(self._scene, self.get_width(), self.get_height())
        target = (self._position - 0.5) * travel
        if animate and abs(target - self._pan_target) < 0.01:
            return
        self._pan_target = target
        if animate:
            self._start_ticking()
        else:
            self._pan = target
            self._velocity = 0.0
            self.redraw()

    def set_image(self, path, animate=True):
        """Remember which wallpaper to show; load it as soon as we have a size."""
        self._path = os.path.realpath(os.path.expanduser(path))
        self._wipe_next = animate
        return self._ensure_texture()

    def do_size_allocate(self, width, height, baseline):
        dlog("size_allocate", width, height)
        # The texture is loaded at the size it will be drawn at, which we only
        # learn here -- so (re)load whenever the surface is sized.
        self._ensure_texture(width, height)
        if self._liquid:
            self._liquid.area.allocate(width, height, -1, None)

    def _ensure_texture(self, width=None, height=None):
        if not self._path:
            dlog("ensure_texture: no path yet")
            return False
        if width is None:
            width, height = self.get_width(), self.get_height()
        if width <= 0 or height <= 0:
            dlog("ensure_texture: not allocated", width, height)
            return False      # not allocated yet; do_size_allocate retries

        scale = self.get_scale_factor() or 1
        # Cover size is exactly what we draw, so a 7680px panorama doesn't sit
        # in VRAM at full size.
        target_w = int(width * CONFIG["max_zoom"] * scale)
        target_h = int(height * CONFIG["max_zoom"] * scale)

        scene = self._loader.load_scene(self._path, target_w, target_h)
        if scene is None:
            return False
        if scene is self._scene:
            self._update_target(animate=False)
            return True       # same image, same size: nothing to do

        new_image = self._path != self._applied_path
        if new_image and self._wipe_next and self._scene is not None:
            self._prev_scene = self._scene
            self._wipe = 0.0
        else:
            self._prev_scene = None
            self._wipe = 1.0

        self._scene = scene
        self._applied_path = self._path
        self._wipe_next = True

        # A new image can afford a different amount of travel.
        self._update_target(animate=False)

        if self._wipe < 1.0:
            self._start_ticking()
        else:
            self.redraw()
        return True

    # -- animation ---------------------------------------------------------

    def _start_ticking(self):
        if self._tick_id is None:
            self._last_frame_us = None
            self._dbg_samples = []
            self._tick_id = self.add_tick_callback(self._on_tick)

    def _on_tick(self, _widget, frame_clock):
        now = frame_clock.get_frame_time()
        if self._last_frame_us is None:
            self._last_frame_us = now
            return GLib.SOURCE_CONTINUE
        dt = (now - self._last_frame_us) / 1_000_000.0
        self._last_frame_us = now
        # A stall (vt switch, suspend) shouldn't make the spring explode.
        dt = min(dt, 1.0 / 30.0)

        moving = self._step_spring(dt)
        wiping = self._step_wipe(dt)
        flowing = self._liquid is not None and self._liquid.tick(dt)
        self.redraw()

        if DEBUG:
            self._dbg_samples.append((dt, self._pan))

        if moving or wiping or flowing:
            return GLib.SOURCE_CONTINUE

        if DEBUG and self._dbg_samples:
            total = sum(s[0] for s in self._dbg_samples)
            n = len(self._dbg_samples)
            track = " ".join(f"{p:.0f}" for _, p in self._dbg_samples[::4])
            dlog(
                f"animation: {n} frames in {total*1000:.0f}ms "
                f"({n/total:.0f} fps) pan track: {track}"
            )

        self._tick_id = None
        self._last_frame_us = None
        return GLib.SOURCE_REMOVE

    def _step_spring(self, dt):
        k = CONFIG["stiffness"]
        c = 2.0 * math.sqrt(k) * CONFIG["damping_ratio"]

        displacement = self._pan - self._pan_target
        # Sub-pixel residue isn't visible, so stop the frame clock rather than
        # chasing the asymptote and redrawing forever.
        if abs(displacement) < 0.5 and abs(self._velocity) < 10.0:
            self._pan = self._pan_target
            self._velocity = 0.0
            return False

        # Semi-implicit Euler, substepped so a long frame stays stable.
        substeps = max(1, int(dt / (1.0 / 240.0)))
        h = dt / substeps
        for _ in range(substeps):
            accel = -k * (self._pan - self._pan_target) - c * self._velocity
            self._velocity += accel * h
            self._pan += self._velocity * h
        return True

    def _step_wipe(self, dt):
        if self._prev_scene is None or self._wipe >= 1.0:
            return False
        duration = max(CONFIG["wipe_duration"], 0.01)
        self._wipe = min(1.0, self._wipe + dt / duration)
        if self._wipe >= 1.0:
            self._prev_scene = None
            return False
        return True


# ------------------------------------------------------------ texture cache --

# Screen-sized copies of wallpapers. A full-resolution decode is slow -- a
# 15360x8640 JPEG takes ~1.8 s per monitor -- and it happens on the main thread
# right before the wipe can start. A cached copy decodes in a few ms.
CACHE_DIR = os.path.join(GLib.get_user_cache_dir(), "hypr-wallpaper-parallax")
CACHE_MIN_DECODE_US = 80_000   # only cache images slower than this to decode
CACHE_MAX_FILES = 64


def cover_size(src_w, src_h, target_w, target_h):
    """Size to decode a src_w x src_h image at so it covers the target box."""
    # Cover the requested box, but never load bigger than the source --
    # any upscaling is cheaper done by the GPU at draw time.
    scale = min(max(target_w / src_w, target_h / src_h), 1.0)
    out_w = max(1, int(round(src_w * scale)))
    out_h = max(1, int(round(src_h * scale)))
    # Stay inside the usual 8192px GL texture limit.
    if out_w > 8192 or out_h > 8192:
        shrink = min(8192 / out_w, 8192 / out_h)
        out_w = max(1, int(out_w * shrink))
        out_h = max(1, int(out_h * shrink))
    return out_w, out_h


def _source_key(path):
    st = os.stat(path)
    return hashlib.sha1(f"{path}:{st.st_mtime_ns}:{st.st_size}".encode()).hexdigest()[:16]


def cached_copy(path, box_w, box_h):
    """The smallest cached copy of `path` that covers a box_w x box_h screen,
    as (file, width, height), or None. Copies keep the source's aspect, so a
    copy covers the box when it is at least as large in both directions --
    no need to read the (possibly huge) original to know."""
    try:
        key = _source_key(path)
    except OSError:
        return None
    best = None
    for f in glob.glob(os.path.join(CACHE_DIR, key + "-*x*.*")):
        try:
            w, h = (int(n) for n in os.path.basename(f)[17:].split(".")[0].split("x"))
        except ValueError:
            continue
        # 1px slack for rounding in cover_size().
        if w >= box_w - 1 and h >= box_h - 1 and (best is None or w * h < best[0]):
            best = (w * h, f, w, h)
    return best[1:] if best else None


def save_copy(path, pixbuf):
    """Cache `pixbuf`, an already-scaled decode of `path`. Thread-safe."""
    try:
        key = _source_key(path)
        os.makedirs(CACHE_DIR, exist_ok=True)
        ext, kind, opts = (("png", "png", ([], [])) if pixbuf.get_has_alpha()
                           else ("jpg", "jpeg", (["quality"], ["95"])))
        final = os.path.join(
            CACHE_DIR, f"{key}-{pixbuf.get_width()}x{pixbuf.get_height()}.{ext}")
        tmp = f"{final}.{threading.get_ident()}.tmp"
        pixbuf.savev(tmp, kind, *opts)
        os.replace(tmp, final)
        # Oldest copies go first once the cache is full.
        files = sorted(glob.glob(os.path.join(CACHE_DIR, "*-*x*.*")), key=os.path.getmtime)
        for old in files[:-CACHE_MAX_FILES]:
            os.remove(old)
    except Exception as exc:
        log("cannot cache", path, exc)


VIDEO_EXTS = (".mp4", ".webm", ".mkv", ".mov")


def is_gif(path):
    return path.lower().endswith(".gif")


def is_video(path):
    return path.lower().endswith(VIDEO_EXTS)


def is_animated(path):
    return is_gif(path) or is_video(path)


_VAAPI = None


def vaapi_device():
    """The Intel GPU's render node if ffmpeg can decode on it through VA-API
    (needs intel-media-driver), else None. Asked again for each video until
    it works, so installing the driver needs no restart."""
    global _VAAPI
    if not _VAAPI:
        _VAAPI = ""
        for node in sorted(glob.glob("/sys/class/drm/renderD*")):
            try:
                if open(os.path.join(node, "device/vendor")).read().strip() != "0x8086":
                    continue
            except OSError:
                continue
            dev = "/dev/dri/" + os.path.basename(node)
            ok = subprocess.run(
                ["ffmpeg", "-v", "error", "-init_hw_device", f"vaapi=va:{dev}",
                 "-f", "lavfi", "-i", "color=black:s=64x64", "-frames:v", "1",
                 "-vf", "format=nv12,hwupload", "-f", "null", "-"],
                capture_output=True, timeout=10).returncode == 0
            if ok:
                _VAAPI = dev
            break
        log("video decode:", f"VA-API on {_VAAPI}" if _VAAPI else "software (install intel-media-driver for VA-API)")
    return _VAAPI or None


def probe(path):
    """(width, height, fps) of a GIF's or video's first video stream."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate", "-of", "json", path],
        capture_output=True, text=True, timeout=15).stdout
    s = json.loads(out)["streams"][0]

    def rate(r):
        num, _, den = (r or "0/1").partition("/")
        return float(num) / float(den or 1) if float(den or 1) else 0.0
    fps = rate(s.get("avg_frame_rate")) or rate(s.get("r_frame_rate")) or 25.0
    return int(s["width"]), int(s["height"]), fps


class AnimatedSource:
    """A GIF or video as a layer whose texture changes every frame.

    ffmpeg decodes it on an endless loop into raw frames on a pipe. A reader
    thread fetches one frame per tick of a main-loop timer, which paces ffmpeg
    too (it blocks on the full pipe), so nothing runs ahead or piles up; the
    timer turns the frame into a texture and asks for a redraw. Width/height
    are the frame's, so the parallax maths treats it like any texture."""

    def __init__(self, path, box_h, on_frame):
        self.path = path
        self._on_frame = on_frame
        self.frame = None         # the picture shown, as raw bytes
        self.serial = 0           # goes up with every new picture
        self._texture = (0, None)
        self.pan_zoom_cap = CONFIG["anim_max_zoom"]
        src_w, src_h, src_fps = probe(path)
        self.video = is_video(path)
        self.fps = max(1.0, min(src_fps, CONFIG["anim_fps"])) if self.video else min(src_fps or 10.0, 60.0)
        if self.video:
            # scale to the screen height in ffmpeg; NV12 wants even sizes
            self.h = max(2, min(box_h, src_h) // 2 * 2)
            self.w = max(2, round(src_w * self.h / src_h / 2) * 2)
            self.frame_bytes = self.w * self.h * 3 // 2
            self.filter = Gsk.ScalingFilter.LINEAR
        else:
            # native size: the GPU scales it up, nearest-neighbour for pixel art
            self.w, self.h = src_w, src_h
            self.frame_bytes = self.w * self.h * 4
            self.filter = Gsk.ScalingFilter.NEAREST
        self._pending = None
        self._want = threading.Event()
        self._lock = threading.Lock()
        self._proc = None
        self._tick_id = None
        self._stopped = False
        self.paused = False       # nothing shows it: keep the frame, decode no more
        if self.video:
            p = Gdk.CicpParams.new()
            # BT.709 matrix, limited range, shown with the sRGB curve: what
            # video players do (BT.709's own curve renders ~6 % too bright)
            p.set_color_primaries(1)
            p.set_transfer_function(13)
            p.set_matrix_coefficients(1)
            p.set_range(Gdk.CicpRange.NARROW)
            self._color_state = p.build_color_state()

    @property
    def texture(self):
        """The frame as a GdkTexture; made only when asked for (the liquid
        renderer uploads `frame` itself)."""
        if self._texture[0] != self.serial:
            self._texture = (self.serial, self._make_texture(bytes(self.frame)))
        return self._texture[1]

    def get_width(self):
        return self.w

    def get_height(self):
        return self.h

    def _command(self):
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-stream_loop", "-1"]
        if self.video:
            dev = vaapi_device()
            if dev:
                cmd += ["-hwaccel", "vaapi", "-hwaccel_device", dev, "-hwaccel_output_format", "vaapi",
                        "-i", self.path, "-an", "-sn",
                        "-vf", f"fps={self.fps},scale_vaapi=w={self.w}:h={self.h}:format=nv12,hwdownload,format=nv12"]
            else:
                cmd += ["-i", self.path, "-an", "-sn",
                        "-vf", f"fps={self.fps},scale={self.w}:{self.h}:flags=fast_bilinear,format=nv12"]
        else:
            cmd += ["-i", self.path, "-vf", f"fps={self.fps},format=bgr0"]
        return cmd + ["-f", "rawvideo", "pipe:1"]

    def start(self):
        try:
            self._proc = subprocess.Popen(self._command(), stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                          bufsize=0)
        except OSError as exc:
            log("cannot start ffmpeg:", exc)
            return
        threading.Thread(target=self._reader, daemon=True).start()
        self._want.set()
        self._tick_id = GLib.timeout_add(max(1, int(1000 / self.fps)), self._tick)
        log(f"playing {os.path.basename(self.path)} {self.w}x{self.h} @ {self.fps:.1f} fps")

    def _reader(self):
        pipe = self._proc.stdout
        try:                                 # 1 MiB instead of 64 KiB: 16x fewer wake-ups
            fcntl.fcntl(pipe, fcntl.F_SETPIPE_SZ, 1 << 20)
        except OSError:
            pass
        # Three buffers in turn: one shown, one waiting, one being filled.
        buffers = itertools.cycle([bytearray(self.frame_bytes) for _ in range(3)])
        while not self._stopped:
            self._want.wait()
            self._want.clear()
            if self._stopped:
                break
            buf = next(buffers)
            view, got = memoryview(buf), 0
            while got < self.frame_bytes:
                n = pipe.readinto(view[got:])
                if not n:
                    if not self._stopped:
                        log("ffmpeg stopped early on", os.path.basename(self.path))
                    return
                got += n
            with self._lock:
                self._pending = buf

    def _tick(self):
        if self._stopped:
            return GLib.SOURCE_REMOVE
        if self.paused:                      # ffmpeg waits on the full pipe
            return GLib.SOURCE_CONTINUE
        with self._lock:
            data, self._pending = self._pending, None
        if data is not None:
            self._want.set()                 # fetch the next one meanwhile
            if self.video or data != self.frame:   # GIFs repeat frames at our fps
                self.frame = data
                self.serial += 1
                self._on_frame()
        return GLib.SOURCE_CONTINUE

    def _make_texture(self, data):
        b = Gdk.MemoryTextureBuilder.new()
        b.set_bytes(GLib.Bytes.new(data))
        b.set_width(self.w)
        b.set_height(self.h)
        if self.video:
            b.set_format(Gdk.MemoryFormat.G8_B8R8_420)
            b.set_stride_for_plane(0, self.w)
            b.set_offset(0, 0)
            b.set_stride_for_plane(1, self.w)
            b.set_offset(1, self.w * self.h)
            b.set_color_state(self._color_state)
        else:
            b.set_format(Gdk.MemoryFormat.B8G8R8X8)
            b.set_stride(self.w * 4)
        return b.build()

    def stop(self):
        if self._stopped:
            return
        self._stopped = True
        self._want.set()
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        if self._proc and self._proc.poll() is None:
            # SIGKILL, not SIGTERM: ffmpeg sits blocked writing to the full
            # pipe nobody reads any more, and only checks for SIGTERM between
            # frames, so it would never exit. There is nothing to save.
            self._proc.kill()
            threading.Thread(target=self._reap, daemon=True).start()
        log("stopped", os.path.basename(self.path))

    def _reap(self):
        self._proc.wait()
        try:
            self._proc.stdout.close()
        except OSError:
            pass


def layers_manifest(path):
    """[(layer file, shift multiplier), ...] if `path` is a layered wallpaper's
    preview (see the module docstring), else None."""
    folder = os.path.splitext(path)[0] + ".layers"
    try:
        with open(os.path.join(folder, "layers.json")) as fh:
            layers = json.load(fh)["layers"]
        out = [(os.path.join(folder, layer["file"]), float(layer.get("shift_multiplier", 1.0)))
               for layer in layers]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if os.path.isdir(folder):
            log("bad layers.json in", folder, exc)
        return None
    return out or None


def monitor_box():
    """Largest surface size, in buffer pixels, over all current monitors."""
    try:
        monitors = json.loads(hypr_query("j/monitors") or "[]")
    except json.JSONDecodeError:
        monitors = []
    box_w = box_h = 0
    for mon in monitors:
        scale = mon.get("scale") or 1.0
        factor = math.ceil(scale)   # GTK's integer scale factor
        box_w = max(box_w, round(mon["width"] / scale * factor))
        box_h = max(box_h, round(mon["height"] / scale * factor))
    return box_w, box_h


def warm_cache(paths):
    """Pre-scale `paths` for the current monitors, so switching to any of them
    never waits on a full-resolution decode. Run as a client, not the daemon."""
    box_w, box_h = monitor_box()
    if not box_w:
        print("warm: no monitors", file=sys.stderr)
        return 1
    box_w = int(box_w * CONFIG["max_zoom"])
    box_h = int(box_h * CONFIG["max_zoom"])
    made = 0
    for path in paths:
        path = os.path.realpath(os.path.expanduser(path))
        if is_animated(path) or layers_manifest(path):
            continue          # animations are decoded live; layered scenes draw their layers
        try:
            if cached_copy(path, box_w, box_h):
                continue      # already cached
            fmt, src_w, src_h = GdkPixbuf.Pixbuf.get_file_info(path)[0:3]
            if not fmt:
                continue
            out_w, out_h = cover_size(src_w, src_h, box_w, box_h)
            if (out_w, out_h) == (src_w, src_h):
                continue      # small enough to load directly
            save_copy(path, GdkPixbuf.Pixbuf.new_from_file_at_scale(path, out_w, out_h, False))
            made += 1
        except Exception as exc:
            print(f"warm: {path}: {exc}", file=sys.stderr)
    print(f"warm: {made} new, {len(paths) - made} already fine ({box_w}x{box_h})")
    return 0


class TextureLoader:
    """Loads images downscaled to roughly the size they'll be drawn at."""

    def __init__(self):
        self._cache = {}
        self._scenes = {}
        self._animations = {}     # path -> (AnimatedSource, its scene tuple)
        self.paused = False
        self.on_frame = lambda: None

    def load_scene(self, path, target_w, target_h):
        """The (texture, shift) layers to draw for `path`, back to front: one
        for a plain image, several for a layered wallpaper, one AnimatedSource
        for a GIF or video (shared by every monitor). None if it can't be
        loaded. The same tuple comes back for the same image and size, so
        callers can tell a real change by identity."""
        path = os.path.realpath(os.path.expanduser(path))
        if is_animated(path):
            if path not in self._animations:
                try:
                    source = AnimatedSource(path, monitor_box()[1] or target_h, lambda: self.on_frame())
                except Exception as exc:
                    log("cannot play", path, exc)
                    return None
                source.paused = self.paused and bool(self._animations)
                source.start()
                self._animations[path] = (source, ((source, 1.0),))
            return self._animations[path][1]
        key = (path, target_w // 64, target_h // 64)
        manifest = layers_manifest(path)
        if manifest is None:
            texture = self.load(path, target_w, target_h)
            if texture is None:
                return None
            cached = self._scenes.get(key)
            if cached and cached[0][0] is texture:
                return cached
            scene = ((texture, 1.0),)
        else:
            if key in self._scenes:
                return self._scenes[key]
            # Layers bypass the texture cache: a scene holds several, and
            # they would push each other (and the outgoing image) out of it.
            layers = []
            for file, shift in manifest:
                texture = self.load(file, target_w, target_h, keep=False)
                if texture is None:
                    return None
                layers.append((texture, shift))
            scene = tuple(layers)
        while len(self._scenes) >= 3:
            self._scenes.pop(next(iter(self._scenes)))
        self._scenes[key] = scene
        return scene

    def pause_animations(self, paused):
        if paused != self.paused:
            self.paused = paused
            for source, _ in self._animations.values():
                source.paused = paused

    def stop_animations(self, keep=None):
        """Stop decoding every animation except `keep` (a path)."""
        for path in list(self._animations):
            if path != keep:
                self._animations.pop(path)[0].stop()

    def load(self, path, target_w, target_h, keep=True):
        path = os.path.realpath(os.path.expanduser(path))
        key = (path, target_w // 64, target_h // 64)
        if key in self._cache:
            return self._cache[key]

        copy = cached_copy(path, target_w, target_h)
        if copy:
            # Checked before touching the original: just probing the header
            # of a huge JPEG takes GdkPixbuf over a second. A cached copy is
            # decoded once at its own size and shared by every monitor it
            # covers; the GPU does the small remaining scale.
            source, out_w, out_h = copy
            src_w, src_h = out_w, out_h
            key = (source,)
            if key in self._cache:
                return self._cache[key]
        else:
            source = path
            try:
                fmt, src_w, src_h = GdkPixbuf.Pixbuf.get_file_info(path)[0:3]
            except Exception as exc:  # unreadable / not an image
                log("cannot inspect", path, exc)
                return None
            if not fmt or not src_w or not src_h:
                log("not a loadable image:", path)
                return None
            out_w, out_h = cover_size(src_w, src_h, target_w, target_h)

        try:
            started = GLib.get_monotonic_time()
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                source, out_w, out_h, False
            )
            if (source == path
                    and GLib.get_monotonic_time() - started > CACHE_MIN_DECODE_US):
                threading.Thread(target=save_copy, args=(path, pixbuf), daemon=True).start()
            fmt = (
                Gdk.MemoryFormat.R8G8B8A8
                if pixbuf.get_has_alpha()
                else Gdk.MemoryFormat.R8G8B8
            )
            texture = Gdk.MemoryTexture.new(
                pixbuf.get_width(),
                pixbuf.get_height(),
                fmt,
                GLib.Bytes.new(pixbuf.get_pixels()),
                pixbuf.get_rowstride(),
            )
        except Exception as exc:
            log("cannot load", path, exc)
            return None

        # Keep a couple of entries so multi-monitor re-allocations and the
        # outgoing image of a wipe don't force a redecode.
        if keep:
            while len(self._cache) >= 4:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = texture
        log(f"loaded {os.path.basename(path)} "
            + ("from cached copy" if source != path else f"{src_w}x{src_h}")
            + f" -> {out_w}x{out_h}")
        return texture


# -------------------------------------------------------------------- app ----

class ParallaxApp:
    def __init__(self):
        self.app = Gtk.Application(
            application_id="dev.luminara.WallpaperParallax",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self.app.connect("activate", self.on_activate)
        self.loader = TextureLoader()
        # a new animation frame redraws every monitor's surface
        self.loader.on_frame = lambda: [s.redraw() for _, s in self.windows.values()]
        self.windows = {}          # GdkMonitor -> (window, surface)
        self.image_path = None
        self.hold = None
        self.event_stream = None
        self.control_service = None
        self.control_path = None
        self._hidden_check = None

    # -- lifecycle ---------------------------------------------------------

    def run(self):
        return self.app.run([])

    def on_activate(self, app):
        # Claim the control socket before building anything, so a second copy
        # bows out without ever putting a surface on screen.
        if not self.start_control_socket():
            app.quit()
            return

        self.hold = app.hold()
        # no ffmpeg outlives the daemon
        atexit.register(self.loader.stop_animations)
        self.image_path = self.initial_image()

        display = Gdk.Display.get_default()
        if display is None:
            log("no wayland display")
            app.quit()
            return

        # The window must not paint its theme background (Adwaita's
        # off-white), which shows while an animation decodes its first frame.
        css = Gtk.CssProvider()
        css.load_from_string("window.wallpaper-parallax { background: none; }")
        Gtk.StyleContext.add_provider_for_display(
            display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        monitors = display.get_monitors()
        monitors.connect("items-changed", lambda *_: self.sync_monitors())
        self.sync_monitors()

        self.connect_events()
        self.refresh_workspaces(animate=False)
        self.check_hidden()

    def initial_image(self):
        try:
            with open(STATE_FILE) as fh:
                saved = fh.read().strip()
            if saved and os.path.exists(saved):
                return saved
        except OSError:
            pass
        for candidate in FALLBACK_WALLPAPERS:
            if os.path.exists(candidate):
                return os.path.realpath(candidate)
        return None

    def save_state(self):
        if not self.image_path:
            return
        try:
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(STATE_FILE, "w") as fh:
                fh.write(self.image_path + "\n")
        except OSError as exc:
            log("cannot save state:", exc)

    # -- surfaces ----------------------------------------------------------

    def sync_monitors(self):
        display = Gdk.Display.get_default()
        if display is None:
            return
        # Keyed by the monitor object, not its connector name: a monitor
        # hot-plugged after startup (the TV) has no connector yet when GDK
        # announces it, and a guessed name never matched Hyprland's, so that
        # surface never got a workspace and the wallpaper stayed still.
        live = []
        monitors = display.get_monitors()
        for i in range(monitors.get_n_items()):
            monitor = monitors.get_item(i)
            live.append(monitor)
            if monitor not in self.windows:
                self.create_window(monitor)

        for monitor in list(self.windows):
            if monitor not in live:
                window, surface = self.windows.pop(monitor)
                surface.dispose_children()
                window.destroy()

    def create_window(self, monitor):
        window = Gtk.Window(application=self.app)
        window.set_decorated(False)
        window.add_css_class("wallpaper-parallax")

        LayerShell.init_for_window(window)
        # `bottom` keeps us above anything swww/awww painted on `background`
        # while staying under every ordinary window.
        LayerShell.set_layer(window, LayerShell.Layer.BOTTOM)
        LayerShell.set_namespace(window, "wallpaper-parallax")
        LayerShell.set_monitor(window, monitor)
        LayerShell.set_keyboard_mode(window, LayerShell.KeyboardMode.NONE)
        for edge in (
            LayerShell.Edge.TOP,
            LayerShell.Edge.BOTTOM,
            LayerShell.Edge.LEFT,
            LayerShell.Edge.RIGHT,
        ):
            LayerShell.set_anchor(window, edge, True)
        # Don't let panels reserve space away from us, and don't reserve any.
        LayerShell.set_exclusive_zone(window, -1)

        surface = ParallaxSurface(self.loader)
        if self.image_path:
            # Records the path; the texture itself is loaded once the
            # compositor has told us how big the surface is.
            surface.set_image(self.image_path, animate=False)
        window.set_child(self.with_lettering(surface))
        window.present()

        self.windows[monitor] = (window, surface)
        surface.connect("map", lambda *_: self.refresh_workspaces(animate=False))
        # The connector name can arrive after the monitor does.
        monitor.connect("notify::connector", lambda *_: self.refresh_workspaces(animate=False))
        log("surface created for", monitor.get_connector() or "(connector pending)")

    @staticmethod
    def with_lettering(surface):
        """The day's micro-season over the wallpaper, in Japanese mode (jp/season.py).
        Whatever goes wrong there, the wallpaper itself still shows."""
        try:
            sys.path.insert(0, os.path.expanduser("~/.config/hypr/jp"))
            import season
            overlay = Gtk.Overlay(child=surface)
            overlay.add_overlay(season.lettering())
            return overlay
        except Exception as e:
            log("no season lettering:", e)
            return surface

    # -- hyprland events ---------------------------------------------------

    def connect_events(self):
        sock_dir = hypr_socket_dir()
        if not sock_dir:
            log("no hyprland socket directory; parallax will not react")
            return
        path = os.path.join(sock_dir, ".socket2.sock")
        try:
            client = Gio.SocketClient.new()
            conn = client.connect(Gio.UnixSocketAddress.new(path), None)
        except GLib.Error as exc:
            log("cannot connect to event socket:", exc.message)
            return
        self.event_stream = Gio.DataInputStream.new(conn.get_input_stream())
        self._read_event()
        log("listening on", path)

    def _read_event(self):
        self.event_stream.read_line_async(
            GLib.PRIORITY_DEFAULT, None, self._on_event_line
        )

    def _on_event_line(self, stream, result):
        try:
            line, _ = stream.read_line_finish_utf8(result)
        except GLib.Error as exc:
            log("event socket error:", exc.message)
            return
        if line is None:
            log("event socket closed")
            return

        name = line.split(">>", 1)[0]
        if name in (
            "workspace",
            "workspacev2",
            "focusedmon",
            "focusedmonv2",
            "moveworkspace",
            "moveworkspacev2",
            "createworkspace",
            "createworkspacev2",
            "destroyworkspace",
            "destroyworkspacev2",
            "monitoradded",
            "monitoraddedv2",
            "monitorremoved",
        ):
            self.refresh_workspaces()
        if name in ("fullscreen", "workspace", "focusedmon", "closewindow", "movewindow",
                    "monitoradded", "monitorremoved") and not self._hidden_check:
            # a moment later: some of these are sent before the change is made
            self._hidden_check = GLib.timeout_add(200, self.check_hidden)

        self._read_event()

    def check_hidden(self):
        self._hidden_check = None
        self.loader.pause_animations(hidden_by_fullscreen())
        return GLib.SOURCE_REMOVE

    def refresh_workspaces(self, animate=True):
        mapping = active_workspace_per_monitor()
        if not mapping:
            return False
        for monitor, (_, surface) in self.windows.items():
            name = monitor.get_connector()
            if name in mapping:
                surface.set_workspace(mapping[name], animate=animate)
            elif len(mapping) == 1:
                # Single-output setups where the connector names disagree.
                surface.set_workspace(next(iter(mapping.values())), animate=animate)
        return False

    # -- control socket ----------------------------------------------------

    def start_control_socket(self):
        """Bind the control socket. False means another daemon owns it."""
        path = control_socket_path()
        if os.path.exists(path):
            if daemon_alive():
                log("another parallax daemon is already running; exiting")
                return False
            # Socket left behind by a crashed daemon -- reclaim it.
            try:
                os.unlink(path)
            except OSError as exc:
                log("cannot remove stale socket:", exc)
                return False

        service = Gio.SocketService.new()
        try:
            service.add_address(
                Gio.UnixSocketAddress.new(path),
                Gio.SocketType.STREAM,
                Gio.SocketProtocol.DEFAULT,
                None,
            )
        except GLib.Error as exc:
            log("cannot bind control socket:", exc.message)
            return False
        service.connect("incoming", self.on_control_connection)
        service.start()
        self.control_service = service
        self.control_path = path

        atexit.register(self.release_control_socket)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.on_signal)

        log("control socket at", path)
        return True

    def on_signal(self):
        log("shutting down")
        self.app.quit()
        return GLib.SOURCE_REMOVE

    def release_control_socket(self):
        if not self.control_path:
            return
        if self.control_service is not None:
            self.control_service.stop()
            self.control_service = None
        try:
            os.unlink(self.control_path)
        except OSError:
            pass
        self.control_path = None

    def on_control_connection(self, _service, connection, _source):
        stream = Gio.DataInputStream.new(connection.get_input_stream())

        def done(st, result):
            try:
                line, _ = st.read_line_finish_utf8(result)
            except GLib.Error:
                return
            if line:
                self.handle_command(line.strip())

        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, done)
        return True

    def show(self, path):
        changed = False
        for _, surface in self.windows.values():
            if surface.set_image(path, animate=True):
                changed = True
        if changed:
            self.image_path = path
            self.save_state()
        # The outgoing animation keeps playing under the wipe; stop decoding
        # it once the wipe is over (unless it was picked again meanwhile).
        GLib.timeout_add(int((CONFIG["wipe_duration"] + 0.3) * 1000),
                         lambda: self.loader.stop_animations(keep=self.image_path) and False)

    def handle_command(self, line):
        parts = line.split(" ", 1)
        cmd = parts[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "img" and arg:
            path = os.path.realpath(os.path.expanduser(arg))
            if not os.path.exists(path):
                log("no such image:", path)
                return
            self.show(path)
        elif cmd == "reload":
            if self.image_path:
                for _, surface in self.windows.values():
                    surface.set_image(self.image_path, animate=False)
            self.refresh_workspaces(animate=False)
        elif cmd == "quit":
            self.app.quit()


# -------------------------------------------------------------------- cli ----

def daemon_alive():
    """True if something is actually listening on the control socket."""
    path = control_socket_path()
    if not os.path.exists(path):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            s.connect(path)
        return True
    except OSError:
        return False


def main(argv):
    if len(argv) > 1:
        flag = argv[1]
        if flag == "--set":
            if len(argv) < 3:
                print("usage: wallpaper-parallax.py --set <image>", file=sys.stderr)
                return 2
            return send_command("img " + os.path.abspath(os.path.expanduser(argv[2])))
        if flag == "--reload":
            return send_command("reload")
        if flag == "--quit":
            return send_command("quit")
        if flag == "--warm":
            return warm_cache(argv[2:])
        if flag in ("-h", "--help"):
            print(__doc__)
            return 0
        print(f"unknown option {flag}", file=sys.stderr)
        return 2

    return ParallaxApp().run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
