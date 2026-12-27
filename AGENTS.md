# Public Mac dotfiles

Use the chezmoi source directory for generic defaults only. Keep identities,
addresses, vault item references, SSH keys, editor connections, browser state
and Codex runtime configuration outside Git. See README.md for the fragment
formats. A chezmoi private prefix sets destination permissions only.

- Inspect staged and unstaged changes independently. Stage explicit paths.
- Edit templates directly. Never re-add a rendered template or the whole home.
- Check `chezmoi status --exclude scripts` and `git diff --cached --check`.
  Inspect patches locally and run `gitleaks git --staged --redact=100`.
  Also check for hostnames, emails, item IDs and absolute user paths manually.
- Test applies in a temporary home with an isolated config, state and cache,
  always excluding scripts. Verify both missing and supplied machine files.
- Keep package installation, history import, vault and Keychain changes out
  of source validation. Do not print rendered private settings or credentials.
