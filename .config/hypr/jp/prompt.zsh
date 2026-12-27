# Japanese mode in the shell. .p10k.zsh shows $_jp_day, today's weekday kanji
# (月火水木金土日), next to the Arch icon, and a slow command's time in 時間/分/秒;
# fzf's prompts say what they search. Set again before every prompt, so open
# terminals follow SUPER+ALT+J at their next one.
zmodload zsh/datetime 2>/dev/null
autoload -Uz add-zsh-hook
typeset -gA _jp_unit
_jp_prompt() {
  typeset -g _jp_day=
  if [[ -e ${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode ]]; then
    local d days=月火水木金土日
    strftime -s d %u $EPOCHSECONDS
    _jp_day=$days[d]
    _jp_unit=(d 日 h 時間 m 分 s 秒)
    export FZF_CTRL_R_OPTS="--prompt='履歴  '" FZF_CTRL_T_OPTS="--prompt='書類  '" FZF_ALT_C_OPTS="--prompt='移動  '"
  else
    _jp_unit=(d d h h m m s s)
    unset FZF_CTRL_R_OPTS FZF_CTRL_T_OPTS FZF_ALT_C_OPTS
  fi
}
add-zsh-hook precmd _jp_prompt
_jp_prompt
