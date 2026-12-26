#!/usr/bin/env python3
"""css.py jp|en: the Japanese labels in Vesktop and Firefox's New Tab, as a
managed block in each one's user stylesheet. Text outside the markers is left
alone. Called by jp.sh."""
import configparser
import os
import re
import sys

HOME = os.path.expanduser("~")
BEGIN, END = "/* jp-text:begin (managed by hypr/jp/css.py; edits inside are overwritten) */", "/* jp-text:end */"
SMALL = '"Noto Sans CJK JP Black", "Noto Sans CJK JP", sans-serif'
BIG = '"Dela Gothic One", "Noto Sans CJK JP Black", sans-serif'

# Discord: attributes, not its generated class names, which change every update
VESKTOP = """
:root { --font-primary: "gg sans", "Noto Sans", "Noto Sans CJK JP", sans-serif !important; }
[data-list-item-id$="___friends"] [class*="name_"]::before { content: "友達  "; }
[data-list-item-id$="___nitro"] [class*="name_"]::before { content: "特典  "; }
[data-list-item-id$="___shop"] [class*="name_"]::before { content: "商店  "; }
[data-list-item-id$="___quests"] [class*="name_"]::before { content: "任務  "; }
[data-list-item-id$="___message-requests"] [class*="name_"]::before { content: "申請  "; }
[class*="privateChannelsHeaderContainer"] [class*="headerText"]::before { content: "私信  "; }
[class*="membersGroup_"]::before { content: "仲間  "; }
[data-list-item-id$="___friends"] [class*="name_"]::before, [data-list-item-id$="___nitro"] [class*="name_"]::before,
[data-list-item-id$="___shop"] [class*="name_"]::before, [data-list-item-id$="___quests"] [class*="name_"]::before, [data-list-item-id$="___message-requests"] [class*="name_"]::before,
[class*="privateChannelsHeaderContainer"] [class*="headerText"]::before, [class*="membersGroup_"]::before { font-family: %s; }
""" % SMALL

FIREFOX = """
@-moz-document url("about:newtab"), url("about:home") {
  body::before, body::after {
    position: fixed; top: 50%%; transform: translateY(-50%%); writing-mode: vertical-rl;
    color: rgba(255, 255, 255, 0.88); text-shadow: 0 2px 14px rgba(0, 0, 0, 0.45);
    pointer-events: none; z-index: 0; white-space: nowrap;
  }
  body::before { content: "新しい世界へ"; right: 4vw; font: 400 min(9vh, 92px)/1 %s; letter-spacing: 0.06em; }
  body::after { content: "検索　発見　探求"; right: calc(4vw + min(10vh, 104px)); font: 900 15px/1 %s; letter-spacing: 0.5em; opacity: 0.85; }
  @media (max-width: 1100px) { body::before, body::after { display: none; } }
}
""" % (BIG, SMALL)


def firefox_css():
    root = f"{HOME}/.config/mozilla/firefox"
    ini = configparser.ConfigParser()
    ini.read(f"{root}/profiles.ini")
    for s in ini.sections():
        if s.startswith("Install") and ini[s].get("Default"):
            return os.path.join(root, ini[s]["Default"], "chrome", "userContent.css")
    return None


def put(path, body):
    if not path or not os.path.exists(path):
        return
    with open(path, "r+", encoding="utf-8") as fh:      # in place: Vesktop watches the inode
        old = fh.read()
        rest = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END) + r"\n?", "", old, flags=re.S).rstrip("\n") + "\n"
        new = rest + (f"\n{BEGIN}{body}{END}\n" if body else "")
        if new != old:
            fh.seek(0)
            fh.write(new)
            fh.truncate()


on = sys.argv[1:] == ["jp"]
put(f"{HOME}/.config/vesktop/settings/quickCss.css", VESKTOP if on else "")
put(os.environ.get("JP_FIREFOX_CSS") or firefox_css(), FIREFOX if on else "")
