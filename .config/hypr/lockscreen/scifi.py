#!/usr/bin/env python3
"""Live numbers for the sci-fi lock cards (shaders/scifi/*.frag).

Runs while the screen is locked: once a second it writes, for each card asked
for, ~/.cache/hyprlock/fx/<card> (the shader's args, see the top of each
.frag), <card>.l and <card>.r (the card's left and right readouts, Pango).

    scifi.py [--once] [card ...]        # default: every card
"""
import html
import json
import math
import os
import re
import subprocess
import sys
import time
import unicodedata

HOME = os.path.expanduser("~")
CACHE = f"{HOME}/.cache/hyprlock"
FX = f"{CACHE}/fx"
CORES = os.cpu_count() or 1


JP = os.path.exists(os.path.join(os.environ.get("XDG_STATE_HOME") or f"{HOME}/.local/state", "jp-mode"))


def say(jp, en):
    """The text for the mode we're in (hypr/jp/jp.sh)."""
    return jp if JP else en


def read(path, default=""):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return default


def clamp(x):
    return max(0.0, min(1.0, x))


def rate(b):
    for unit in ("B/s", "KB/s", "MB/s"):
        if b < 1000:
            return f"{b:.0f} {unit}"
        b /= 1000
    return f"{b:.1f} GB/s"


def dim(s):
    return f"<span weight='normal' alpha='87%'>{s}</span>"


def rows(lines, pitch=20):
    return f"<span line_height='{round(pitch * 1024)}'>" + "\n".join(lines) + "</span>"


class Stats:
    def __init__(self):
        self.cpu_prev, self.net_prev, self.t = None, None, time.monotonic()
        self.cpu, self.cores, self.rx, self.tx = 0.0, [0.0] * CORES, 0.0, 0.0
        self.seen, self.slots = {}, []
        self.update()

    def update(self):
        now = time.monotonic()
        dt, self.t = max(now - self.t, 1e-3), now
        rows = [[int(x) for x in l.split()[1:]] for l in read("/proc/stat").splitlines() if l.startswith("cpu")]
        if self.cpu_prev:
            use = []
            for a, b in zip(self.cpu_prev, rows):
                total = sum(b[:8]) - sum(a[:8])
                use.append(clamp(1 - (b[3] + b[4] - a[3] - a[4]) / total) if total > 0 else 0.0)
            self.cpu, self.cores = use[0], use[1:]
        self.cpu_prev = rows
        rx = tx = 0
        for line in read("/proc/net/dev").splitlines()[2:]:
            name, data = line.split(":", 1)
            if name.strip() != "lo":
                v = data.split()
                rx, tx = rx + int(v[0]), tx + int(v[8])
        if self.net_prev:
            self.rx, self.tx = (max(rx - self.net_prev[0], 0) / dt, max(tx - self.net_prev[1], 0) / dt)
        self.net_prev = (rx, tx)
        mem = dict((l.split(":")[0], int(l.split()[1])) for l in read("/proc/meminfo").splitlines() if ":" in l)
        self.mem = 1 - mem["MemAvailable"] / mem["MemTotal"]
        self.temp = 0.0
        for z in range(40):
            if read(f"/sys/class/thermal/thermal_zone{z}/type").strip() == "x86_pkg_temp":
                self.temp = int(read(f"/sys/class/thermal/thermal_zone{z}/temp", "0")) / 1000
        self.batt, self.charging = 1.0, False
        for b in ("BAT0", "BAT1"):
            c = read(f"/sys/class/power_supply/{b}/capacity").strip()
            if c:
                self.batt = int(c) / 100
                self.charging = read(f"/sys/class/power_supply/{b}/status").strip() != "Discharging"
        self.up = float(read("/proc/uptime", "0").split()[0])

    @property
    def net(self):                       # 0..1 on a log scale, 1 KB/s .. 30 MB/s
        return clamp(math.log10(max(self.rx + self.tx, 1) / 1e3) / 4.5)


def reactor(s):
    heat = clamp((s.temp - 45) / 50)
    state = say("危険", "Critical") if s.temp > 92 else say("高出力", "High output") if s.cpu > 0.6 else say("安定", "Stable")
    return [0.35 + 2.4 * s.cpu, s.cpu, heat, s.mem], f"{say('出力', 'Output')} <span weight='semibold'>{s.cpu * 100:.0f}%</span>  {dim(f'{s.temp:.0f}°C')}", state


def radar(s):
    """One blip per remote endpoint; it keeps its place while it lives."""
    out = subprocess.run(["ss", "-tnH", "state", "established"], capture_output=True, text=True).stdout
    live = {}
    for line in out.splitlines():
        f = line.split()
        if len(f) >= 4 and not re.match(r"(127\.|\[::1\]|\[::ffff:127\.)", f[3]):
            live[f[3]] = int(f[3].rsplit(":", 1)[1])
    now = time.monotonic()
    first = not s.seen
    s.seen = {k: s.seen.get(k, now) for k in live}
    s.slots = [k for k in s.slots if k in live]
    for k in sorted(live, key=lambda k: -s.seen[k]):
        if k not in s.slots and (len(s.slots) < 7 or (not first and s.seen[k] == now)):
            s.slots = ([k] + s.slots)[:7]
    args = [1, len(s.slots)]
    rows = []
    for i, k in enumerate(s.slots):
        h = sum(ord(c) * (j * 31 + 7) for j, c in enumerate(k))
        args += [h % 628 / 100, 0.25 + (h // 628 % 100) / 133]
        if i < 5:
            row = f"{say('接触', 'Contact')} {h % 90 + 10:02d} · {live[k]}"
            rows.append(f"<span weight='semibold'>{row}</span>" if i == 0 else dim(row))
    return args, "\n".join(rows) or dim(say("反応なし", "No contacts")), say(f"{len(live)}件 追跡中", f"{len(live)} tracked")


def wormhole(s):
    return [0.5 + 4.0 * s.net ** 1.6, s.net], f"<span weight='semibold'>{rate(s.rx)}</span> {dim(say('受信', 'in'))}", f"{rate(s.tx)} {dim(say('送信', 'out'))}"


def ai(s):
    calm = s.temp < 85 and s.cpu < 0.85
    lines = say([f"電力 {s.batt * 100:.0f}%・{'充電中' if s.charging else '電池駆動'}",
                 "全系統 異常なし" if calm else "全系統 高負荷",
                 f"中枢 {s.temp:.0f}°C・負荷 {s.cpu * 100:.0f}%", "周辺警戒 異常なし",
                 f"記憶領域 {s.mem * 100:.0f}% 使用中"],
                [f"Power {s.batt * 100:.0f}% · {'Charging' if s.charging else 'On battery'}",
                 "All systems nominal" if calm else "Systems under load",
                 f"Core {s.temp:.0f}°C · Load {s.cpu * 100:.0f}%", "Perimeter secured",
                 f"Memory {s.mem * 100:.0f}% allocated"])
    t = time.time()
    return [1, s.cpu], lines[int(t / 6) % len(lines)], dim(say("待機中", "Listening"))


def city(s):
    use = {}
    out = subprocess.run(["ps", "-eo", "rss=,comm="], capture_output=True, text=True).stdout
    for line in out.splitlines():
        rss, name = line.split(None, 1)
        use[name] = use.get(name, 0) + int(rss)
    top = sorted(use.items(), key=lambda kv: -kv[1])[:15]
    peak = top[0][1]
    name = re.sub(r"[<>&]", "", top[0][0])[:16]
    return [1] + [round((v / peak) ** 0.85, 4) for _, v in top], f"{say('最高層', 'Tallest')} <span weight='semibold'>{name}</span>  {dim(f'{peak / 1048576:.1f} GB')}", say(f"{len(use)}棟", f"{len(use)} blocks")


def neural(s):
    c = (s.cores + s.cores)[:15]
    return [1] + [round(clamp(x), 3) for x in c], f"<span weight='semibold'>{sum(x > 0.1 for x in s.cores)}</span> {say(f'／ {CORES} 核 発火', f'of {CORES} cores firing')}", f"{s.cpu * 100:.0f}% {dim(say('負荷', 'load'))}"


def blackhole(s):
    return [1], f"<span weight='semibold'>{time.strftime('%H:%M')}</span> {dim(say('事象の地平線', 'at the horizon'))}", dim("r = 2GM/c²")


def biometric(s):
    return [1, 0, 0], say("対象者 待機中", "Awaiting subject"), dim("ID 0x7F-A3")


def warp(s):
    d, h, m = int(s.up // 86400), int(s.up // 3600 % 24), int(s.up // 60 % 60)
    return ([0.5 + 2.5 * s.net, s.batt, s.cpu, s.mem, s.net],
            f"{say('航行時間', 'Mission clock')} <span weight='semibold'>{d}d {h:02d}:{m:02d}</span>", f"{say('燃料', 'Dilithium')} <span weight='semibold'>{s.batt * 100:.0f}%</span>")


def datacore(s):
    try:
        days = [n for _, n in json.loads(read(f"{CACHE}/github.json"))["days"]][-64:]
    except (ValueError, KeyError):
        days = []
    days = [0] * (64 - len(days)) + days
    lv = [0 if n <= 0 else 1 if n < 3 else 2 if n < 6 else 3 if n < 12 else 4 for n in days]
    packs = [sum(v * 5 ** k for k, v in enumerate(lv[i:i + 6])) for i in range(0, 64, 6)]
    return [1] + packs, f"<span weight='semibold'>{sum(days)}</span> {say('件の貢献', 'contributions')}", dim(say("過去六十四日", "Last 64 days"))


def system(s):
    """Plain cards take part too: levels for bars.frag, and their figures."""
    st = os.statvfs("/")
    disk = 1 - st.f_bavail / st.f_blocks
    total = int(re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))[1]) / 1048576
    h, m = int(s.up // 3600), int(s.up // 60 % 60)
    figures = [f"{s.cpu * 100:.0f}%", f"{s.mem * total:.1f} {say('／', 'of')} {total:.0f} GB", f"{disk * 100:.0f}%", f"{s.temp:.0f}°C"]
    return ([4, s.cpu, s.mem, disk, clamp(s.temp / 100)], rows(figures), "",
            {"names": rows([dim(n) for n in say(("演算", "記憶", "容量", "温度"), ("CPU", "Memory", "Disk", "Heat"))]), "net": dim(f"↓ {rate(s.rx)}   ↑ {rate(s.tx)}{say('　', '')}"), "up": dim(say(f"稼働 {h}時間{m}分", f"Up {h} h {m} min") if h else say(f"稼働 {m}分", f"Up {m} min"))})


def plain(t):
    """Styled Unicode letters and digits (𝕆𝕣𝕕𝕖𝕣, Ｏｒｄｅｒ, Ⓞⓡⓓⓔⓡ) as ordinary ones, which
    our font has. Everything else, Japanese and accents included, stays."""
    def one(c):
        n = unicodedata.normalize("NFKC", c)
        return n if unicodedata.decomposition(c).startswith(("<font>", "<wide>", "<circle>", "<square>")) \
            and n.isascii() and n.isalnum() else c
    return "".join(map(one, t))


def music(s):
    out = subprocess.run(["playerctl", "metadata", "--format", "{{status}}\t{{title}}\t{{artist}}\t{{position}}\t{{mpris:length}}"],
                         capture_output=True, text=True).stdout.rstrip("\n").split("\t")
    word = {"Now playing": "再生中", "Paused": "一時停止"}
    state = lambda t: {"state": f"<span weight='semibold'>{say(word[t], t)}</span>"}
    if len(out) < 5 or not out[1]:
        return [1, 0], rows([say("再生なし", "Nothing playing"), " "], 19), " ", state("Now playing")
    status, title, artist, pos, length = out[:5]
    title, artist = plain(title), plain(artist)
    pos, length = (int(x) / 1e6 if x.isdigit() else 0 for x in (pos, length))
    cut = lambda t, n: html.escape(t if len(t) <= n else t[:n - 1].rstrip() + "…", quote=False)
    mmss = lambda t: f"{int(t) // 60}:{int(t) % 60:02d}"
    small = f"<span size='10pt'>{dim(cut(artist, 28) or ' ')}</span>"
    return ([1, clamp(pos / length) if length else 0], rows([cut(title, 24), small], 19),
            dim(f"{mmss(pos)} / {mmss(length)}") if length else " ", state("Now playing" if status == "Playing" else "Paused"))


CARDS = {f.__name__: f for f in (reactor, radar, wormhole, ai, city, neural, blackhole, biometric, warp, datacore, system, music)}


def put(name, text):
    path = f"{FX}/{name}"
    with open(path + ".tmp", "w") as fh:
        fh.write(text + "\n")
    os.replace(path + ".tmp", path)


def main():
    once = "--once" in sys.argv
    names = [a for a in sys.argv[1:] if a in CARDS] or list(CARDS)
    os.makedirs(FX, exist_ok=True)
    parent = os.getppid()
    s = Stats()
    time.sleep(0.25)
    while True:
        s.update()
        for n in names:
            try:
                args, left, right, *more = CARDS[n](s)
            except (OSError, ValueError, IndexError, KeyError) as exc:
                print(f"scifi: {n}: {exc}", file=sys.stderr)
                continue
            put(n, " ".join(f"{a:g}" if abs(a) < 1000 else str(a) for a in args))
            for part, text in {"l": left, "r": right, **(more[0] if more else {})}.items():
                put(f"{n}.{part}", f"<span weight='medium' font_features='tnum=1' letter_spacing='-200'>{text}</span>")
        if once or os.getppid() != parent:     # the lock screen is gone
            return
        time.sleep(1)


if __name__ == "__main__":
    main()
