# Shared development environment

[chezmoi](https://www.chezmoi.io/) manages shared Mac defaults for the shell,
developer tools and editors. Each Mac owns its identity, host routes, vault
references, editor connections and Codex configuration.

## Bootstrap by login

Run from a reviewed checkout. Add `preview` after the profile name to check local differences without installing packages. Preview requires chezmoi and Zsh. Use a separate checkout per login.

| Command | Scope |
| --- | --- |
| `./bootstrap personal` | Fresh Mac recovery through bootstrap-mac. On an existing Mac use the usual chezmoi workflow. |
| `./bootstrap work` | Separate Mac login with Homebrew. Installs missing shell tools and applies work-dots with backups. Keep workplace provisioning local. |
| `./bootstrap dev-vm` | Regular Debian 13 user with sudo, current apt indexes and mise already provisioned. Installs the shell tools, then renders only shell and history settings. |

On Debian use a dedicated checkout such as `~/.local/share/dev-dotfiles` outside the default chezmoi source. Run `./bootstrap dev-vm preview` after updates and repeat `./bootstrap dev-vm` to apply. Keep using the wrapper because a full chezmoi apply includes desktop scripts. The installer can install a checksum-verified chezmoi build on x86-64. On other architectures provide chezmoi first. Zim installs its modules on the first interactive Zsh launch. The VM uses the shared Powerlevel10k theme with a VM label and keeps Atuin history local without desktop AI settings. Interactive Bash sessions hand off to Zsh. Noninteractive SSH still uses the original shell. Use `bash --norc -i` for emergency access. Backups are under `~/.local/state/vm-dots`. Restore the saved files and remove newly added paths listed in added.txt to roll back.

Change aliases in `private_dot_zshrc.tmpl`, modules in `private_dot_zimrc` and the common prompt in `dot_p10k.zsh`. Run `python3 -B tests/check-profiles.py` before updating other checkouts. Test the rendered VM prompt in a new terminal. Existing shells keep their loaded settings.

## Fast User Switching with a rotated monitor

On macOS, install the Command Line Tools and `brew install displayplacer`.
Use the same shared dotfiles in both logins. Enable the Fast User Switching
icon in the menu bar. With both external displays connected, lid closed
and the secondary positioned correctly, run `dev switch install PEER_UID 270`
in each login, substituting the other local account's numeric UID (see
`id -u ACCOUNT`). Use 90 for the opposite portrait direction. Repeat after
changing display hardware, changing the intended layout or updating Session.swift.
If the login uses a separate launcher, `dev-switch` accepts the same arguments.

- **Option Shift U** or `dev switch` prepares landscape and checks both displays
  before requesting the other account from the system menu. Authenticate normally.
  An open lid or one active screen skips rotation. If the menu is inaccessible
  or no exact match is available, choose the account manually after preparation.
- The active login's LaunchAgent waits for five consecutive ready checks after
  activation, then restores portrait for the enrolled pair with the lid closed.
  It also checks on login. A native switch initiated elsewhere bypasses preparation.
  The ordinary menu is safe to use after `dev switch prepare` has verified 0°.
- `dev switch doctor` checks the listener and current login. Menu access depends
  on the calling app's Accessibility permission. No permissions are granted by setup.
- `dev switch restore` reapplies portrait after cancellation or a failed resume.
  `dev switch disable` removes this login's listener. Disable in both accounts
  before reverting to a fixed landscape layout. To recover manually, use
  System Settings → Displays → extended display → Rotation.
- Keep layout and target UID in `~/.config/dev-switch/layout.json` and the compiled
  helper, lock and last restore result in `~/.local/state/dev-switch`. The user job
  is `~/Library/LaunchAgents/local.dev-switch.session.plist`. None belong in Git.
  An installation into a background login enrolls on its first active closed-lid
  session with two external monitors. Use the intended dock for that first login.

## One dev command per login

The shared [launcher](launcher/dev) reads only the current login's
`~/.config/dev-login/profile.json`. Keep that file, team skills, account names,
project paths, private host aliases and Dock preferences outside this checkout.
There is no automatic switch based on the current directory.

For a new local login with an existing workspace, run this once from the
dotfiles checkout. Use your actual workspace directory and desired pins.
The optional Claude command uses the existing executable in ~/.local/bin.

```sh
./launcher/install-local ~/Projects --label Local --claude --pin Claude
dev profile
dev list
dev dock
```

The installer refuses to overwrite an unrelated command or profile. It
creates a local JSON file and links ~/.local/bin/dev to launcher/dev.
Pulling changes in this checkout updates the linked launcher immediately.
Review incoming launcher code before pulling. The work-dots file renderer
does not manage or upload the local profile.

| Command | Behavior |
| --- | --- |
| `dev`, `dev open PATH` | Choose a checkout or open a relative project path in Zed and the terminal |
| `dev -t PATH` | Open the terminal without Zed |
| `dev list`, `dev status` | List projects or inspect local branches and tracked edits |
| `dev claude PATH`, `dev skills` | Start Claude in a local project or inspect installed guides |
| `dev dock` | Preview the shared base pins and this login's extras |
| `dev dock apply`, `dev dock restore` | Apply pins or restore the original pins for this login |

For a remote development login, use its private installer. It links the profile
to an owner-controlled checkout with a sibling backend named dev. The backend
provides remote mappings, checks and session handling. The public launcher
handles selection, editor launch and Dock management for both modes.
Use `python3 -B -m unittest discover -s tests` for offline launcher tests.

## Shared developer commands

Run `dev core` or `dev core --json` in each login. Matching fingerprints mean the same shared Python sources are installed. The clean flag checks local source edits under `launcher/core`. It does not check remote publication or compare account data.

Maintain tasks, handoff rendering, Git inspection, health reports, local project discovery and desktop probes in `launcher/core/`. Each login reads its own checkout. Adapters keep their own project selection, path filters, execution rules and integrations. The API version is 1. Keep compatible changes within this version. Coordinate a new version with adapters before upgrading. No task history, app state or profile settings belong in this directory.

After reviewing changes, use `python3 -B -m unittest discover -s tests` and `python3 tests/check-profiles.py` in the source checkout. Update each login with a reviewed fast-forward and compare `dev core`. Use `work-dots` to preview changes to rendered files. Reopen terminals after applying shell changes. A shared module update takes effect on the next invocation without a profile apply. Keep both checkouts inside their own homes. For rollback restore a compatible revision in each login and recheck the fingerprint.

## Work login on the same Mac

Keep a separate public checkout per macOS login. This profile assumes the Mac
already has Homebrew, chezmoi, the shell tools, Zed, Ghostty and AeroSpace.
Install Hack Nerd Font for each login. Use a new login shell after applying.

```sh
git clone https://github.com/davidfarkas93/dotfiles.git ~/.local/share/work-dotfiles
cd ~/.local/share/work-dotfiles
./work-dots preview
./work-dots apply
```

For later updates run `work-dots update` to fast-forward the public checkout
and preview changed paths. Review the changes before `work-dots apply`.
Plain `work-dots` previews the current checkout without fetching. Existing
files are backed up in `~/.local/state/work-dots/<timestamp>/` before
replacement. The list of newly created paths is in `added.txt`. Restore an
individual file by copying its saved version back to the same relative path
under your home. Keep work-only overrides out of this public checkout.

The work launcher renders an explicit file list in an isolated chezmoi
directory with scripts excluded. It shares Zsh, Zim, Powerlevel10k, fzf,
zoxide, Atuin, mise, Neovim, Ghostty, AeroSpace, borders and Zed preferences.
It preserves local Git and SSH configuration, credentials, Claude skills,
the Dock and project launchers. It does not import history, connect personal
agent servers, run the personal bootstrap or start services. Zim installs
missing plugins on the first interactive shell startup.

Work shells include Homebrew even when an editor skips the login profile.
Each account learns its own zoxide directory rankings. Use `z project` after
visiting a directory or adding it with `zoxide add /path/to/project`.
The work profile also installs the KeyClu favorites and import helper.
Run `keyclu-favorites` once in the work login, approve the import and follow
[KeyClu setup](dot_config/keyclu/README.md) for permissions, My Shortcuts
and Launch at Login. Repeat the import after changing favorites.

Zed inline predictions and Atuin AI use the existing Mac loopback services.
Keep the account running Ollama and Colima signed in while switching users.
Run the services once per machine. Each login has its own Atuin database
with sync disabled. Both use the same local inference processes. The Atuin
client can send the working directory and last command when opening AI.
Use this setup only where shared local inference is appropriate.

Run `python3 tests/check-profiles.py` to validate the three render cases
without applying to a live home.

## Bootstrap a Mac

For personal recovery on a fresh Mac, first clone this repository over
HTTPS and review the scripts. Run `./bootstrap-mac personal` to install
the prerequisites and authenticate to your own private recovery repository.
This requires a separate private toolkit and a recoverable vault identity.
Use the generic procedure below for a standalone setup.

Install chezmoi, then fetch the public source over HTTPS. Review the scripts
before enabling package installation, model downloads or history import.

```sh
chezmoi init https://github.com/davidfarkas93/dotfiles.git
chezmoi status --exclude scripts
chezmoi apply --dry-run --exclude scripts
```

Restore the machine files below from a trusted private backup before applying
to an existing Mac. Review any conflicts locally. Run `chezmoi apply` when
ready for the full setup. Install Zen separately and restore browser profiles
through their own backup process.

## Machine files

Use `~/.config/dev-toolkit/chezmoi/` outside the source tree. Set directory
permissions to 0700 and file permissions to 0600. These files are plain data.

| File | Contents |
| --- | --- |
| `git-identity` | Git config fragment containing the default user section, ending with a newline |
| `ssh-hosts` | Host sections appended after the optional toolkit and Colima includes |
| `zed-ssh-connections` | A complete top-level JSONC property for ssh_connections, including trailing comma and newline |
| `zed-context-servers` | The corresponding context_servers property with trailing comma and newline |
| `provision` | One vault reference per line using the record formats below |

```text
ssh|id_example|attachment-item-reference
ha||home-automation-login-reference
jira||issue-tracker-login-reference
```

Omit services you do not use. Supply Bitwarden item references only. The SSH
attachment must be named after the key. With no provisioning file, this step
exits before touching the vault, SSH keys or Keychain. Keep the personal Git
include, toolkit SSH include, trusted host keys and Codex runtime files local.

On a blank Mac the Git template requires an explicit identity and Zed gets
generic settings. SSH config is skipped until a hosts fragment exists.
Existing Git and Zed files are skipped if their corresponding fragments are
missing. To keep receiving template updates, supply an identity and both Zed
fragments. An empty Zed fragment explicitly omits that property. Edit the
templates and local fragments separately. Never re-add rendered settings.

## Full setup

1. Homebrew is installed when missing.
2. The curated `~/.Brewfile` is applied without forcing package upgrades.
3. For missing credentials listed in the provisioning file, Bitwarden performs an
   interactive API-key login when necessary and prompts once to unlock the
   vault. An existing `BW_SESSION` is reused.
   The CLI vault is synced once before retrieving missing secrets, including
   items recently created in the desktop or browser app.
4. Ollama is started and the Zed and Atuin models are pulled.
5. Colima and the local `atuin-ai-server` container are started.
6. Existing Zsh history is imported into Atuin when its database is new.

If Bitwarden is already installed and logged in, it is also possible to unlock
before applying:

```sh
export BW_SESSION="$(bw unlock --raw)"
chezmoi apply
unset BW_SESSION
```

Use an interactive terminal for first-time secret provisioning. A noninteractive
apply fails safely instead of creating empty files or deleting existing keys.

## Managed capabilities

### Reproducible packages

[`dot_Brewfile`](dot_Brewfile) contains the intentionally curated package set:

- Bootstrap and secrets: `chezmoi`, `bitwarden-cli`
- Shell and runtimes: `mise`, `uv`, `fzf`, `zoxide`, `fd`, `ripgrep`, `eza`,
  `atuin`
- Developer UX: `bat`, `git-delta`, `lazygit`, `gh`, `jira-cli`, `just`
- Containers and local AI: Docker CLI/Compose when Docker Desktop is absent,
  `colima`, `ollama`
- Apps: Zed, Bitwarden, AeroSpace, Ghostty, and Hack Nerd Font

Existing manually installed applications are not replaced. The Brewfile is not
an exhaustive snapshot of every package on the machine and does not remove
unlisted packages.

Provisioning is handled by:

- [`run_before_00-install-homebrew.sh`](run_before_00-install-homebrew.sh)
- [`run_onchange_after_00-brew-bundle.sh.tmpl`](run_onchange_after_00-brew-bundle.sh.tmpl)

### Zsh

Zim remains the plugin manager and Powerlevel10k remains the prompt. The active
modules provide Git helpers, completion, syntax highlighting, autosuggestions,
fzf integration, terminal titles, and common utility functions.

Key workflows:

| Action | Command or key |
| --- | --- |
| Frecency directory jump | `z project` or `j project` |
| Interactive directory jump | `zi project` |
| Global structured history | `Ctrl-R` |
| Current-session history | `Up` |
| Find a file with a `bat` preview | `Ctrl-T` |
| Change directory with an `eza` preview | `Alt-C` |
| Normal icon-aware listing | `ls` |
| Detailed grouped listing | `ll` |
| Two-level directory tree | `lt` |
| Git shortcut | `g` |
| Clear the terminal | `c` |

`mise` supplies project-local runtime versions and replaces automatic
virtualenv-switching plugins. `uv` is the preferred Python environment and
package workflow. Its global `python.uv_venv_auto = "source"` setting activates
an existing `.venv` automatically when entering a uv project containing
`uv.lock`, and restores the previous Python environment when leaving it. No
per-project mise configuration is required. PATH construction is ordered and
duplicate-free in [`dot_zprofile`](dot_zprofile).

The managed [`claude` launcher](dot_local/bin/executable_claude) in
`~/.local/bin` runs the newest executable CLI installed by Claude Desktop.
It resolves the version directory on each invocation, so Desktop updates do
not require a PATH change. Claude Desktop must already be installed and have
downloaded its bundled CLI; this launcher does not install it separately.

Claude and Zed can use locally configured MCP bridges. Keep server definitions,
absolute paths, login caches and runtime settings outside the public source.

Deliberate exclusions:

- No Starship; Powerlevel10k owns the prompt.
- No `z.sh`; zoxide owns directory history.
- No `zsh-history-substring-search`; Atuin owns history search.
- No `zsh-autoswitch-virtualenv`; mise and uv own environments.
- No direnv or Carapace for now; mise and Zim already cover those roles.

### Atuin history

Atuin stores structured history locally in `~/.local/share/atuin`. The tracked
configuration keeps cloud sync and update checks disabled, enables built-in
credential filtering, starts `Ctrl-R` globally, and scopes the Up-arrow search
to the current session.

To opt into Atuin sync later, authenticate separately and intentionally update
[`dot_config/atuin/config.toml`](dot_config/atuin/config.toml).

Atuin AI is enabled with a fully local stack:

```text
Atuin CLI -> 127.0.0.1:18080 atuin-ai-server -> host Ollama -> qwen3:14b
```

At an empty shell prompt, type `?` to open it. Command execution is available
but always asks for approval (`yolo = false`). History search and current
directory context are enabled; captured command output and file read/write
tools are disabled. The server asks Ollama for no extended reasoning so simple
terminal requests do not spend hundreds of tokens on an invisible reasoning
trace. The first prompt can still take roughly 30 seconds on this machine while
the 14B model loads and processes Atuin's tool prompt; subsequent latency varies
with model residency and prompt size.

The container listens only on loopback, uses a digest-pinned official image,
and restarts with Colima. Ollama runs as a Homebrew service, while Colima is
registered as a Homebrew login job. Relevant files are:

- [`dot_config/atuin/config.toml`](dot_config/atuin/config.toml)
- [`dot_config/atuin-ai-server/config.toml`](dot_config/atuin-ai-server/config.toml)
- [`dot_config/atuin-ai-server/compose.yaml`](dot_config/atuin-ai-server/compose.yaml)
- [`run_after_20-provision-ollama.sh`](run_after_20-provision-ollama.sh)
- [`run_after_25-provision-atuin-ai.sh`](run_after_25-provision-atuin-ai.sh)

Useful operations:

```sh
docker compose -f ~/.config/atuin-ai-server/compose.yaml ps
docker compose -f ~/.config/atuin-ai-server/compose.yaml logs -f
docker compose -f ~/.config/atuin-ai-server/compose.yaml restart
brew services info ollama
brew services info colima
ollama ps
```

### Git

[`dot_gitconfig.tmpl`](dot_gitconfig.tmpl) provides:

- Main as the default branch and automatic upstream setup on first push
- Fetch pruning, rebase autostash, rerere, and `zdiff3` conflicts
- Histogram diffs and useful branch/tag sorting
- Delta as the Git pager, with navigation, line numbers, and terminal links
- A separate `~/.gitconfig-personal` include below `~/Workspace/personal/`

Run `lazygit` for an interactive repository UI. Regular `git diff`, `git show`,
and related commands automatically use Delta.

### Zed

Tracked Zed settings provide:

- Autosave on focus change and trailing-whitespace cleanup
- Vim mode and mnemonic leader bindings
- Relative line numbers in normal mode, absolute numbers in insert mode
- Which-key shortcut hints after a 350 ms pause
- Editor/agent/terminal focus with `Ctrl-Option-E`, `Ctrl-Option-A`, and
  `Ctrl-Option-T`; `Space a a` also focuses the agent from Vim normal mode
- Vim-style `Ctrl-W h/j/k/l` navigation from non-terminal docks
- Task rerun with `Cmd-Shift-R` or `Space t r`
- Python formatting/import organization through Ruff
- Rust formatting and package-scoped Clippy checks
- JavaScript, TypeScript, TSX, and Markdown defaults
- Automatic installation of the configured editor extensions
- Claude ACP in the Agent panel
- Private inline edit predictions from local Ollama using
  `qwen2.5-coder:7b-base`; accept a visible prediction with `Ctrl-Enter`

The relevant files are
[`dot_config/zed/private_settings.json.tmpl`](dot_config/zed/private_settings.json.tmpl)
and [`dot_config/zed/keymap.json`](dot_config/zed/keymap.json).

The compact [keyboard reference](dot_config/zed/keyboard-reference.txt) can be
imported into a floating macOS Stickies note. The
[practice guide](dot_config/zed/keyboard-practice.md) explains the workflow and
includes a two-week routine.

### Active window indicator

JankyBorders highlights the focused window with a 6-point cyan outline. Inactive
windows have no outline. The Brewfile installs it and enables its login service.
Appearance is configured in [bordersrc](dot_config/borders/executable_bordersrc).
After applying edits, run `~/.config/borders/bordersrc` to update the live border.
Run `brew services stop borders` to disable it, or `brew services start borders`
to enable it again.

### Shortcut popup

KeyClu shows app shortcuts when Command is pressed twice and held on the second
press. The Brewfile installs it, and the managed
[favorites file](dot_config/keyclu/favorites.keyclu) adds Zed, Ghostty, Slack,
Zen, and global AeroSpace reminders. Run `keyclu-favorites` to import or update
them. See the [setup guide](dot_config/keyclu/README.md) for the required macOS
permission and My Shortcuts integration setting.

### Codex and Home Assistant

Configure Codex models, workspace trust and MCP servers locally. Store the
Home Assistant token in the `homeassistant-token` item in macOS Keychain. The
Codex HTTP MCP header helper reads that item on demand, including when Codex
is started from the desktop app. For a one-off shell command, use:

```sh
with-homeassistant-token command arg1 arg2
```

To rotate the token, update the configured Bitwarden item,
delete the old `homeassistant-token` Keychain entry, and run `chezmoi apply`
interactively again.

### Jira CLI

Homebrew installs `jira-cli`. Before provisioning, create a Bitwarden **Login**
item matching the local Jira reference with your email in **Username** and your
Atlassian API token in **Password**. For a normal Jira Cloud site URL, create
an API token without scopes; scoped tokens require the Atlassian API gateway URL.

On `chezmoi apply`, the secret provisioning script copies this credential to
macOS Keychain with service `jira-cli` and your Jira email as the account. Jira
CLI reads this entry directly; no shell wrapper or global token export is needed.
This setup manages one Jira account and leaves an existing `jira-cli` Keychain
entry untouched, so subsequent applies do not unlock Bitwarden for Jira.

After provisioning, initialize Jira Cloud once per machine:

```sh
unset JIRA_API_TOKEN JIRA_AUTH_TYPE
jira init --installation cloud --auth-type basic
jira me
```

Enter your Jira site URL and the same email stored in Bitwarden. Jira settings
remain machine-local. An exported `JIRA_API_TOKEN` or a matching `.netrc` entry
takes precedence over Keychain.

To rotate the token, update the password in the Bitwarden item, remove the
Keychain entry, and apply again:

```sh
security delete-generic-password -s jira-cli -a "$JIRA_EMAIL"
chezmoi apply
```

### SSH and secrets

The [SSH template](private_dot_ssh/private_config.tmpl) combines local
includes and host sections. Both the directory and its config are private.

Private keys are not rendered as chezmoi templates and are not stored in Git.
[`run_after_05-provision-secrets.sh`](run_after_05-provision-secrets.sh):

- Leaves existing private keys untouched
- Validates existing private keys and public/private matches
- Derives a missing public key locally
- Downloads a private key from its Bitwarden attachment only when absent
- Validates downloads before installing them with mode `0600`
- Uses a protected temporary directory and removes it on exit
- Reuses the same in-memory Bitwarden session for Home Assistant and Jira provisioning

This prevents a locked or broken Bitwarden session from rendering an empty key
or causing chezmoi to delete an existing key.

### Other tracked applications

- Ghostty follows the system appearance with GitHub light/dark themes and Zsh
  shell integration.
- Neovim uses LazyVim with Copilot, Yanky, Docker, Markdown, Python, and TOML
  extras. Swap files live under Neovim's state directory.
- AeroSpace is installed by the Brewfile, but its configuration is not currently
  managed by this repository.

## Everyday chezmoi workflow

Inspect and apply upstream changes:

```sh
chezmoi diff
chezmoi apply
```

Edit the source repository:

```sh
chezmoi cd
git status
```

Re-add only plain files after reviewing them for private values. For example,
use this command for a reviewed shell setup.

```sh
chezmoi re-add ~/.zshrc
```

Check the following locally before committing. Keep private diffs out of logs.

```sh
chezmoi apply --dry-run --exclude scripts
git diff --check
git diff --cached
```

Use `chezmoi apply --dry-run --force` when checking a machine whose destination
files intentionally differ and no interactive conflict decision is needed.

## Maintenance

### Add or remove a package

Edit [`dot_Brewfile`](dot_Brewfile), then run:

```sh
chezmoi apply
```

Changing the Brewfile changes the provisioning script's embedded checksum, so
`brew bundle` runs again. It installs missing dependencies without automatically
upgrading the whole environment. Removing an entry does not uninstall it; this
is intentional.

### Change the local prediction model

Update the appropriate model in:

- [`dot_config/zed/private_settings.json.tmpl`](dot_config/zed/private_settings.json.tmpl)
- [`dot_config/atuin/config.toml`](dot_config/atuin/config.toml)
- [`dot_config/atuin-ai-server/config.toml`](dot_config/atuin-ai-server/config.toml)
- [`run_after_20-provision-ollama.sh`](run_after_20-provision-ollama.sh)

Then apply. The provisioning script starts Ollama and pulls a missing model.

### Refresh Zim modules

```sh
zimfw update
```

The next shell regenerates `~/.zim/init.zsh` when `.zimrc` has changed.

### Re-import legacy history

Atuin imports automatically only when its database does not exist. For an
explicit import from Zsh history:

```sh
HISTFILE="$HOME/.zsh_history" atuin import zsh
```

## Safety rules

- Do not add rendered private keys, Bitwarden sessions, Keychain values, or
  `~/.codex/auth.json` to this repository.
- Keep secret retrieval inside provisioning scripts or narrowly scoped wrapper
  functions; do not globally export credentials from shell startup files.
- Review `chezmoi diff` before applying changes to SSH or secret provisioning.
- Prefer moving an existing key aside before reprovisioning it; do not delete a
  key until its replacement has been validated.

## Task tabs in Zen

Add `--web` when starting or resuming a task to also open its links. Without that option the normal development commands leave Zen alone. For an existing task try the following in Ghostty.

```sh
dev web --list
dev web --add https://example.org/guide
dev web --dry-run
dev web --only links
dev web --remove https://example.org/guide
dev resume --web --dry-run
```

Use `dev web ID` to open a saved task's tabs without launching an editor or shell. Use `dev web -p NAME` for a project. Repeat `-p` for multiple roots. The reference from `dev pause --url` is included. Additional links belong to the local task record, with a limit of 12 saved references. Use plain HTTPS links without sign-in information, query strings or fragments. Review destinations before opening them. Links may be recorded in shell history or synced by the browser.

The launcher sends a deduplicated batch of external links to the local Zen app. Each login uses its own browser state. Zen Space Routing selects the destination. Configure domain rules in Zen's Space Routing Settings if needed. No explicit Space switch, existing-tab detection or automatic tab closing is attempted. Reopening a task can create more tabs. Browser sessions, cookies and history are never read by these commands.

## Daily commands for profiles using the shared core

- `dev today` shows current tasks, last known checks and pending Git changes using cached references.
- `dev report` prints a local Markdown activity report. Use `dev report --date yesterday` or a calendar date such as `dev report --date 2026-01-15`. Both commands accept `--json`.
- `dev finish ID --dry-run` reviews each target. `dev finish ID --archive-merged` archives the bookmark only if the saved check passed, every checkout is clean and its HEAD is contained in the cached integration branch. Refresh references and run verification before relying on it. Squash merges may need manual review. Ordinary `dev finish ID` remains a manual bookmark operation.

Profiles supply their own checkout roots. Reports use the login's local day, Git commit time, non-merge commits on local branches and HEAD matching the current repository author email. Repeated commit IDs count once. Uncommitted work appears only in the overview. Each task retains up to 256 recent action labels and timestamps locally. Earlier activity is limited to the last saved metadata. Reports omit notes, URLs and file contents. Review subjects and task names before sharing. Missing coverage returns a nonzero exit.

## Review and on-device reports

Use `dev pr ID` to compare saved branches with the cached integration branch. `--draft` prints Markdown and `--json` returns the evidence. Rerun verification after edits. A recorded pass can be stale. Review each checkout independently, including uncommitted changes. A different commit history after a squash merge needs manual inspection.

Run `dev agents` for guide, editor task and local skill diagnostics. It checks structure without executing commands. Use `--json` for details.

Use `dev report --summary` for highlights, `dev report --standup` for a short progress update or `dev report --weekly` for seven local days ending on the date selected by `--date`. Combine weekly with standup if desired. Add `--json` to retain the underlying evidence. Swift and Apple Intelligence must be available in the current Mac login. The on-device model receives a bounded sample of task activity labels, task IDs, repository names and commit subjects. No external model or automatic delivery is used. Treat summaries as drafts. Check the records before sharing. A model failure returns the evidence and exits nonzero. Empty days skip inference.

## Local agent skills

Run `dev skills` for the installed inventory, `dev skills doctor` for duplicate names, broken installations and declared references, and `dev skills coverage` for the repository audit with default routes. Coverage may need the development host. External skills require independent recovery. Plugin catalogs are outside the configured directories.

Use `dev skills resolve PROJECT "short intent" -p OTHER` to combine project and topic rules. Omit -p for one project. Inspect required skills and relevant recommendations before editing. Repository skills remain visible in context. Update the profile's skill-routes.json for aliases, mandatory skills, term matches and test cases. Keep this policy in the login's own toolkit. `dev skills test` runs deterministic scenarios offline. It does not invoke a model. Use --json for automation.

Run `dev skills hooks` to check registration, then `dev skills hooks install` to register SessionStart, UserPromptSubmit and Stop. Review hooks in the agent and open a fresh session. Prompt routing runs locally. The Stop check may inspect the saved development host. No prompts are saved. To uninstall, remove only the dev skills hook entries in the agent settings. Existing settings get a sibling .before-dev-skills backup on first modification.

For a saved task, run `dev context ID --root PATH` before editing, repeating --root for each intended checkout. Use exact absolute paths from agent mode. After edits use the scoped verification command with automatic baseline described below, then `dev handoff ID --done "verified change" --next "review"` and `dev context ID --guard`. Report failures and unrecorded checks explicitly. The guard checks the selected task's branch, HEAD, changed path metadata, recorded passing check and subsequent handoff. Large or unreadable change sets can prevent verification. Never stage files solely to satisfy the guard. Ignored files, submodule content, unrestricted shell activity and model behavior are outside this check. Hooks are advisory. A failed guard invalidates the last guard receipt without closing the task or authorizing cleanup.

### Skill evidence and improvement

- `dev skills usage` reports a rolling 30 days of local counters. Explicit resolves and real agent launches count as selections. `dev skills read NAME` prints an installed skill and counts a read. Direct file reads and the agent's built-in skill loader are invisible. Neither counter proves compliance.
- `dev skills gaps` filters coverage to missing checks, unavailable routes and projects with only the default skill. `dev skills suggest` proposes changes without editing anything. Review advice against actual work.
- `dev skills eval` checks routing cases and summarizes saved task evidence. The order of saved timestamps cannot establish that the current checkout still matches. Run `dev context ID --guard` for current evidence. Older tasks may have no baseline.
- `dev skills eval --model` adds four synthetic, multi-step tool simulations with qwen3:14b via Ollama on 127.0.0.1. Install that model separately if desired. Only fictional scenarios, generic instructions and simulated responses are sent. There is no remote fallback. PASS indicates first-try completion, RECOVERED required simulated guard feedback and FAIL indicates an unfinished or incorrect sequence. The command exits nonzero on failures. Use --json to inspect the observed steps. This measures the local simulator, not your desktop agent.
- Daily counts in `~/.local/state/dev-skills/usage.json` contain skill names, event types and totals. No project names, prompts or file bodies are added. Older days are pruned on the next recorded event. Set `DEV_SKILLS_NO_STATS=1` for commands that should bypass the counters. Removing usage.json resets the counters only. Guard results count launcher attempts, including failed attempts.

### Agent reliability

`dev skills reliability` shows the latest recorded run of each task grouped by agent, plus 30-day Stop hook counts. `dev skills eval --json` also reports agent runs. Direct edits outside an agent task are invisible. A recorded root match proves a path comparison, not that every file was read. A past guard pass is historical.

Start or resume with --agent. Inspect the returned paths before editing using `dev context ID --root PATH` once for each checkout. Reopening with --agent starts a new run. The completion guard requires all roots and branches to match, verification after inspection, a subsequent handoff with --done and --next, and a fresh checkout probe. The snapshot uses Git revision, branch and changed file metadata, including files inside new directories up to 3,000 entries. Ignored files and submodule contents remain outside its scope.

For a local ticket inspect the Zed commands first. Preview with `dev context ID --task PATH LABEL`, repeating --task for each root, then add --run only for reviewed, trusted checks. This runs the selected plain shell commands in their own checkout roots. It rejects alternate shells, arguments, custom environments and unsupported labels. Never choose a deployment or device task. A preview never records a pass. For a VM task use the profile's scoped verification command. Save `dev handoff ID --done "verified change" --next "next action"` and run `dev context ID --guard`.

Install the Stop event with `dev skills hooks install`, then review hook trust in the agent. Only a recent active --agent task in the matching session can prompt a correction. Stop checks evidence and may probe Git using the existing launcher, with a ten-second timeout. It runs no tests and authorizes no operations. It requests one continuation if evidence is missing or stale. A blocked or interrupted task can be reported as such. Remove the dev skills hook entry from Stop to disable that reminder. The private task store keeps a digest of session and checkout identities and timestamps for the latest run. It stores no conversation text or raw session ID.

## Task picker

Run `dev` or `dev menu` in a terminal. The home screen reads saved tasks locally, including next steps, blockers and the latest recorded checks. Type to find projects, tasks and actions together. Enter opens a project or resumes a task. If discovery times out, use Ctrl-O to retry. Escape cancels. Without fzf, enter the displayed number. The direct commands still work.

| Shortcut | Action |
| --- | --- |
| Ctrl-O | Discover projects and open the selection |
| Ctrl-N | Start work on selected projects |
| Ctrl-R | Review all open tasks using current checkout state and cached upstream refs |
| Ctrl-F | Preview finishing a task |
| Ctrl-D | Run the profile doctor |

Choose **Task actions** to inspect a checkout, verify, review a handoff, pause or check completion evidence. Enter also resumes a task in review mode. **Today** includes changes and ahead/behind counts. Idle resource actions are previews only. On multi-project profiles Tab selects multiple roots. Review the exact commands before running any verification.

`dev menu --json` returns the local task summary. Add `--review` to check Git and verification evidence with a bounded wait. Offline, missing and timed-out results are unknown. Seven days without an updated handoff or task is an attention reminder only.

`dev finish ID --dry-run --json` returns one structured review. A recorded pass without a matching pre-check snapshot is unbound or stale. Rerun scoped checks. Agent tasks also require a current handoff and guard. A matching file set or equivalent patches can indicate a squash merge, cherry-pick or rebase. Review these cases manually, especially reverts or later changes. Only clean checkouts with confirmed ancestry in cached integration refs and current verification can use the picker's archive action. It prompts first and rechecks eligibility. Only the bookmark changes. No branches, files, sessions or previews are removed.

## Local workflow

Use the task picker to see the suggested next action. Review with cached Git refs before archiving. A saved blocker prevents archival. Once resolved, clear it with dev handoff ID --blocker "" and renew the guard for agent work. No cleanup is implied.

Use dev menu --metrics for offline counts or add --review for current verification. Health summary runs bounded diagnostics and returns only counts, states and timings. Hook counters cover calls with session IDs over the last 30 days. They store no prompt text. A short continuation gets a reminder only with one recent active agent task bound to that session. Treat reminders as advice, never permission.

### Workflow acceptance and controls

Use dev menu --plan ID for an ID-only proposal and --unplan ID to forget a proposal. Start a task normally to supersede the proposal. The picker reads saved task state and cached names immediately. Use Refresh project names or dev menu --refresh to rediscover projects. Choose Review to recompute verified, ready-for-review and merged states. A blocker stays visible alongside progress. Bare review and check prefer a unique current root or agent session. Conflicting matches always require selection.

Run dev menu --all for archived and proposed work or dev menu --cleanup to review retained resources alongside live evidence. Archival still needs an explicit action. Never remove an active worktree, running session or branch on the strength of the preview.

Use dev skills reliability to distinguish installed hooks, observed same-session events and verified Stop receipts. The latter requires a saved guarded run. Event names and a session digest stay in the local account for up to 30 days or 128 recent sessions. The tool does not store prompt text. A new task run supersedes prior evidence. No recorded event means unknown.

Locked npm and uv environments are opt-in per checkout. A cache entry is keyed by the checkout, runtime and manifest contents. Automatic refresh is offline. Existing unmanaged environments, linked workspaces, source builds and other package managers need separate review. The cache keeps previous environments on failure.
