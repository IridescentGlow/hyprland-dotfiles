#!/usr/bin/env bash
# btop that comes straight back after a theme change.
#
# btop's live theme reload (SIGUSR2, btop 1.4.7) recolours everything except
# the battery meter, which keeps the colours btop started with. So instead of
# reloading, btop-pywal-theme.sh restarts btop: it sends this wrapper SIGUSR1,
# then stops btop, and the loop starts a fresh one in the same window.
# Quitting btop yourself (q) ends the loop and closes the window as usual.
#
# Usage: kitty --title btop -e btop-live.sh [btop args]
restart=0
trap 'restart=1' USR1
while :; do
    restart=0
    btop "$@"
    rc=$?
    [ "$restart" = 1 ] || exit "$rc"
done
