#!/bin/sh

for f in "${HOME:-/home/svc}"/.profile.d/*.sh; do
    [ -f "$f" ] || continue
    . "$f"
done
unset f

export CLICOLOR=1
export HISTFILE=/dev/null
export HISTSIZE=1000
export EDITOR=nvim
export VISUAL=nvim
export PAGER=less
export HTOPRC=/dev/null
export NVIM_LOG_FILE=/dev/null

_angel_xdg="${TMPDIR:-/tmp}/angelcloud-xdg-$(id -u)"
export XDG_STATE_HOME="$_angel_xdg/state"
export XDG_CACHE_HOME="$_angel_xdg/cache"
export XDG_DATA_HOME="$_angel_xdg/data"
mkdir -p "$XDG_STATE_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME"
unset _angel_xdg

PS1='\h:\w \$ '
set -o emacs

alias vi='nvim'
alias vim='nvim'
alias ll='ls -lahG'
alias la='ls -aG'
alias l='ls -G'
alias grep='grep --color=auto'
alias ..='cd ..'
alias ...='cd ../..'

case $- in
  *i*)
    printf '\nangelcloud shell\n'
    printf '%s\n' '--------------------------------------------------'
    printf ' SERVICE    %-24s PORT   %s\n' "${ANGEL_SERVICE_NAME:-unknown}" "${PORT:--}"
    printf ' ID         %s\n' "${ANGEL_SERVICE_ID:--}"
    printf ' RELEASE    %s\n' "${ANGEL_RELEASE_VERSION:--}"
    printf ' COMMIT     %s\n' "${ANGEL_GIT_COMMIT:--}"
    printf ' CELL       %-24s SLOT   %s\n' "${ANGEL_CELL_ID:--}" "${ANGEL_CELL_SLOT:--}"
    printf '%s\n' '--------------------------------------------------'
    printf ' Files    ll | tree | ncdu\n'
    printf ' Edit     nano | vim | nvim\n'
    printf ' Debug    htop | curl | jq\n'
    printf ' Data     psql | sqlite3\n'
    printf '%s\n\n' '--------------------------------------------------'
    ;;
esac
