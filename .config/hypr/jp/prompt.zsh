# Japanese mode in the shell. .p10k.zsh shows $_jp_day, today's weekday kanji
# (月火水木金土日), next to the Arch icon, and a slow command's time in 時間/分/秒;
# fzf's prompts say what they search. So do the words around commands, where
# English adds nothing: sudo asks for the 合言葉, less counts lines (行),
# `time` reports in Japanese, a typo gets a 「…」のこと？, and a command that isn't
# there 見つかりません. Set again before every prompt, so open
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
    export SUDO_PROMPT='🔒 %p の合言葉： '
    export LESS="${LESS%% -Ps*} -Ps 書面　?f%f　.?lt%lt／%L 行　.?e（終）:?Pb%Pb\\%..　（q で戻る）\$"
    TIMEFMT=$'\n実時間 %E　　計算 %U　　系統 %S　　演算 %P'
    SPROMPT='「%R」は「%r」のこと？ [y はい / n いいえ / e 直す / a 中止] '
  else
    _jp_unit=(d d h h m m s s)
    unset FZF_CTRL_R_OPTS FZF_CTRL_T_OPTS FZF_ALT_C_OPTS SUDO_PROMPT
    export LESS="${LESS%% -Ps*}"
    TIMEFMT='%J  %U user %S system %P cpu %*E total'
    SPROMPT="zsh: correct '%R' to '%r' [nyae]? "
  fi
}
# only when nothing else (pkgfile, command-not-found) already answers
(( $+functions[command_not_found_handler] )) || command_not_found_handler() {
  if [[ -e ${XDG_STATE_HOME:-$HOME/.local/state}/jp-mode ]]; then print -u2 -r -- "見つかりません：$1"
  else print -u2 -r -- "zsh: command not found: $1"; fi
  return 127
}
add-zsh-hook precmd _jp_prompt
_jp_prompt
