#!/bin/zsh

set -euo pipefail

if (( $+commands[brew] )); then
  exit 0
fi

if [[ "$(uname -s)" != Darwin ]]; then
  print -u2 "Automatic Homebrew bootstrap is supported only on macOS."
  exit 1
fi

if (( ! $+commands[curl] )); then
  print -u2 "Cannot install Homebrew: curl is not available."
  exit 1
fi

/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

if [[ -x /opt/homebrew/bin/brew ]]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [[ -x /usr/local/bin/brew ]]; then
  eval "$(/usr/local/bin/brew shellenv)"
else
  print -u2 "Homebrew installation finished, but brew is not available."
  exit 1
fi

brew analytics off
