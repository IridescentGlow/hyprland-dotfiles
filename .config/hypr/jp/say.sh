# say 日本語 English: prints the one the mode asks for (jp.sh). To be sourced.
say() { if [ -e "${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode" ]; then printf %s "$1"; else printf %s "$2"; fi; }
