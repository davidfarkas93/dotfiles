#!/bin/zsh

set -euo pipefail

readonly compose_file="$HOME/.config/atuin-ai-server/compose.yaml"
readonly endpoint="http://127.0.0.1:18080/api/cli/models"

for command_name in brew colima docker curl; do
  if (( ! $+commands[$command_name] )); then
    print -u2 "Cannot provision Atuin AI: $command_name is not installed."
    exit 1
  fi
done

# Register Colima as a login service once. Its Homebrew job starts the VM and
# may then exit, so `Loaded` and the VM status are checked separately.
if ! brew services info colima 2>/dev/null | grep -q 'Loaded: true'; then
  brew services start colima
fi

if ! colima status >/dev/null 2>&1; then
  colima start
fi

for _ in {1..60}; do
  docker info >/dev/null 2>&1 && break
  sleep 1
done

if ! docker info >/dev/null 2>&1; then
  print -u2 "Colima did not make Docker ready within 60 seconds."
  exit 1
fi

docker compose --file "$compose_file" up --detach --pull missing

for _ in {1..30}; do
  curl --fail --silent --output /dev/null "$endpoint" && exit 0
  sleep 1
done

print -u2 "Atuin AI did not become ready within 30 seconds."
docker compose --file "$compose_file" logs --tail 50 server >&2
exit 1
