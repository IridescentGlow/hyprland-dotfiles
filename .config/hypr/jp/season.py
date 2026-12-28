#!/usr/bin/env python3
"""The desktop's Japanese lettering: today's micro-season (七十二候).

The old calendar cuts the year into 24 solar terms (二十四節気) of three phases
each, 72 in all, every one named after what happens in nature in those five days.
seasons.json holds them as printed in the 略本暦 of 1874 (via ja.wikipedia.org).

  season.py             print today's
  lettering()           a GTK widget with it, for scripts/wallpaper-parallax.py:
                        shown while Japanese mode is on (SUPER+ALT+J)
"""
import datetime
import json
import math
import os

HERE = os.path.dirname(os.path.realpath(__file__))
STATE = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")


def sun_longitude(when):
    """Ecliptic longitude of the sun in degrees, good to about 0.01."""
    n = (when - datetime.datetime(2000, 1, 1, 12, tzinfo=datetime.timezone.utc)).total_seconds() / 86400
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    return (280.460 + 0.9856474 * n + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360


def today(when=None):
    """(solar term, phase, name, reading). The first phase starts at 315 degrees,
    each lasts 5; like the calendar, a day takes the phase it ends in (Japan's day)."""
    when = when or datetime.datetime.now(datetime.timezone.utc)
    japan = datetime.timezone(datetime.timedelta(hours=9))
    midnight = (when.astimezone(japan) + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    with open(os.path.join(HERE, "seasons.json"), encoding="utf-8") as fh:
        seasons = json.load(fh)
    return seasons[int(((sun_longitude(midnight) - 315) % 360) / 5) % 72]


CSS = """
.jp-season { color: rgba(255, 255, 255, 0.88); text-shadow: 0 1px 10px rgba(0, 0, 0, 0.35); }
.jp-season .name { font: 400 50px "Dela Gothic One"; }
.jp-season .reading { font: 500 13px "Noto Sans CJK JP"; opacity: 0.85; }
.jp-season .term { font: 700 13px "Noto Sans CJK JP"; border: 1.5px solid rgba(255, 255, 255, 0.75); border-radius: 5px; padding: 5px 4px; }
"""


def lettering():
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    css = Gtk.CssProvider()
    css.load_from_string(CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def column(name, line_height):
        label = Gtk.Label(valign=Gtk.Align.START, justify=Gtk.Justification.CENTER)
        label.add_css_class(name)
        attrs = Pango.AttrList()
        attrs.insert(Pango.attr_line_height_new_absolute(int(line_height * Pango.SCALE)))
        label.set_attributes(attrs)
        return label

    # right to left, as it is read: the season, how it is said, its solar term
    box = Gtk.Box(spacing=14, halign=Gtk.Align.END, valign=Gtk.Align.END, margin_end=52, margin_bottom=56,
                  can_target=False, visible=False)
    box.add_css_class("jp-season")
    term, reading, name = column("term", 17), column("reading", 17), column("name", 58)
    for label in (term, reading, name):
        box.append(label)

    def update(*_):
        on = os.path.exists(os.path.join(STATE, "jp-mode"))
        if on:
            words = today()
            for label, text in ((term, words[0]), (reading, words[3]), (name, words[2])):
                text = "\n".join(text)
                if label.get_text() != text:
                    label.set_text(text)
        box.set_visible(on)
        return GLib.SOURCE_CONTINUE

    update()
    GLib.timeout_add_seconds(900, update)
    box.watch = Gio.File.new_for_path(os.path.join(STATE, "jp-mode")).monitor_file(Gio.FileMonitorFlags.NONE, None)
    box.watch.connect("changed", update)
    return box


if __name__ == "__main__":
    print("　".join(today()))
