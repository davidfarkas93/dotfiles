#!/bin/zsh

set -euo pipefail

if (( ! $+commands[atuin] )); then
  if (( ! $+commands[brew] )); then
    print -u2 "Cannot install Atuin: Homebrew is not installed."
    exit 1
  fi

  brew install atuin
  rehash
fi

# Preserve legacy history when bootstrapping a machine. Once this database
# exists, Atuin records new commands through its Zsh integration.
readonly atuin_db="${XDG_DATA_HOME:-$HOME/.local/share}/atuin/history.db"
if [[ ! -e "$atuin_db" ]]; then
  atuin import auto
fi
