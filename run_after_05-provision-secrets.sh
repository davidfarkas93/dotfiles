#!/bin/zsh

set -euo pipefail
umask 077

readonly profile_file="$HOME/.config/dev-toolkit/chezmoi/provision"
[[ -s "$profile_file" ]] || exit 0
if [[ ! -O "$profile_file" || -L "$profile_file" || ! -f "$profile_file" ]]; then
  print -u2 "Expected a regular provisioning file owned by the current user."
  exit 1
fi

readonly ssh_dir="$HOME/.ssh"
readonly ha_service="homeassistant-token"
readonly jira_service="jira-cli"
readonly account="${USER:?USER is not set}"

mkdir -p "$ssh_dir"
chmod 700 "$ssh_dir"

temp_dir="$(mktemp -d "${TMPDIR:-/tmp}/chezmoi-secrets.XXXXXX")"
trap 'rm -rf -- "$temp_dir"' EXIT HUP INT TERM

session="${BW_SESSION:-}"
vault_synced=0

require_bitwarden_session() {
  if (( vault_synced )); then
    return 0
  fi

  if (( ! $+commands[bw] )); then
    print -u2 "Cannot provision secrets: Bitwarden CLI (bw) is not installed."
    return 1
  fi

  if [[ -z "$session" ]]; then
    if [[ ! -t 0 || ! -r /dev/tty ]]; then
      print -u2 "Cannot unlock Bitwarden without an interactive terminal."
      print -u2 'Run: export BW_SESSION="$(bw unlock --raw)"'
      return 1
    fi

    if ! bw login --check >/dev/null 2>&1; then
      print "Bitwarden login is required; starting API-key login."
      bw login --apikey </dev/tty
    fi

    session="$(bw unlock --raw </dev/tty)"
    if [[ -z "$session" ]]; then
      print -u2 "Bitwarden returned an empty session."
      return 1
    fi
  fi

  # Unlocking does not fetch items recently added in another Bitwarden client.
  if ! BW_SESSION="$session" bw sync >/dev/null; then
    print -u2 "Cannot sync Bitwarden; check your connection and BW_SESSION."
    return 1
  fi
  vault_synced=1
}

public_key_material() {
  awk 'NF >= 2 { print $1, $2; exit }' "$1"
}

provision_ssh_key() {
  local key_name="$1"
  local item_id="$2"
  local private_key="$ssh_dir/$key_name"
  local public_key="$private_key.pub"
  local downloaded="$temp_dir/$key_name"
  local derived="$temp_dir/$key_name.pub"

  if [[ -e "$private_key" ]]; then
    if ! ssh-keygen -y -f "$private_key" >| "$derived" 2>/dev/null; then
      print -u2 "Existing SSH private key is invalid or unreadable: $private_key"
      return 1
    fi
  else
    require_bitwarden_session
    if ! BW_SESSION="$session" bw get attachment "$key_name" \
      --itemid "$item_id" \
      --output "$downloaded" >/dev/null; then
      print -u2 "Cannot retrieve Bitwarden attachment '$key_name'."
      return 1
    fi

    chmod 600 "$downloaded"
    if [[ ! -s "$downloaded" ]] || \
        ! ssh-keygen -y -f "$downloaded" >| "$derived" 2>/dev/null; then
      print -u2 "Bitwarden attachment is not a valid SSH private key: $key_name"
      return 1
    fi
  fi

  if [[ -e "$public_key" ]] && \
      [[ "$(public_key_material "$public_key")" != \
         "$(public_key_material "$derived")" ]]; then
    print -u2 "SSH public key does not match its private key: $public_key"
    return 1
  fi

  if [[ ! -e "$private_key" ]]; then
    install -m 600 "$downloaded" "$private_key"
    print "Provisioned $private_key from Bitwarden."
  else
    chmod 600 "$private_key"
  fi

  if [[ ! -e "$public_key" ]]; then
    install -m 644 "$derived" "$public_key"
    print "Derived $public_key from its private key."
  else
    chmod 644 "$public_key"
  fi
}

provision_homeassistant_token() {
  local ha_item="$1"
  if security find-generic-password \
      -a "$account" -s "$ha_service" >/dev/null 2>&1; then
    return 0
  fi

  require_bitwarden_session

  local token
  if ! token="$(BW_SESSION="$session" bw get password "$ha_item")"; then
    print -u2 "Cannot read Password from the configured Bitwarden item; check the item name and that it is a Login item."
    return 1
  fi
  if [[ -z "$token" ]]; then
    print -u2 "The configured Bitwarden item has an empty password."
    return 1
  fi

  security add-generic-password -U \
    -a "$account" \
    -s "$ha_service" \
    -l "Home Assistant API token" \
    -w "$token" >/dev/null

  unset token
  print "Provisioned $ha_service in macOS Keychain."
}

provision_jira_token() {
  local jira_item="$1"
  # This setup provisions one Jira account. Check metadata only so repeat
  # applies do not need to unlock Bitwarden or read the Keychain password.
  if security find-generic-password -s "$jira_service" >/dev/null 2>&1; then
    return 0
  fi

  require_bitwarden_session

  local jira_login token
  if ! jira_login="$(BW_SESSION="$session" bw get username "$jira_item")"; then
    print -u2 "Cannot read Username from the configured Bitwarden item; check the item name and that it is a Login item."
    return 1
  fi
  if [[ -z "$jira_login" ]]; then
    print -u2 "The configured Bitwarden item has an empty username; set it to your Jira email."
    return 1
  fi

  if ! token="$(BW_SESSION="$session" bw get password "$jira_item")"; then
    print -u2 "Cannot read Password from the configured Bitwarden item; check the item name and that it is a Login item."
    return 1
  fi
  if [[ -z "$token" ]]; then
    print -u2 "The configured Bitwarden item has an empty password; set it to your Jira API token."
    return 1
  fi

  security add-generic-password -U \
    -a "$jira_login" \
    -s "$jira_service" \
    -l "Jira API token" \
    -w "$token" >/dev/null

  unset token
  print "Provisioned $jira_service in macOS Keychain."
}

# Keep stdin available for interactive unlocks. Never evaluate profile data.
while IFS='|' read -r -u 3 kind key ref extra || [[ -n "$kind" ]]; do
  [[ -n "$kind" && "$kind" != '#'* ]] || continue
  if [[ -z "$ref" || -n "$extra" ]]; then
    print -u2 "Invalid provisioning record."
    exit 1
  fi
  case "$kind" in
    ssh)
      if [[ ! "$key" =~ '^id_[A-Za-z0-9_-]+$' ]]; then
        print -u2 "Invalid SSH key filename."
        exit 1
      fi
      provision_ssh_key "$key" "$ref"
      ;;
    ha) provision_homeassistant_token "$ref" ;;
    jira) provision_jira_token "$ref" ;;
    *) print -u2 "Unknown provisioning record type."; exit 1 ;;
  esac
done 3< "$profile_file"
unset session
