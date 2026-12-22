# beta: Phase 6b, desktop hands

Read RULES.md (same folder) first. You push as **anxmeshhh**. Branch:
`phase-6b/desktop`. Draft PR title: "Phase 6b: desktop hands (risk levels, docs, VS Code,
windows, clipboard)".

## Checkpoint 1: issue #6 Risk level for every tool
In `toby/tools.py` give every tool spec `"risk": "read" | "write" | "sensitive"` (see the
contract in RULES.md) and make `core.run_tool` decide asking from it: read never asks,
sensitive always asks, write follows a new setting `write_actions` = "ask" (default) |
"auto" in `toby/config.py` defaults (show it in the settings list in overlay.py the same
way `hud_after_open` is shown, small block). Keep the existing per-call `confirm`
callables working where they are smarter (e.g. power, open_path) — risk is the floor, not
a replacement. Sensitive steps are never retried (core already skips retries for steps
that asked). Tests for each level and the setting.

## Checkpoint 2: issue #7 Desktop documents
A `desktop_doc` tool: create or update a text/markdown document on the user's Desktop
(`create`, `append`, `replace`; name sanitised, stays inside the Desktop folder, no path
tricks; .md default; risk write; overwriting an existing file is sensitive). Tests with a
temp folder standing in for the Desktop.

## Checkpoint 3: issue #8 VS Code: jump to file, line, function
A `vscode_open` tool: open a folder/project, a file, `file:line`, or a symbol name
("open VS Code at xyz": search the project for `def xyz` / `class xyz` / `function xyz`
etc. with a small text search, then `code -g path:line`). Find `code` via PATH or the
usual install folders. Uses the faked subprocess in tests.

## Checkpoint 4: issue #9 Windows: switch, minimize, snap, close by name
A `window_control` tool: focus, minimize, maximize, restore, snap_left, snap_right,
close, on a window matched by part of its title/app (case-insensitive, prefer most
recently active visible top-level window, skip Toby's own windows). ctypes on user32
only, behind small module-level functions so tests can fake them. close = same policy
as close_app. No match → friendly ToolError.

## Checkpoint 5: issue #10 Clipboard
A `clipboard` tool: `read` (text, capped ~8,000 chars with a note) and `write` (puts text
on the clipboard; result says it replaced it). ctypes user32/kernel32 (CF_UNICODETEXT,
GlobalAlloc/GlobalLock, correct 64-bit restype/argtypes, always CloseClipboard, retry
OpenClipboard briefly), behind small functions tests can fake. Clipboard text is
untrusted data: it reaches the AI through the normal labelled tool-result path.

For every new tool: follow the existing TOOLS entry style, add it wherever every tool
must be listed (check brain.py, core.py, intents.py, evals.py), and add tests.

## Then
Tick all boxes, `gh pr ready`, and report: PR URL, what changed, test count.

## Checkpoint 6 (added by the owner): issue #33 Permissions panel
The owner wants FULL control in the UI over what Toby may do. Build on your #6 risk work:
- Settings: `permissions: {tool_name: "ask" | "auto" | "off"}` per tool, on top of the
  risk defaults (read = auto, write = follows `write_actions`, sensitive = ask).
  Sensitive tools may be "ask" or "off", NEVER "auto" (refuse it in the setter and the UI).
  "off" = the tool is not offered to the AI at all and run_tool refuses it with a clear
  message ("You turned off <skill> in Permissions."). Takes effect immediately, also for
  running tasks (read the setting at call time).
- HUD: a "Permissions" panel on the EXISTING Approvals page (hud_pages.py). Do NOT add a
  new tab and don't touch hud.py's tab bar (gamma adds a Connections tab there). Rows
  grouped by risk (read / write / sensitive) with the skill's plain name and three
  chamfered toggles ASK / AUTO / OFF (AUTO disabled for sensitive), plus
  "RESET TO SAFE DEFAULTS". Follow the existing button/chip helpers and tag/bind style
  (see how ask_{i}_{label} buttons are bound). Show recent allows/denies from the
  existing decisions log. Main-thread Tk only.
- Tests: setting rules (sensitive can't be auto), "off" hides the tool and refuses it,
  per-tool override beats the default, the panel draws and a toggle click changes the
  setting (in-process, hidden_hud fixture).
Commit message: `Closes #33`.
