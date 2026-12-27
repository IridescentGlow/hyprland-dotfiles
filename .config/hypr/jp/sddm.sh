#!/usr/bin/env bash
# The login screen (SDDM's Samaritan theme) in Japanese: its decorative labels
# only; prompts, users and sessions stay English. Needs root, so jp.sh leaves it
# alone. Run it again after the theme is updated.
#
#   sudo ~/.config/hypr/jp/sddm.sh on|off
set -eu
THEME=${SDDM_THEME_DIR:-/usr/share/sddm/themes/samaritan}
QML=$THEME/Main.qml ORIG=$THEME/Main.qml.en
words=(
    "SYSTEM ONLINE=全系統 起動完了"  "SYSTEM TIME=現在時刻"         "SYSTEM STATUS=機関状態"
    "CORE=演算中枢"                 "NETWORK=通信網"               "GOVERNMENT FEEDS=政府回線"
    "UPTIME=稼働時間"               "SYSTEM PROFILE=機体情報"      "NODE=節点"
    "PRIMARY=主系"                  "INSTANCE=個体"                "VERSION=版"
    "MODE=状態"                     "MONITORING=監視中"            "PLATFORM=基盤"
    "ARCHITECTURE=構造"             "THREAT ANALYSIS=脅威分析"     "ACTIVE=稼働中"
    "THREATS IDENTIFIED=検出した脅威"
)
case "${1:-}" in
    on)
        [ -e "$ORIG" ] || cp -p "$QML" "$ORIG"
        args=()
        for w in "${words[@]}"; do args+=(-e "s|text: \"${w%%=*}\(\\\\n\)\{0,1\}\"|text: \"${w#*=}\1\"|"); done
        sed "${args[@]}" "$ORIG" > "$QML.tmp"
        chmod --reference="$ORIG" "$QML.tmp"; mv "$QML.tmp" "$QML"
        echo "Login screen: $(diff "$ORIG" "$QML" | grep -c '^>') labels in Japanese" ;;
    off) [ -e "$ORIG" ] && mv "$ORIG" "$QML"; echo "Login screen: English" ;;
    *) sed -n '2,6s/^# \{0,1\}//p' "$0" >&2; exit 2 ;;
esac
