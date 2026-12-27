#!/bin/zsh

set -euo pipefail

readonly -a models=(
  qwen2.5-coder:7b-base
  qwen3:14b
)

if (( ! $+commands[ollama] )); then
  if (( ! $+commands[brew] )); then
    print -u2 "Cannot install Ollama: Homebrew is not installed."
    exit 1
  fi

  brew install ollama
  rehash
fi

if ! ollama list >/dev/null 2>&1; then
  if (( ! $+commands[brew] )); then
    print -u2 "Ollama is installed but not running."
    exit 1
  fi

  brew services start ollama
  for _ in {1..30}; do
    ollama list >/dev/null 2>&1 && break
    sleep 1
  done
fi

if ! ollama list >/dev/null 2>&1; then
  print -u2 "Ollama did not become ready within 30 seconds."
  exit 1
fi

for model in "${models[@]}"; do
  if ! ollama list | awk 'NR > 1 { print $1 }' | grep -Fxq "$model"; then
    ollama pull "$model"
  fi
done
