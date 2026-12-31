# 08 · Toby the agent: steerable tasks, permissions, connectors

Phase 6 turns Toby from "does one thing when asked" into an agent that runs several jobs,
lets you steer them while they run, uses your desktop and your accounts, and only does
what you allowed. Built in parallel by three agents (see `docs/agents/README.md`).

| Part | What you can say or see | Where |
|---|---|---|
| 6a steerable tasks | "cancel task 2", "pause the mail one", "task 1: don't answer them", "what are you working on?" | `tasks.py`, `orchestrator.py` |
| 6b desktop hands | risk levels, Permissions panel, Desktop docs, VS Code jump, window control, clipboard | `tools.py`, `winapi.py`, `hud_pages.py` |
| 6c connect accounts | smart links, `toby connect gmail`, Connections page, Gmail, Calendar | `connectors/` |
| 6e hands on any app (next) | "open WhatsApp, go to Mom, type I'll be late" | planned |

---

## 6a · Tasks you can steer

### The task engine (`tasks.py`)
Every request becomes a **Task** with a state:

```
queued ──► running ──► done / failed
   │          │  ▲
   │          ▼  │
   │       waiting (needs your OK)
   ▼          ▼
 paused ◄── paused          (any active state) ──► cancelled
```

Up to 3 run at once; the rest wait, **higher priority first**. Each task has an **inbox**.
Before every step (the moment just before it runs a tool) the task calls `checkpoint()`:

- **paused** → it waits right there (and keeps its slot) until you resume it,
- **cancelled** → the step is refused and the task ends,
- **a redirect note** ("don't answer them") → the step is *not* run; instead the AI is told
  what you changed and decides again, keeping what it already fetched.

An AI request already in flight can't be interrupted, so steering always lands at the
next step. That's the trick that makes it safe: nothing is ever stopped halfway through
a tool.

**Retries:** a tool that hits a network error is tried up to 2 more times (0.5 s, then 1 s).
A step that *changes* something is never repeated, so a "send" can't happen twice.

### The orchestrator (`orchestrator.py`)
Before a message becomes a new task, `route(text, runner)` checks if it's about a task that's
already going: status, cancel/stop, pause/resume, redirect, priority. It uses patterns, no
AI, so it's instant and free. Tasks can be named by number ("task 2", "#2") or by words
("the mail one" matches the task whose text mentions mail). If that's ambiguous, Toby asks
which one and never guesses. Anything else goes on as a new task.

### The mail example (the test that proves it)
A scripted test plays the whole story with fake tools: Toby is about to answer your mail,
you say "don't answer them, just keep what you fetched", and meanwhile it writes a summary
doc and opens VS Code. It found a real bug: when the AI planned **several** replies in one
go, the redirect only stopped the first. Now the whole batch is skipped. Cancelling while
Toby waits for your Allow/Deny also withdraws the question, and speech stops right away.

---

## 6b · Desktop hands and your permissions

### Risk levels
Every skill declares how risky it is:

| Level | Meaning | Default |
|---|---|---|
| read | looks, changes nothing | runs on its own |
| write | changes something you can undo | just runs (or Ask, your choice) |
| sensitive | send, post, pay, delete, shut down, run commands | always asks, except a typed message to someone you switched "send at once" on for: that gives you 3 seconds to stop it |

A skill's own check can *raise* the level for one call (shutting down is sensitive, locking
isn't) but never lower it.

Until phase PL2, **write** asked first. All those questions got a yes, and a question you always say yes to
protects nobody: you stop reading it. What does protect you is `trust.py`. Once the AI has read text from others,
like a mail, a change you didn't ask for yourself asks, whatever the settings say.

### The Permissions panel (Approvals page)
Your control room for trust: every skill, grouped by risk, with **ASK / AUTO / OFF**.
- **OFF** hides the skill from the AI completely (it isn't even told it exists) and refuses it.
- **Sensitive skills can be Ask or Off, never Auto.**
- Changes apply instantly, even to tasks already running, because the setting is read at
  the moment of each step. *Reset to safe defaults* puts everything back.
- Recent Allow/Deny decisions are listed, so you see what you've let Toby do.

### New skills
- **desktop_doc**: create, add to or replace a file on your Desktop: Word, PowerPoint, Excel, PDF or plain text (overwriting asks).
- **vscode_open**: open a project, file, `file:line`, or a function by name (`code -g`).
- **window_control**: switch to, minimize, maximize, snap left/right, close, by window name
  (`winapi.py`, plain Windows calls through `ctypes`).
- **clipboard**: read what you copied (so the AI can summarize, translate or fix it), or
  replace it with the fixed version.

---

## 6c · Connecting your accounts

There are two ways to use an online service, and Toby uses both:

| | Smart links | Official API |
|---|---|---|
| How | opens the page already filled in; **you** press Send | talks to the service directly |
| Setup | none | one-time: your own OAuth app (`docs/connect/google.md`) |
| Can read your data | no | yes (with your permission) |
| Examples | Gmail / Outlook compose, Calendar event, WhatsApp, Spotify, Maps | Gmail search/read/draft/send, Calendar agenda/free time/add |

### Signing in safely (OAuth 2.0 for desktop apps, `connectors/oauth.py`)
1. Toby starts a tiny web server on your PC only (`127.0.0.1`, random port).
2. Your browser opens the service's own consent page. Toby never sees your password, and
   you see exactly what it's asking for.
3. You allow it; the browser comes back to that tiny server with a one-time code.
4. Toby swaps the code for tokens.

Two locks: **state** proves the answer belongs to Toby's question, and **PKCE** (a secret
only Toby knows, sent as a hash first and in full later) makes a stolen code useless.

Tokens go into **Windows Credential Manager** through `keyring` (`connectors/vault.py`),
never into files or the repo. The AI never sees them, only the results.

### Using it
```
toby connect gmail        sign in (asks for your OAuth app's client ID the first time)
toby connections          what's connected
toby disconnect gmail     forget the tokens
```
The **Connections page** in the HUD (Ctrl+7) shows the same, with Connect/Disconnect buttons.
Skills of a service only exist while it's connected. Reading mail is *read*; drafting is
*write*; **sending is sensitive** (always asks).

---

## How it was built: lessons

- **Parallel agents need contracts written first.** The risk-level shape (`"risk": "read" |
  "write" | "sensitive"`) was agreed before beta and gamma started, so their pieces fit.
- **Shared files are where agents collide.** `tools.py`, `hud.py` and the test setup were
  touched by two agents; the orchestrator checked with `git merge-tree` before merging and
  had the later branch rebase.
- **CI on GitHub is a different PC.** Two tests passed at home and failed there: its screen
  is smaller, so fewer rows fit. Tests now pretend the screen is 1920×1080, helper threads
  are daemons (a failed test can't freeze the run), and the job stops after 15 minutes.
