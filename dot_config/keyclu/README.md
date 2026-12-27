# KeyClu favorites

KeyClu is installed by the managed Brewfile. Its supported `.keyclu` import file
is `~/.config/keyclu/favorites.keyclu`; it contains app-specific groups for Zed,
Ghostty, Slack, and Zen, plus global AeroSpace shortcuts.

## First setup

1. Run `keyclu-favorites` to open KeyClu and import the favorites file.
2. Grant KeyClu access in **System Settings > Privacy & Security > Device Control
   and Data Access** on macOS 27 (called **Accessibility** on earlier macOS).
3. In KeyClu **Settings > Integrations**, enable **My Shortcuts**.
4. Keep **Launch at Login** enabled in General settings.
5. In the app you are using, press Command twice and hold the second press to
   see the shortcut popup. Global AeroSpace entries also have their own
   **My Shortcuts** panel in KeyClu's menu.

KeyClu displays reminders; it does not redefine the shortcuts in these apps.
Multi-key Vim sequences are displayed as reminder text rather than registered
key combinations. Zed's which-key menu still handles those sequences.

## Update favorites

Edit the source `dot_config/keyclu/favorites.keyclu`, apply that file with
chezmoi, and run `keyclu-favorites` to re-import it. Check KeyClu's My Shortcuts
view after importing; manage any unwanted or duplicate groups there.

The format maps app bundle IDs to named groups. Each shortcut is an array of
`[title, modifiers, macOS virtual key code]`; a text-only reminder uses
`[title, "", -1]`. Imported key codes follow the current keyboard layout in
KeyClu. The source file's titles name the intended actions.

References:

- https://github.com/Anze/KeyCluCask/wiki/My-Shortcuts
- https://github.com/Anze/KeyCluCask/wiki/FAQ

Runtime preferences and KeyClu's SQLite database are kept out of chezmoi;
use the supported import file to transfer favorites between machines.
