# Japanese mode in the prompt: today's weekday kanji (月火水木金土日) next to the
# Arch icon. .p10k.zsh shows $_jp_day; this keeps it up to date, so open
# terminals follow SUPER+ALT+J at their next prompt.
zmodload zsh/datetime 2>/dev/null
autoload -Uz add-zsh-hook
_jp_prompt() {
  typeset -g _jp_day=
  [[ -e ${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode ]] || return 0
  local d days=月火水木金土日
  strftime -s d %u $EPOCHSECONDS
  _jp_day=$days[d]
}
add-zsh-hook precmd _jp_prompt
_jp_prompt
