# Keyboard practice

The short reference is in `~/.config/zed/keyboard-reference.txt`.
Import that file into macOS Stickies, then choose **Window > Float on Top**.
Place the note near the edge of your secondary display. With AeroSpace, use
`Option-Shift-Space` to float the note if it is tiled, and `Option-Shift-Tab`
to move it to the next monitor. Its visibility follows its AeroSpace workspace.

## Discover shortcuts

In Vim normal mode, press Space and wait 350 ms for Zed's which-key menu.
Existing bindings include `Space f f`, `Space t t`, and `Space t r`;
`Space a a` focuses the agent. The automatic menu avoids the default manual
which-key shortcut's conflict with AeroSpace's `Option-/` layout shortcut.

`Ctrl-Option-E` focuses the central editor. `Ctrl-Option-A` and
`Ctrl-Option-T` toggle focus between the agent/terminal and the editor.
`Ctrl-W h/j/k/l` also navigates from non-terminal docks; the terminal keeps
its shell's `Ctrl-W` behavior. Use the dedicated focus shortcuts there.

Relative line numbers appear in normal mode and absolute numbers in insert mode.
Use them for counted motions, such as `7j`, when a semantic jump is unavailable.

## A two-week routine

- Days 1–3: find files, symbols, definitions, references, and return to the editor.
- Days 4–6: edit with `ciw`, `ci"`, function text objects, and repeat with `.`.
- Days 7–9: navigate diagnostics, open code actions, and run focused tests.
- Days 10–14: complete the ticket-to-MR loop using the agent and task picker.

Practice during normal work for 15 minutes per day. When you reach for the mouse,
note the action and find it with `Cmd-Shift-P`. Add a binding only when an action
recurs and its default is awkward. Keep the floating reference to the shortcuts
you are currently learning, and rotate familiar ones out each week.

To diagnose a binding, use `zed: open default keymap` and
`dev: open key context view` from the command palette.

These files and the matching Zed settings/keymap are managed by chezmoi.
