#!/usr/bin/env python3
"""Data for the hyprlock dashboard (~/.config/hypr/hyprlock.conf).

Every label runs `lockdata.py <section> [...]` on its own timer and shows what
it prints (Pango markup). Nothing here may ever make hyprlock wait: network
sections (weather, github) print from a cache and refresh it in a detached
child when it is stale.

  colors                 hyprlang colour variables, sourced by hyprlock.conf
  date                   "Wednesday 24 December"
  jpdate                 the same in kanji, in Japanese mode
  bardate                the kanji date for Waybar, coloured
  barcss                 that colour as CSS, for Waybar's visualiser
  weather temp|desc|day N
  todo                   ~/.config/hypr/lockscreen/todo.txt
  agenda                 iCal feeds in calendars.txt + agenda.txt
  art                    path of the current cover (image reload_cmd)
  gh header|gridimg|stats 0..3|activity|ago|footer|synced
  (system, music and the sci-fi cards: scifi.py)
  refresh weather|github force a refresh now (lockscreen.sh does, before locking)
"""
import colorsys
import datetime as dt
import hashlib
import html
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "hyprlock")
WAL = os.path.expanduser("~/.cache/wal/colors")
TODO = os.path.join(HERE, "todo.txt")
AGENDA = os.path.join(HERE, "agenda.txt")
CALENDARS = os.path.join(HERE, "calendars.txt")

WEATHER_MAX_AGE = 20 * 60
GITHUB_MAX_AGE = 30 * 60
CALENDAR_MAX_AGE = 15 * 60

os.makedirs(CACHE, exist_ok=True)

JP = os.path.exists(os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "jp-mode"))


def say(jp, en):
    """The text for the mode we're in (hypr/jp/jp.sh)."""
    return jp if JP else en


# ── colours ──────────────────────────────────────────────────────────────────

def _hex(c):
    return "#%02x%02x%02x" % tuple(round(v * 255) for v in c)


def palette():
    """accent (pastel, for the clock and highlights), text, plus hex strings."""
    try:
        cols = [l.strip() for l in open(WAL) if l.strip().startswith("#")]
        rgb = [tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)) for c in cols[1:7]]
        hls = [colorsys.rgb_to_hls(*c) for c in rgb]
        h, l, s = max(hls, key=lambda c: c[2] * (1 - abs(c[1] - 0.55)))
    except Exception:
        h, s = 0.42, 0.5
    accent = colorsys.hls_to_rgb(h, 0.82, min(max(s, 0.4), 0.6))
    text = colorsys.hls_to_rgb(h, 0.93, 0.25)
    bright = colorsys.hls_to_rgb(h, 0.77, 0.95 if s > 0.12 else 0.3)    # greys stay calm
    return {"accent": _hex(accent), "text": _hex(text), "bright": _hex(bright)}


def _current_image():
    """The picture pywal themed from: a still, or a frame of an animation."""
    try:
        path = open(os.path.join(os.path.dirname(WAL), "wal")).read().strip()
        if os.path.isfile(path):
            return path
    except OSError:
        pass
    return os.path.realpath(os.path.join(os.path.dirname(WAL), "current_wallpaper"))


def glow(path=None):
    """Three glowing colours for the shader cards: the wallpaper's own main
    hues, most present first. A picture with fewer hues gets close relatives
    of the ones it has, so nothing appears that the wallpaper hasn't got."""
    path = path or _current_image()
    try:
        key = f"{path} {os.path.getmtime(path)} v1"
        kept = json.loads(open(os.path.join(CACHE, "glow.json")).read())
        if kept["key"] == key:
            return kept["colors"]
    except (OSError, ValueError, KeyError):
        key = None if not os.path.exists(path) else f"{path} {os.path.getmtime(path)} v1"
    weight, sat = [0.0] * 72, [0.0] * 72          # by hue, 5 degrees each
    try:
        from PIL import Image
        im = Image.open(path)
        im.draft("RGB", (320, 320))
        im = im.convert("RGB")
        im.thumbnail((160, 160), Image.BOX)
        raw = im.tobytes()
        px = list(zip(raw[0::3], raw[1::3], raw[2::3]))
        for r, g, b in px:
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            if s * v > 0.10:
                i = int(h * 72) % 72
                w = (s * v) ** 1.5
                weight[i] += w
                sat[i] += w * s
        total = sum(weight) / len(px)
    except Exception:
        total = 0.0
    smooth = [sum(weight[(i + d) % 72] * k for d, k in ((-2, .5), (-1, .8), (0, 1), (1, .8), (2, .5))) for i in range(72)]
    away = lambda i, j: min((i - j) % 72, (j - i) % 72)
    picks = []
    for i in sorted(range(72), key=lambda i: -smooth[i]):
        if len(picks) == 3 or smooth[i] < 0.06 * max(smooth) or not smooth[i]:
            break
        if all(away(i, j) >= 6 for j in picks):   # 30 degrees apart
            picks.append(i)
    if total < 0.004 or not picks:                # greys: silver, faintly tinted
        h = colorsys.rgb_to_hls(*(int(palette()["accent"][i:i + 2], 16) / 255 for i in (1, 3, 5)))[0]
        hues = [(h, 0.22, 0.72), (h, 0.10, 0.85), (h, 0.35, 0.58)]
    else:
        def tone(i):
            near = [(i + d) % 72 for d in (-1, 0, 1)]
            s = sum(sat[k] for k in near) / max(sum(weight[k] for k in near), 1e-9)
            return (i + 0.5) / 72, min(max(s * 1.25, 0.45), 0.95)
        hues = [(*tone(i), 0.60) for i in picks]
        h, s, _ = hues[0]
        if len(hues) == 1:
            hues.append(((h + 0.055) % 1, s, 0.70))
        if len(hues) == 2:
            hues.append(((h - 0.055) % 1, s, 0.74))
    out = []
    for h, s, l in hues:
        c = colorsys.hls_to_rgb(h, l, s)
        # equally bright to the eye: lift deep blues, calm yellows
        lum = 0.21 * c[0] + 0.72 * c[1] + 0.07 * c[2]
        if lum < 0.42:
            c = [v + (1 - v) * (0.42 - lum) / (1 - lum) for v in c]
        out.append(_hex(c))
    if key:
        with open(os.path.join(CACHE, "glow.json"), "w") as fh:
            json.dump({"key": key, "colors": out}, fh)
    return out


def cmd_colors():
    for i, c in enumerate(glow(), 1):        # the shader cards
        print(f"$glow{i} = rgb({c.lstrip('#')})")
    p = palette()
    a, t = p["accent"].lstrip("#"), p["text"].lstrip("#")
    print(f"$accent = rgb({a})")
    print(f"$text = rgb({t})")
    print(f"$dim = rgba({t}d0)")
    print(f"$faint = rgba({t}40)")
    print(f"$rule = rgba({t}40)")
    # the clock's shadow: a deep shade of the wallpaper's own hue, not black
    r, g, b = (int(a[i:i + 2], 16) / 255 for i in (0, 2, 4))
    h = colorsys.rgb_to_hls(r, g, b)[0]
    print(f"$shadow = rgba({_hex(colorsys.hls_to_rgb(h, 0.13, 0.45)).lstrip('#')}59)")


P = palette()
ACCENT, TEXT = P["accent"], P["text"]


def span(text, color=None, alpha=None, size=None, weight=None, extra=""):
    attrs = []
    if color:
        attrs.append(f"foreground='{color}'")
    if alpha:
        # the glass is very clear: keep faint text readable on bright wallpapers
        # (under 40% is not text but the empty part of a bar: left alone)
        a = float(alpha.rstrip("%"))
        alpha = f"{round(45 + 0.55 * a) if a >= 40 else round(a)}%"
        attrs.append(f"alpha='{alpha}'")
    if size:
        attrs.append(f"size='{size}'")
    if weight:
        attrs.append(f"weight='{weight}'")
    if extra:
        attrs.append(extra)
    return f"<span {' '.join(attrs)}>{text}</span>"


# The lock screen's type: one family (Adwaita Sans, like the clock), titles 11
# semibold, text 11 medium, notes 10 regular and dimmer. Digits share one width
# so numbers don't wobble as they change.
TNUM = "font_features='tnum=1'"


def note(text):
    return span(text, alpha="76%", size="10pt", extra=TNUM + " letter_spacing='-200'")


def main_text(text, weight="medium"):
    return span(text, size="11pt", weight=weight, extra=TNUM)


def rows(lines, pitch):
    """Lines exactly `pitch` px apart, so they line up with their neighbours."""
    return f"<span line_height='{round(pitch * 1024)}'>" + "\n".join(lines) + "</span>"


def esc(s):
    return html.escape(s, quote=False)


def clip(s, n):
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ── cached network data ─────────────────────────────────────────────────────

def _cache_file(name):
    return os.path.join(CACHE, name + ".json")


def read_cache(name):
    try:
        with open(_cache_file(name)) as fh:
            return json.load(fh), os.path.getmtime(_cache_file(name))
    except (OSError, ValueError):
        return None, 0


def write_cache(name, data):
    tmp = _cache_file(name) + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh)
    os.replace(tmp, _cache_file(name))


def refresh_in_background(name, max_age):
    """Start a detached `refresh name` if the cache is stale and none is
    already running. Never waits."""
    _, mtime = read_cache(name)
    if time.time() - mtime < max_age:
        return
    lock = os.path.join(CACHE, name + ".lock")
    try:
        if time.time() - os.path.getmtime(lock) < 60:
            return            # a refresh is already on its way
    except OSError:
        pass
    open(lock, "w").close()
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "refresh", name],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def fetch_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def refresh_weather():
    data = fetch_json("https://wttr.in/?format=j1")
    cur = data["current_condition"][0]
    out = {
        "temp": cur["temp_C"],
        "feels": cur["FeelsLikeC"],
        "humidity": cur["humidity"],
        "desc": cur["weatherDesc"][0]["value"].strip(),
        "lat": data.get("nearest_area", [{}])[0].get("latitude"),
        "lon": data.get("nearest_area", [{}])[0].get("longitude"),
        "place": data.get("nearest_area", [{}])[0].get("areaName", [{}])[0].get("value", ""),
        "days": [{"date": d["date"], "max": d["maxtempC"], "min": d["mintempC"]} for d in data["weather"][:3]],
    }
    write_cache("weather", out)


GH_QUERY = """
query {
  viewer {
    login
    followers { totalCount }
    repositories(ownerAffiliations: OWNER, first: 100) { totalCount nodes { stargazerCount } }
    recent: repositories(ownerAffiliations: OWNER, first: 5, orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes { name defaultBranchRef { target { ... on Commit {
        history(first: 4) { nodes { messageHeadline committedDate } } } } } }
    }
    contributionsCollection {
      totalCommitContributions totalPullRequestContributions totalIssueContributions
      contributionCalendar { totalContributions weeks { contributionDays { contributionCount date } } }
    }
  }
}
"""


def gh(*args):
    return subprocess.run(["gh", *args], capture_output=True, text=True, timeout=20, check=True).stdout


def refresh_github():
    v = json.loads(gh("api", "graphql", "-f", "query=" + GH_QUERY))["data"]["viewer"]
    cc = v["contributionsCollection"]
    days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    best = run = 0
    for d in days:
        run = run + 1 if d["contributionCount"] else 0
        best = max(best, run)
    # The events API no longer carries commit messages, so read the newest
    # commits of the most recently pushed repos instead.
    activity = []
    for repo in v["recent"]["nodes"]:
        target = (repo.get("defaultBranchRef") or {}).get("target") or {}
        for c in (target.get("history") or {}).get("nodes", []):
            activity.append({"repo": repo["name"], "msg": c["messageHeadline"], "at": c["committedDate"]})
    activity.sort(key=lambda a: a["at"], reverse=True)
    write_cache("github", {
        "login": v["login"],
        "followers": v["followers"]["totalCount"],
        "repos": v["repositories"]["totalCount"],
        "stars": sum(n["stargazerCount"] for n in v["repositories"]["nodes"]),
        "commits": cc["totalCommitContributions"],
        "prs": cc["totalPullRequestContributions"],
        "issues": cc["totalIssueContributions"],
        "total": cc["contributionCalendar"]["totalContributions"],
        "best_streak": best,
        "days": [[d["date"], d["contributionCount"]] for d in days[-16 * 7:]],
        "activity": activity[:3],
    })


def refresh_calendars():
    events = []
    try:
        sources = [l.strip() for l in open(CALENDARS) if l.strip() and not l.lstrip().startswith("#")]
    except OSError:
        sources = []
    for src in sources:
        try:
            if re.match(r"https?://", src) or src.startswith("webcal://"):
                req = urllib.request.Request(src.replace("webcal://", "https://"), headers={"User-Agent": "curl/8"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    text = r.read().decode(errors="replace")
            else:
                text = open(os.path.expanduser(src)).read()
            events += parse_ics(text)
        except Exception:
            continue
    write_cache("calendar", events)


def cmd_refresh(name):
    lock = os.path.join(CACHE, name + ".lock")
    try:
        {"weather": refresh_weather, "github": refresh_github, "calendar": refresh_calendars}[name]()
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


# ── sections ─────────────────────────────────────────────────────────────────

def cmd_date():
    print(dt.datetime.now().strftime("%A %-d %B"))


def kanji(n):
    """1..99 in kanji: 二十六"""
    tens, ones = divmod(n, 10)
    return ("" if tens < 1 else "十" if tens == 1 else "〇一二三四五六七八九"[tens] + "十") + ("〇一二三四五六七八九"[ones] if ones else "")


def jp_date(gap):
    """十二月二十六日 土曜日"""
    now = dt.datetime.now()
    return f"{kanji(now.month)}月{kanji(now.day)}日{gap}{'月火水木金土日'[now.weekday()]}曜日"


def cmd_bardate():
    """The date in Waybar's Japanese mode, in the palette's strongest hue.
    Hover: 令和八年　師走, the era's year and the month's old name."""
    now = dt.datetime.now()
    month = "睦月 如月 弥生 卯月 皐月 水無月 文月 葉月 長月 神無月 霜月 師走".split()[now.month - 1]
    left = (dt.date(now.year + 1, 1, 1) - now.date()).days
    print(json.dumps({"text": f"<span color='{P['bright']}'>{jp_date(' ')}</span>",
                      "tooltip": f"令和{kanji(now.year - 2018)}年　{month}\n新年まで {left}日"}, ensure_ascii=False))


def cmd_barcss():
    """@bright for Waybar's style.css; wallpaper-sync.sh saves it."""
    print(f"@define-color bright {P['bright']};")


def cmd_jpdate():
    """十二月二十六日　土曜日, in Japanese mode (hypr/jp/jp.sh); else nothing."""
    if not JP:
        print(" ")
        return
    print(f"<span weight='medium'>{jp_date('　')}</span>")


def cmd_weather(part, *rest):
    refresh_in_background("weather", WEATHER_MAX_AGE)
    w, _ = read_cache("weather")
    if not w:
        print({"temp": "--°", "desc": note(say("天気を取得中", "Waiting for weather")), "day": ""}.get(part, ""))
        return
    if part == "temp":
        print(span(f"{w['temp']}°", weight="semibold"))
    elif part == "desc":
        print(rows([main_text(esc(clip(w["desc"].capitalize(), 24))),
                    note(say(f"体感 {w['feels']}°・湿度 {w['humidity']}%", f"Feels {w['feels']}° · Humidity {w['humidity']}%"))], 19))
    elif part == "day":
        i = int(rest[0]) if rest else 0
        if i < len(w["days"]):
            d = w["days"][i]
            day = dt.date.fromisoformat(d["date"])
            name = say("今日", "Today") if i == 0 else say("月火水木金土日"[day.weekday()] + "曜", day.strftime("%a"))
            print(rows([note(name), main_text(f"{d['max']}°", "semibold") + note(f"  {d['min']}°")], 19))


def cmd_todo():
    try:
        lines = [l.rstrip("\n") for l in open(TODO)]
    except OSError:
        lines = []
    items = []
    for l in lines:
        m = re.match(r"\s*[-*]\s*\[( |x|X)\]\s*(.+)", l)
        if not m:
            continue
        done, text = m.group(1).lower() == "x", esc(clip(m.group(2), 34))
        if done:
            items.append(span("●", color=ACCENT) + "  " + span(f"<s>{text}</s>", alpha="45%"))
        else:
            items.append(span("○", alpha="75%") + "  " + text)
    print("\n".join(items[:6]) if items else span("Nothing on the list", alpha="50%"))


def parse_ics(text):
    """VEVENTs of an iCal feed as [{"start": iso, "allday": bool, "title": str}],
    with simple weekly/daily RRULEs expanded over the next two weeks."""
    text = re.sub(r"\r?\n[ \t]", "", text)          # unfold continuation lines
    out = []
    now = dt.datetime.now()
    horizon = now + dt.timedelta(days=14)
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        fields = {}
        for line in block.strip().splitlines():
            key, _, value = line.partition(":")
            fields.setdefault(key.split(";")[0], (key, value))
        if "DTSTART" not in fields or "SUMMARY" not in fields:
            continue
        key, value = fields["DTSTART"]
        allday = "VALUE=DATE" in key or len(value) == 8
        try:
            if allday:
                start = dt.datetime.strptime(value[:8], "%Y%m%d")
            elif value.endswith("Z"):
                start = dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(
                    tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
            else:
                start = dt.datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
        except ValueError:
            continue
        title = fields["SUMMARY"][1].replace("\\,", ",").replace("\\;", ";").replace("\\n", " ")
        starts = [start]
        rrule = fields.get("RRULE", ("", ""))[1]
        m = re.search(r"FREQ=(DAILY|WEEKLY)", rrule)
        if m:
            step = dt.timedelta(days=1 if m.group(1) == "DAILY" else 7)
            until = re.search(r"UNTIL=(\d{8})", rrule)
            end = min(horizon, dt.datetime.strptime(until.group(1), "%Y%m%d") + dt.timedelta(days=1)) if until else horizon
            s = start
            while s < now - dt.timedelta(days=1) and s < end:
                s += step
            starts = []
            while s < end:
                starts.append(s)
                s += step
        for s in starts:
            if now - dt.timedelta(hours=1) <= s <= horizon or (allday and s.date() == now.date()):
                out.append({"start": s.isoformat(), "allday": allday, "title": title})
    return out


def cmd_agenda():
    refresh_in_background("calendar", CALENDAR_MAX_AGE)
    events, _ = read_cache("calendar")
    events = list(events or [])
    try:
        for l in open(AGENDA):
            m = re.match(r"\s*(\d{4}-\d{2}-\d{2})(?:\s+(\d{1,2}:\d{2}))?\s+(.+)", l)
            if m:
                when = dt.datetime.fromisoformat(m.group(1) + "T" + (m.group(2) or "00:00"))
                events.append({"start": when.isoformat(), "allday": not m.group(2), "title": m.group(3).strip()})
    except OSError:
        pass
    now = dt.datetime.now()
    upcoming = sorted((e for e in events if dt.datetime.fromisoformat(e["start"]) >= now - dt.timedelta(hours=1)
                       or (e["allday"] and dt.datetime.fromisoformat(e["start"]).date() == now.date())),
                      key=lambda e: e["start"])[:3]
    if not upcoming:
        print(span("No upcoming events", alpha="50%") + "\n"
              + span("calendars.txt · agenda.txt", alpha="35%", size="small"))
        return
    rows = []
    for e in upcoming:
        start = dt.datetime.fromisoformat(e["start"])
        days = (start.date() - now.date()).days
        when = "Today" if days == 0 else "Tomorrow" if days == 1 else start.strftime("%A")
        clock = "all day" if e["allday"] else start.strftime("%H:%M")
        rows.append(span(clock.ljust(5), weight="bold") + "   " + esc(clip(e["title"], 24)) + "\n"
                    + span("        " + when, alpha="45%", size="small"))
    print("\n".join(rows))


def _bar(frac, width=22):
    n = max(0, min(width, round(frac * width)))
    return span("━" * n, color=ACCENT) + span("━" * (width - n), alpha="22%")


def _sample(name, value):
    """Previous value of a counter (stored between runs) and the time since."""
    path = os.path.join(CACHE, f"{name}.sample")
    now = time.time()
    try:
        with open(path) as fh:
            prev_t, prev = json.load(fh)
    except (OSError, ValueError):
        prev_t, prev = now, value
    with open(path, "w") as fh:
        json.dump([now, value], fh)
    return prev, max(now - prev_t, 1e-3)


def _fmt_rate(bps):
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if bps < 1000 or unit == "GB/s":
            return f"{bps:.0f} {unit}" if unit == "B/s" else f"{bps:.1f} {unit}"
        bps /= 1000


def cmd_sys():
    with open("/proc/stat") as fh:
        f = [int(x) for x in fh.readline().split()[1:]]
    idle, total = f[3] + f[4], sum(f)
    (pidle, ptotal), _ = _sample("cpu", [idle, total])
    cpu = 1 - (idle - pidle) / (total - ptotal) if total > ptotal else 0.0

    mem = {}
    with open("/proc/meminfo") as fh:
        for line in fh:
            k, v = line.split(":")
            mem[k] = int(v.split()[0])
    used_gb = (mem["MemTotal"] - mem["MemAvailable"]) / 1048576
    total_gb = mem["MemTotal"] / 1048576

    st = os.statvfs("/")
    disk = 1 - st.f_bavail / st.f_blocks

    temp = None
    for zone in sorted(os.listdir("/sys/class/thermal")):
        try:
            kind = open(f"/sys/class/thermal/{zone}/type").read().strip()
            if kind in ("x86_pkg_temp", "TCPU", "acpitz") or temp is None:
                t = int(open(f"/sys/class/thermal/{zone}/temp").read()) / 1000
                if t > 0:
                    temp = t
                    if kind == "x86_pkg_temp":
                        break
        except (OSError, ValueError):
            continue

    rx = tx = 0
    with open("/proc/net/dev") as fh:
        for line in fh.readlines()[2:]:
            name, data = line.split(":", 1)
            if name.strip() == "lo":
                continue
            v = data.split()
            rx, tx = rx + int(v[0]), tx + int(v[8])
    (prx, ptx), elapsed = _sample("net", [rx, tx])
    up = float(open("/proc/uptime").read().split()[0])

    # sized for the 300 px card: 6 + 13 + 11 columns of the mono font
    label = lambda s: span(s.ljust(6), alpha="60%")
    rows = [
        label("CPU") + _bar(cpu, 13) + span(f"{cpu * 100:.0f} %".rjust(11), alpha="85%"),
        label("RAM") + _bar(used_gb / total_gb, 13) + span(f"{used_gb:.1f}/{total_gb:.0f} GB".rjust(11), alpha="85%"),
        label("Disk") + _bar(disk, 13) + span(f"{disk * 100:.0f} %".rjust(11), alpha="85%"),
    ]
    if temp is not None:
        rows.append(label("Temp") + _bar(min(temp / 100, 1), 13) + span(f"{temp:.0f} °C".rjust(11), alpha="85%"))
    h, m = int(up // 3600), int(up % 3600 // 60)
    net = f"↓ {_fmt_rate((rx - prx) / elapsed)}  ↑ {_fmt_rate((tx - ptx) / elapsed)}"
    rows.append(span(net.ljust(26) + f"up {h}h{m:02d}".rjust(10), alpha="55%", size="small"))
    print("\n".join(rows))


def playerctl(*args):
    try:
        return subprocess.run(["playerctl", *args], capture_output=True, text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _now_playing():
    raw = playerctl("metadata", "--format",
                    "{{status}}\t{{title}}\t{{artist}}\t{{mpris:artUrl}}\t{{position}}\t{{mpris:length}}")
    parts = raw.split("\t")
    if len(parts) < 6 or not parts[1]:
        return None
    status, title, artist, art, pos, length = parts[:6]
    to_s = lambda us: int(us) / 1e6 if us.isdigit() else 0
    return {"status": status, "title": title, "artist": artist, "art": art,
            "pos": to_s(pos), "len": to_s(length)}


def cmd_music(part):
    np = _now_playing()
    if part == "info":
        if not np:
            print(span("Nothing playing", alpha="55%"))
        else:
            print(esc(clip(np["title"], 22)) + "\n" + span(esc(clip(np["artist"], 28)), alpha="55%", size="small"))
    elif part == "bar":
        if not np:
            print("")
            return
        frac = np["pos"] / np["len"] if np["len"] else 0
        mmss = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
        icon = "󰏤" if np["status"] == "Playing" else "󰐊"
        print(_bar(frac, 11) + span(f"  {mmss(np['pos'])} / {mmss(np['len'])}", alpha="50%", size="small")
              + "\n" + span(f"󰒮    {icon}    󰒭", alpha="70%"))


def _placeholder_art():
    """A disc in the accent colour; redrawn when the accent changes (the
    image widget starts on this path before its first reload)."""
    path = os.path.join(CACHE, "art-none.png")
    stamp = path + ".key"
    try:
        drawn = open(stamp).read()
    except OSError:
        drawn = ""
    if drawn != ACCENT + " v2" or not os.path.exists(path):
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (864, 864), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        r, g, b = (int(ACCENT[i:i + 2], 16) for i in (1, 3, 5))
        d.ellipse([0, 0, 863, 863], fill=(r, g, b, 70))
        d.ellipse([297, 297, 566, 566], fill=(r, g, b, 200))
        d.ellipse([391, 391, 472, 472], fill=(0, 0, 0, 0))
        img = img.resize((108, 108), Image.LANCZOS)   # smooth at the size it is shown
        img.save(path + ".tmp.png")
        os.replace(path + ".tmp.png", path)
        with open(stamp, "w") as fh:
            fh.write(ACCENT + " v2")
    return path


def cmd_art():
    np = _now_playing()
    url = np["art"] if np else ""
    if url.startswith("file://"):
        print(url[7:])
        return
    if url.startswith("http"):
        path = os.path.join(CACHE, "art-" + hashlib.sha1(url.encode()).hexdigest()[:12] + ".jpg")
        if os.path.exists(path):
            print(path)
            return
        subprocess.Popen(["curl", "-fsSL", "--max-time", "8", "-o", path, url],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    print(_placeholder_art())


def _ago(iso):
    s = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))).total_seconds()
    if s < 3600:
        return say(f"{int(s // 60)}分前", f"{int(s // 60)} min")
    if s < 86400:
        return say(f"{int(s // 3600)}時間前", f"{int(s // 3600)} h")
    return say(f"{int(s // 86400)}日前", f"{int(s // 86400)} d")


def grid_image(g, cell=26, gap=7):
    """The last 16 weeks as a PNG of rounded squares (weeks are columns,
    Sunday..Saturday rows, as GitHub draws it); its path, for an image widget.
    Same path every time, rewritten only when the grid changes: hyprlock
    reloads an image when its file changes."""
    from PIL import Image, ImageDraw
    days = g["days"]
    top = max((c for _, c in days), default=0) or 1
    first = dt.date.fromisoformat(days[0][0]).isoweekday() % 7
    cells = [None] * first + [c for _, c in days]
    cols = [cells[i:i + 7] for i in range(0, len(cells), 7)][-16:]
    r, gr, b = (int(ACCENT[i:i + 2], 16) for i in (1, 3, 5))
    tr, tg, tb = (int(TEXT[i:i + 2], 16) for i in (1, 3, 5))
    key = hashlib.sha1(json.dumps([cols, ACCENT, cell, gap, 2]).encode()).hexdigest()[:12]
    path = os.path.join(CACHE, "gh-grid.png")
    stamp = path + ".key"
    try:
        current = open(stamp).read()
    except OSError:
        current = ""
    if current != key or not os.path.exists(path):
        pitch = cell + gap
        img = Image.new("RGBA", (len(cols) * pitch - gap, 7 * pitch - gap), (0, 0, 0, 0))
        big = img.resize((img.width * 4, img.height * 4))   # drawn large, for smooth corners
        d = ImageDraw.Draw(big)
        for x, col in enumerate(cols):
            for y in range(7):
                c = col[y] if y < len(col) else None
                if c is None:
                    continue
                if c == 0:
                    fill = (tr, tg, tb, 34)
                else:
                    level = 0.35 + 0.65 * min(c / top, 1)
                    fill = (r, gr, b, round(255 * level))
                box = [4 * x * pitch, 4 * y * pitch, 4 * (x * pitch + cell) - 1, 4 * (y * pitch + cell) - 1]
                d.rounded_rectangle(box, radius=28, fill=fill)
        img = big.resize(img.size, Image.LANCZOS)
        img.save(path + ".tmp.png")
        os.replace(path + ".tmp.png", path)
        with open(stamp, "w") as fh:
            fh.write(key)
    return path


def cmd_gh(part, *rest):
    refresh_in_background("github", GITHUB_MAX_AGE)
    g, mtime = read_cache("github")
    if not g:
        print(span("fetching from GitHub…", alpha="50%") if part == "grid" else "")
        return
    if part == "header":
        print(note(f"@{esc(g['login'])}"))
    elif part == "gridimg":
        print(grid_image(g))
    elif part == "stats":
        # `stats 0..3`: a figure over its name
        pairs = [(g["total"], "Contributions"), (g["repos"], "Repos"), (g["stars"], "Stars"), (g["best_streak"], "Day streak")]
        n, name = pairs[int(rest[0]) if rest else 0]
        print(rows([main_text(str(n), "semibold"), note(name)], 18))
    elif part in ("activity", "ago"):
        recent = g["activity"][:2]
        if part == "ago":
            print(rows([note(_ago(a["at"])) for a in recent] or [" "], 19))
        else:
            print(rows([main_text(esc(clip(a["msg"], 28))) for a in recent]
                       or [note("No public activity lately")], 19))
    elif part == "footer":
        # shares its line with "synced …" in a 264 px row: leave out a zero
        parts = [f"{g['commits']} commits", f"{g['prs']} PRs"] + ([f"{g['issues']} issues"] if g["issues"] else [])
        print(note(" · ".join(parts)))
    elif part == "synced":
        mins = int((time.time() - mtime) // 60)
        jp = "たった今" if mins < 1 else f"{mins}分前" if mins < 60 else f"{mins // 60}時間前"
        en = "just now" if mins < 1 else f"{mins} min ago" if mins < 60 else f"{mins // 60} h ago"
        print(note(say(f"{jp}に更新", f"Updated {en}")))


# ── the sky: planets, Moon, sun ──────────────────────────────────────────────
# Positions from JPL's approximate elements (1800-2050) and Meeus' short Moon
# series: a fraction of a degree, plenty for a picture this size. No network.
#            a          e           I           L              peri          node, then per century
PLANETS = {
    "Mercury": (0.38709927, 0.20563593, 7.00497902, 252.25032350, 77.45779628, 48.33076593,
                0.00000037, 0.00001906, -0.00594749, 149472.67411175, 0.16047689, -0.12534081),
    "Venus": (0.72333566, 0.00677672, 3.39467605, 181.97909950, 131.60246718, 76.67984255,
              0.00000390, -0.00004107, -0.00078890, 58517.81538729, 0.00268329, -0.27769418),
    "Earth": (1.00000261, 0.01671123, -0.00001531, 100.46457166, 102.93768193, 0.0,
              0.00000562, -0.00004392, -0.01294668, 35999.37244981, 0.32327364, 0.0),
    "Mars": (1.52371034, 0.09339410, 1.84969142, -4.55343205, -23.94362959, 49.55953891,
             0.00001847, 0.00007882, -0.00813131, 19140.30268499, 0.44441088, -0.29257343),
    "Jupiter": (5.20288700, 0.04838624, 1.30439695, 34.39644051, 14.72847983, 100.47390909,
                -0.00011607, -0.00013253, -0.00183714, 3034.74612775, 0.21252668, 0.20469106),
    "Saturn": (9.53667594, 0.05386179, 2.48599187, 49.95424423, 92.59887831, 113.66242448,
               -0.00125060, -0.00050991, 0.00193609, 1222.49362201, -0.41897216, -0.28867794),
    "Uranus": (19.18916464, 0.04725744, 0.77263783, 313.23810451, 170.95427630, 74.01692503,
               -0.00196176, -0.00004397, -0.00242939, 428.48202785, 0.40805281, 0.04240589),
    "Neptune": (30.06992276, 0.00859048, 1.77004347, -55.12002969, 44.96476227, 131.78422574,
                0.00026291, 0.00005105, 0.00035372, 218.45945325, -0.32241464, -0.00508664),
}


def _days(when):
    """Days since J2000 for an aware datetime."""
    return when.timestamp() / 86400 + 2440587.5 - 2451545.0


def helio(name, d):
    """Heliocentric ecliptic x, y, z in au."""
    el, t = PLANETS[name], d / 36525
    a, e, inc, L, peri, node = (el[i] + el[i + 6] * t for i in range(6))
    m = math.radians((L - peri) % 360)
    E = m
    for _ in range(8):
        E -= (E - e * math.sin(E) - m) / (1 - e * math.cos(E))
    x, y = a * (math.cos(E) - e), a * math.sqrt(1 - e * e) * math.sin(E)
    w, n, i = math.radians(peri - node), math.radians(node), math.radians(inc)
    xw, yw = x * math.cos(w) - y * math.sin(w), x * math.sin(w) + y * math.cos(w)
    return (xw * math.cos(n) - yw * math.cos(i) * math.sin(n),
            xw * math.sin(n) + yw * math.cos(i) * math.cos(n), yw * math.sin(i))


def altitude(x, y, z, d, lat, lon):
    """Degrees above the horizon of an ecliptic direction."""
    ob = math.radians(23.4393 - 3.563e-7 * d)
    ye, ze = y * math.cos(ob) - z * math.sin(ob), y * math.sin(ob) + z * math.cos(ob)
    ra, dec = math.atan2(ye, x), math.atan2(ze, math.hypot(x, ye))
    ha = math.radians(280.46061837 + 360.98564736629 * d + lon) - ra
    la = math.radians(lat)
    return math.degrees(math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha)))


def sun_altitude(d, lat, lon):
    return altitude(*(-c for c in helio("Earth", d)), d, lat, lon)


def moon_elongation(d):
    """Degrees ahead of the sun: 0 new, 90 first quarter, 180 full."""
    r = lambda a, b: math.radians((a + b * d) % 360)
    D, M, Mm, F = r(297.8502, 12.19074912), r(357.5291, 0.98560028), r(134.9634, 13.06499295), r(93.2721, 13.22935024)
    return (math.degrees(D) + 6.289 * math.sin(Mm) - 2.100 * math.sin(M) + 1.274 * math.sin(2 * D - Mm)
            + 0.658 * math.sin(2 * D) + 0.214 * math.sin(2 * Mm) - 0.114 * math.sin(2 * F)) % 360


def _place():
    w = read_cache("weather")[0] or {}
    try:
        return float(w["lat"]), float(w["lon"])
    except (KeyError, TypeError, ValueError):
        return None


def sun_times(now):
    """Local sunrise and sunset today, or None (unknown place, polar day)."""
    place = _place()
    if not place:
        return None
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    up = [sun_altitude(_days(start + dt.timedelta(minutes=m)), *place) > -0.833 for m in range(0, 1441, 2)]
    rise = next((i for i in range(1, len(up)) if up[i] and not up[i - 1]), None)
    sset = next((i for i in range(1, len(up)) if up[i - 1] and not up[i]), None)
    if rise is None or sset is None or sset < rise:
        return None
    return start + dt.timedelta(minutes=2 * rise), start + dt.timedelta(minutes=2 * sset)


def cmd_sky(part):
    now = dt.datetime.now().astimezone()
    d = _days(now)
    if part == "conf":   # sourced by hyprlock.conf: the shaders' numbers
        lons = [math.atan2(*helio(n, d)[1::-1]) for n in PLANETS]
        print("$orrery = " + " ".join(f"{v:.4f}" for v in lons))
        times = sun_times(now)
        frac = lambda t: (t.hour * 60 + t.minute + t.second / 60) / 1440
        rise, sset = map(frac, times) if times else (0.25, 0.75)
        south = -1 if (_place() or (1, 0))[0] < 0 else 1
        print(f"$moon = {math.radians(moon_elongation(d)):.4f} {frac(now):.5f} {rise:.5f} {sset:.5f} {south}")
    elif part == "tonight":
        place, eve = _place(), now.replace(hour=21, minute=0, second=0)
        if not place:
            return
        de = _days(eve)
        earth = helio("Earth", de)
        up = [n for n in ("Mercury", "Venus", "Mars", "Jupiter", "Saturn")
              if altitude(*(a - b for a, b in zip(helio(n, de), earth)), de, *place) > 8]
        print(span("Up at 21:00   ", alpha="55%", size="small")
              + span(" · ".join(up) if up else "no bright planets up", size="small"))
    elif part == "moon":
        e = moon_elongation(d)
        lit = (1 - math.cos(math.radians(e))) / 2
        names = ("New moon", "Waxing crescent", "First quarter", "Waxing gibbous",
                 "Full moon", "Waning gibbous", "Last quarter", "Waning crescent")
        # the four exact phases last about a day; the rest is in between
        exact = next((i for i, a in ((0, 0), (2, 90), (4, 180), (6, 270)) if abs((e - a + 180) % 360 - 180) < 6.5), None)
        name = names[exact if exact is not None else 2 * int(e // 90) + 1]
        goal, what = (180, "Full moon") if e < 180 else (360, "New moon")
        h = 1
        while h < 24 * 31 and (moon_elongation(d + h / 24) - goal + 540) % 360 < 180:
            h += 1
        left = ((now + dt.timedelta(hours=h)).date() - now.date()).days
        when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
        print(f"{name}\n" + span(f"{lit * 100:.0f}% lit", alpha="75%", size="small")
              + "\n" + span(f"{what} {when}", alpha="60%", size="small"))
    elif part in ("rise", "set"):
        times = sun_times(now)
        if times:
            t = times[part == "set"].strftime("%H:%M")
            print(span(f"↑ {t}" if part == "rise" else f"{t} ↓", alpha="65%", size="small"))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd, args = argv[1], argv[2:]
    try:
        if cmd == "colors":
            cmd_colors()
        elif cmd == "date":
            cmd_date()
        elif cmd == "jpdate":
            cmd_jpdate()
        elif cmd == "bardate":
            cmd_bardate()
        elif cmd == "barcss":
            cmd_barcss()
        elif cmd == "weather":
            cmd_weather(*(args or ["temp"]))
        elif cmd == "todo":
            cmd_todo()
        elif cmd == "agenda":
            cmd_agenda()
        elif cmd == "sky":
            cmd_sky(args[0] if args else "conf")
        elif cmd == "sys":
            cmd_sys()
        elif cmd == "music":
            cmd_music(args[0] if args else "info")
        elif cmd == "art":
            cmd_art()
        elif cmd == "gh":
            cmd_gh(*(args or ["header"]))
        elif cmd == "refresh":
            cmd_refresh(args[0])
        else:
            print(__doc__)
            return 2
    except Exception as exc:  # a broken section shows a hint, never a traceback
        print(span(f"{cmd}: {esc(type(exc).__name__)}", alpha="40%", size="small"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
