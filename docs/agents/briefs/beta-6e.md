# beta: Phase 6e, hands on any app

Read RULES.md first. You push as **anxmeshhh**. Start ONLY after the orchestrator says
PR #30 is merged: then `git fetch`, create branch `phase-6e/app-hands` from
`origin/main`, and open ONE draft PR "Phase 6e: hands on any app" after checkpoint 1.

Goal: Toby uses apps the way the user does. "Hey Toby, open WhatsApp, go to Mom and type
I'll be late" / "tell Claude to make 4 agents: one orchestrator and 3 workers".

## Checkpoint 1: issue #34 Type into any app
A `type_into` skill: window (part of title/app name), text, press_enter (bool).
- Reuse your window_control matching/focus code in `toby/winapi.py`.
- After focusing, CHECK the foreground window really is the target (GetForegroundWindow);
  if not, stop with a friendly ToolError. Re-check before Enter. Never type into a
  window that isn't the one the user named.
- Type with SendInput + KEYEVENTF_UNICODE (any language, emoji via surrogate pairs),
  in small chunks, behind small module-level functions so tests can fake them.
- Risk: typing without Enter = write; pressing Enter = sensitive (always asks; the
  approval text shows the exact window title and the exact text). Terminals (window
  class/title of PowerShell, cmd, Windows Terminal, or anything titled with "claude")
  are always sensitive, even without Enter.
- Plain results ("Typed into WhatsApp.", "Sent in WhatsApp.").

## Checkpoint 2: issue #35 WhatsApp: message a contact by name
A `whatsapp_message` skill (contact name, message): open/focus the WhatsApp desktop app
(the existing open_app path finds it; fall back to WhatsApp Web via open_web), open its
search (Ctrl+F in the desktop app), type the name, open the first chat, type the message,
and press Enter only after approval (sensitive). Short waits between steps, each step
re-checks WhatsApp is still in front. If it can't confirm the chat opened, stop and say
so rather than typing somewhere else. Keep the key-press sequence in one small table so
it's easy to fix when WhatsApp changes.

## Checkpoint 3: issue #36 Tell a running Claude Code session what to do
A `tell_claude` skill (message, optional folder): find the terminal window running Claude
Code (its title is set by Claude Code; also match windows titled with "claude"); if
several, ask which (list titles); type the message and press Enter after approval
(sensitive, shows the exact text). Option `new_session=true`: instead start a fresh
`claude "<message>"` in a new PowerShell window in the given folder (risk sensitive,
since it starts an agent), the same way toby_agents\start-*.ps1 do it.

## Rules again
- Tests use fakes ONLY. Never send real keystrokes, never touch real windows.
- Add each skill to the Permissions panel automatically (it already lists every tool).
- Watch the tool-description token cap test; keep descriptions short.

## Then
Tick all boxes, `gh pr ready`, report PR URL, what changed, test count.
