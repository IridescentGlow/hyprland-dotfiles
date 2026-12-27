# splash: animated fastfetch that leaves the prompt usable while it plays.
#
#   splash            default scene ($SPLASH_SCENE, else arch)
#   splash <scene>    arch | arch3d | rose | blackhole | tux | darknet | breach | neuralink | classic
#   splash custom FILE  animate your own image or ASCII art (then just `splash custom`)
#   splash jp [on|off]  draw the scenes in Japanese characters or in ASCII
#                     (Japanese also needs Japanese mode on: SUPER+ALT+J)
#   splash stop       freeze the animation where it is
#   splash list       show the scenes
#
# splash.py draws the logo and fastfetch's info once, then a background player
# redraws only the logo cells (each frame is one write, with the cursor saved
# and restored around it). The hooks below keep it from drawing over anything:
#   preexec  pause the player (SIGSTOP) and drop the scroll region, so commands
#            and full-screen apps get an ordinary terminal and scrollback
#   precmd   ask the terminal where the cursor is. If the output scrolled the
#            splash or the screen was cleared, stop for good (the splash then
#            scrolls away like normal fastfetch). Otherwise pin the splash rows
#            with a scroll region so editing can't scroll them, and resume.
#   keys     fzf popups (Ctrl+R/T, Alt+C, fzf-tab's Tab) misdraw inside a scroll
#            region, and Ctrl+L clears the splash, so keys bound to those run
#            with the player paused and the region dropped; afterwards it
#            resumes only if the prompt didn't move up.
# The player itself rides out window resizes (waybar restarting on a wallpaper
# change resizes tiled windows) using the prompt row recorded here, and
# recolours itself when the pywal palette changes.

typeset -g _splash_py=${${(%):-%x}:A:h}/splash.py
# no assignments, so re-sourcing (e.g. `source ~/.zshrc`) keeps a live splash
typeset -gi _splash_pid _splash_rows
typeset -g _splash_state=${XDG_RUNTIME_DIR:-/tmp}/splash-$$.row
typeset -gA _splash_keys _splash_widgets
unalias splash 2>/dev/null   # the old animated-fastfetch.sh alias
autoload -Uz add-zsh-hook

function splash {
  emulate -L zsh
  local scene=${1:-${SPLASH_SCENE:-arch}}
  case $scene in
    stop) _splash_stop; return 0 ;;
    custom) if (( $# > 1 )); then python3 $_splash_py custom ${2:A} || return; fi ;;
    jp) _splash_jp $2; return ;;
    list) python3 $_splash_py list; return ;;
    -h|--help|help) print -r -- "usage: splash [arch|arch3d|rose|blackhole|tux|darknet|breach|neuralink|classic|custom FILE|jp [on|off]|stop|list]"; return 0 ;;
  esac
  _splash_stop
  if [[ ! -t 1 || $TERM == (dumb|linux) ]]; then
    fastfetch
    return
  fi
  # fastfetch runs from the shell, so it still reports zsh as the shell.
  # hud.jsonc is the splash's own sci-fi layout; plain `fastfetch` keeps config.jsonc.
  local -a geo
  local hud=hud.jsonc
  [[ -e ${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode ]] && hud=hud-jp.jsonc   # SUPER+ALT+J
  geo=(${=$(fastfetch -c ${_splash_py:h}/$hud --pipe false --logo none 2>/dev/null | python3 $_splash_py draw --scene $scene)}) || return
  # Too small to animate: what was drawn stays as a static splash.
  (( $#geo == 4 )) || return 0
  (( LINES >= geo[1] + $(_splash_prompt_lines) + 2 )) || return 0
  _splash_rows=$geo[1]
  rm -f $_splash_state
  python3 $_splash_py play --frames $geo[2] --fps $geo[3] --width $geo[4] --scene $scene \
    --state $_splash_state --shell-pid $$ </dev/null >/dev/null 2>&1 &!
  _splash_pid=$!
  add-zsh-hook preexec _splash_preexec
  add-zsh-hook precmd _splash_precmd
  add-zsh-hook zshexit _splash_stop
  _splash_guard_keys
}

# The mark means ASCII, so Japanese mode alone decides until `splash jp off`.
# A splash that is playing picks the change up itself (see cmd_play).
_splash_jp() {
  local state=${XDG_STATE_HOME:-$HOME/.local/state} want=$1
  [[ -n $want ]] || { [[ -e $state/splash-ascii ]] && want=on || want=off }
  case $want in
    on) rm -f $state/splash-ascii ;;
    off) mkdir -p $state && : >| $state/splash-ascii ;;
    *) print -ru2 -- "usage: splash jp [on|off]"; return 1 ;;
  esac
  if [[ $want == on && ! -e $state/jp-mode ]]; then
    print -r -- "splash: Japanese characters, once Japanese mode is on (SUPER+ALT+J)"
  else
    print -r -- "splash: ${${want/#%on/Japanese characters}/#%off/ASCII}"
  fi
  setsid -f nice -n 10 python3 $_splash_py prerender </dev/null &>/dev/null
}

_splash_stop() {
  if (( _splash_pid > 0 )); then
    kill -STOP $_splash_pid 2>/dev/null
    kill -KILL $_splash_pid 2>/dev/null
    _splash_pid=0
    # end any half-written synchronized update, release the scroll region
    print -n '\e[?2026l\e7\e[r\e8' 2>/dev/null >$TTY
    rm -f $_splash_state
  fi
  add-zsh-hook -d preexec _splash_preexec
  add-zsh-hook -d precmd _splash_precmd
  add-zsh-hook -d zshexit _splash_stop
  local key
  for key in ${(k)_splash_keys}; do
    bindkey $key $_splash_keys[$key]
  done
  _splash_keys=()
}

# Pause the player. Never signal pid 0: that would stop the shell's own
# process group.
_splash_pause() {
  (( _splash_pid > 0 )) && kill -STOP $_splash_pid 2>/dev/null || return 1
  print -n '\e7\e[r\e8' >$TTY
}

# Resume with the prompt's last row at $1 (the player checks it on resizes).
_splash_resume() {
  print -r -- $1 >| $_splash_state
  print -n "\e7\e[$(( _splash_rows + 1 ));${LINES}r\e8" >$TTY
  kill -CONT $_splash_pid 2>/dev/null
}

_splash_preexec() {
  _splash_pause || _splash_stop
}

_splash_precmd() {
  local lines=$(_splash_prompt_lines)
  # stop unless the prompt (plus a spare row) still fits below the splash
  if (( _splash_pid <= 0 )) || ! kill -0 $_splash_pid 2>/dev/null || ! _splash_cursor_row ||
     (( REPLY <= _splash_rows || REPLY + lines + 1 > LINES )); then
    _splash_stop
    return
  fi
  _splash_resume $(( REPLY + lines - 1 ))
}

# Rebind every key whose widget is an fzf one or clear-screen to a guard.
_splash_guard_keys() {
  local line key widget n=0
  local -a w
  for line in "${(@f)$(bindkey)}"; do
    w=(${(z)line})
    widget=$w[2]
    [[ $#w == 2 && $widget == (*fzf*|clear-screen) ]] || continue
    key=${(Q)w[1]}
    _splash_keys[$key]=$widget
    _splash_widgets[_splash_guard_$(( ++n ))]=$widget
    zle -N _splash_guard_$n _splash_guard
    bindkey $key _splash_guard_$n
  done
}

_splash_guard() {
  local widget=$_splash_widgets[$WIDGET] before ret
  if ! _splash_pause; then
    zle $widget
    return
  fi
  _splash_cursor_row && before=$REPLY
  zle $widget
  ret=$?
  # popups that needed room scroll the screen up; Ctrl+L moves to the top
  if [[ -n $before ]] && _splash_cursor_row && (( REPLY >= before && REPLY > _splash_rows )); then
    _splash_resume $REPLY
  else
    _splash_stop
  fi
  return ret
}

# Rows the next prompt will take (p10k here: a blank line plus two lines).
_splash_prompt_lines() {
  local p
  p=$(print -rP -- "$PS1")
  print -r -- ${#${(@f)p}}
}

# Cursor row (in REPLY) via a DSR query. Keys typed ahead that get read
# along the way are handed back to the line editor.
_splash_cursor_row() {
  emulate -L zsh
  setopt extended_glob
  local saved reply= chunk
  saved=$(stty -g <$TTY) || return 1
  stty -echo -icanon <$TTY
  print -n '\e[6n' >$TTY
  while IFS= read -rs -d R -t 0.5 chunk <$TTY; do
    reply+=${chunk}R
    [[ $reply == *$'\e['<->\;<->R ]] && break
  done
  stty $saved <$TTY
  [[ $reply == (#b)(*)$'\e['(<->)\;<->R ]] || return 1
  if [[ -n $match[1] ]]; then
    if (( ${+WIDGET} )); then zle -U -- $match[1]; else print -z -- $match[1]; fi
  fi
  REPLY=$match[2]
}
