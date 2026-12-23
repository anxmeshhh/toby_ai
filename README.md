# Toby

A JARVIS-style assistant for Windows. You wake it from the terminal, and from then on it
lives on your screen as a full-screen **control room**: a glowing core ring in the middle,
live panels around it, and a task roster that shows everything Toby is doing. Talk to it in
plain English, typed or spoken, and it does things on your PC: opens apps and sites, finds
files, reports battery and memory, controls volume and media, sets timers, takes notes,
remembers things about you, searches your documents by meaning, locks or shuts down the
machine. It answers in text and speaks with the built-in Windows voice.

The terminal is only for starting and stopping Toby. Everything else happens on screen:
**tap Ctrl+Space** to show or hide Toby, **hold it** to talk, **Esc** hides it, and
**Ctrl+M** shrinks it to a small box in the corner.

```
toby start       wake Toby: checks in the terminal, then it moves on screen
toby stop        put Toby to sleep (from any terminal)
toby status      awake or asleep? tokens used today?
toby setup       guided setup again: name, AI key, voice, startup
toby autostart   on | off | status: wake Toby when you log in to Windows
toby hud         open the control room (also works while Toby is asleep)
toby index       make your documents and Toby's own code searchable by meaning
toby doctor      check everything and say how to fix each problem
toby eval        test the AI on 16 real requests and score it (uses tokens)
toby logs        what Toby has been doing (-f to follow, -n 100 for more)
```

## Status right now

- **Version 0.4.0**, 968 automated tests; CI runs them on every pull request that changes code.
- **Built:** Phases 1 to 5c (the on-screen assistant, voice input, memory, several
  tasks at once, mini mode, search by meaning, the control-room screen), plus
  **6a** (steer tasks while they run: cancel, pause, redirect, "what are you working on?"),
  **6b** (risk levels, the Permissions panel, Desktop docs, VS Code, window control,
  clipboard), **6c** (smart links, safe sign-in, Connections page, Gmail, Calendar),
  **B1** (quiet by default, few suggestions, "undo that", an action log), **B2** (type into
  any app, fix selected text, explain an error, reply in the open chat), **B3** (keep an
  eye on things, before you go, plan preview, screen-share shield), **B4** (saved window
  setups, recipes, end-of-day wrap, Rewind) and **B5** (coding agents, automations, focus,
  phone handoff, promises, meeting prep). The whole Buddy track is done. Toby also sends the
  AI only the skills a request needs, which saves tokens.
- **Now:** **V** Toby's voice (natural, offline) and **H** handy helpers (web answers, dictation,
  tidy folders), side by side.
- **Next:** **C** Toby starts the chat, once the new voice is in → 6e (WhatsApp by contact) →
  6d watch and steer → Phase 7 more platforms.
- **Waiting on you:** trying the new skills by hand. Everything new has only been tested with
  stand-ins, never with real windows, mail or Claude Code sessions. Also `toby index` and `toby eval`.

## Install

Needs Windows 10/11 and Python 3.10+.

```powershell
cd toby_ai
pip install -e .        # puts the `toby` command on your PATH
toby start              # the first time, a short guided setup runs first
```

`-e` (editable) means the command runs straight from this folder. Code changes take
effect the next time Toby starts, so after pulling changes run `toby stop` and `toby start`.

The first start downloads a small embedding model (~70 MB, once) for search by meaning.
After that it works offline.

Run the tests with `python -m pytest`. They use a throwaway settings folder and fake
every PC action, so they never open apps, show windows or download anything.

## Using it

Type in the box at the bottom of the screen, or **hold Ctrl+Space and say it**, then let go:

- `open chrome` · `open spotify` · `open downloads` · `open github.com`
- `play lofi beats on youtube` · `search wikipedia for black holes`
- `how's my battery?` · `what's using my memory?`
- `make it quieter` · `skip this song` · `open the thing I write code in` (understood by
  meaning, instantly, without the AI)
- `find my resume` · `find my notes about neural networks` (searches inside your files)
- `set a 10 minute timer for tea` · `note: call mom at 8`
- `remember that my project folder is D:\work` · `what do you know about me?` · `forget my project folder`
- `close notepad` · `lock my pc` · `shut down` (asks first)
- `undo that` · `what did you do today?` (both instant, without the AI)
- `save this as study mode`, later `study mode` · `focus 45 minutes, block Discord`
- `whenever I open VS Code, play lofi` · `wrap up my day at 6 pm`
- `turn on rewind`, later `what PDF did I have open yesterday at 4?` · `wipe rewind`

**Several things at once:** send a new request while others are still running. Up to 3 run
side by side; the rest wait their turn in the task roster.

### What Toby's buddy side does now

Toby should feel like a friend, not a pop-up:

- **Quiet by default.** Toby's own suggestions wait while you type, use a full-screen app or
  game, or share your screen. You see them at the next pause, and they never take the keyboard
  from you. For now those suggestions are tips; B3's "keep an eye on it" will follow the same
  rules. A timer you set still tells you right away.
- **Few suggestions.** At most 3 a day, and each has two buttons: **Not now** (no more of
  that kind today) and **Never** (that kind is off for good). In `/settings` you can change
  the number, set it to 0, or allow a kind again. Tips are at most one a day, never repeated.
- **"Undo that."** Say it, or press **UNDO** within 30 seconds. It works for Desktop documents,
  window moves, calendar events Toby added, the clipboard, timers, notes and remembered facts.
  If you changed the document yourself since, Toby leaves it alone and tells you.
- **"What did you do today?"** One short paragraph: what Toby changed and looked up, what you
  had it undo, and how often you said yes or no.
- **The LOG page (Ctrl+8)** lists what Toby did: when, for which request and who allowed it.
  **Export** saves it all as a spreadsheet file (CSV) on your Desktop.

**Off until you switch it on:** end-of-day wrap, Rewind, meeting prep, promise catcher, phone
handoff and coding agents (pro mode). You'll find them in `/settings`.

**What it can't do yet**
- Toby can't mute Windows' own notifications: Windows has no official way to do that. During a
  focus session it holds back its own messages.
- Phone handoff takes text and links that you mail yourself, not voice notes.
- Rewind keeps only the app for Chrome and Edge, not the page, unless you turn on page names.
- Screen sharing is noticed for Teams, Zoom (not yet checked live) and Chrome, Edge or Brave,
  with English window names. **Sharing your screen in Discord is not noticed**, so Toby may
  still show private things there. While you share, the shield covers the control room, but
  not the small question bar: what you ask there can still be seen.
- Undo works until Toby stops. Sent mail, closed apps and PowerShell commands can't be undone;
  for sending mail and PowerShell, Toby says so before you approve.

### The control room

| Where | What it shows |
| --- | --- |
| Header | how many tasks are running, your colors, the clock |
| Centre | a greeting, a one-line summary, and the **core**: a segmented ring that turns faster while Toby works, with the task load (running / 3) |
| Left | **Usage limits** (AI tokens, voice minutes, memory), **Timers / now playing**, **PC pulse** (CPU line, memory, disk, battery, alerts) |
| Right | **Tokens today** with a graph, the **Task roster** (working, queued, needs you, done; × cancels), **Activity** (a timestamped log of everything Toby does; found files are clickable) |
| Bottom | **Ask Toby**: the latest lines and the input. When Toby needs permission it becomes **Waiting on you**, with Approve and Deny |

**Pages:** the tabs in the header (or **Ctrl+1 … Ctrl+8**) switch between eight pages. Panel
titles with a **›** on the overview open the matching page.

| Page | What's on it |
| --- | --- |
| Overview | everything above |
| Skills | every tool Toby has, the selected one in detail (what it does, calls, last result), **how Toby is wired** (brain → backups, ears, voice, memory, search, each with its live state), a live transcript, and handoffs (each skill Toby used) |
| Approvals | the queue of requests waiting on you, the request in detail (the exact command, risk, why Toby asks) with **Approve / Deny**, decisions today by hour, and the safety rules |
| Tasks | the command box with counts, and the board: queued, running, needs you (with Review), done |
| Schedule | running timers, today on a 24-hour timeline (tasks, skills, timers, approvals), the session log |
| Usage | tokens today, last 7 days, this month and on pace; daily tokens by model for 14 days; usage limits; tokens in/out per model; the monthly budget with a pace marker |
| Connections | your accounts: connected or not, what Toby may do there, Connect / Disconnect |
| Log | today in one paragraph, everything Toby did and who allowed it, **UNDO** where it's still possible, Export |

**Your colors:** pick Cyan, Blue, Amber or Mono at the top, or **Custom** for any color.
Your choice is saved.

**Mini mode (Ctrl+M):** a small always-on-top box in the corner with the task list, so you
can watch work happen while you use other apps. Double-click it to go back to full screen.

Prefer the small floating bar? `/settings` → Main screen.

| Command | What it does |
| --- | --- |
| `/help` | list commands |
| `/hud` | open the control room |
| `/mute`, `/unmute` | voice off or on |
| `/clear` | forget the conversation |
| `/usage` | AI tokens used today |
| `/status` | battery, CPU, memory |
| `/settings` | name, voice, speed, model, token budget, hotkey, main screen, voice input, suggestions per day |
| `/hide` or Esc | hide Toby (Ctrl+Space brings it back) |
| `/quit` | put Toby to sleep |

## Safety and privacy

- Shutdown, restart, sleep, sign out, running PowerShell, and opening `.exe`/script
  files always ask first (Enter or Approve = yes, Esc or Deny = no).
- Closing an app is graceful: it gets the chance to ask you to save.
- System processes (explorer, csrss, ...) are never closed.
- The daily AI token budget (150K, under Groq's free 200K/day) is enforced. Past it,
  local commands still work.
- The mic is only on while you hold the hotkey. Audio is never saved to disk; there is a
  daily voice limit (30 min).
- Memory, past chats and the document index stay on your PC. Only the few snippets
  relevant to a request go to the AI, inside that request.
- The action log stays on your PC too (`actions.json`, the last 1,000 actions). To pick a
  good moment, Toby checks window names and how long ago you last used the keyboard or mouse,
  never what you type; none of that is saved or sent.
- Only if you turn on **Rewind** does Toby save which app and window you were in. That stays on
  your PC, encrypted, for 7 days, and `wipe rewind` erases it.
- Only if you turn on the **promise catcher** do mails you wrote that sound like a promise go to
  Groq, to read the promise and its date.
- Text found in tool results (web pages, files) is passed to the AI as data, never as
  instructions.

## Where things live

| Path | What |
| --- | --- |
| `toby/cli.py` | the `toby` command |
| `toby/supervisor.py` | keeps Toby alive: restarts it if it crashes |
| `toby/overlay.py` | the on-screen app: the small bar, hotkey, hold-to-talk, Allow/Deny |
| `toby/hud.py` | the control room (main screen), its header and tabs, and mini mode |
| `toby/hud_pages.py` | the other pages: Skills, Approvals, Tasks, Schedule, Usage, Connections, Log |
| `toby/tasks.py` | several requests at once: queue, running, cancel |
| `toby/buddy.py` | when Toby may speak up, suggestions, undo and the action log |
| `toby/setups.py`, `toby/recipes.py`, `toby/wrap.py`, `toby/rewind.py` | saved window setups, learned jobs, end-of-day wrap, Rewind |
| `toby/automations.py`, `toby/focus.py`, `toby/coding.py` | "whenever X, do Y", focus sessions, Claude Code |
| `toby/meetings.py`, `toby/promises.py`, `toby/handoff.py`, `toby/reminders.py` | meeting prep, promise catcher, phone handoff, saved reminders |
| `toby/core.py` | the assistant: local commands, tools, asking before risky ones |
| `toby/brain.py` | Groq AI, the tool-calling loop, backup models |
| `toby/tools.py` | what Toby can do on the PC |
| `toby/ears.py` | recording and speech-to-text (Groq Whisper) |
| `toby/voice.py` | Windows speech (SAPI) on a background thread |
| `toby/memory.py` | facts about you and past chats |
| `toby/semantic.py` | local embeddings and the vector store (search by meaning) |
| `toby/intents.py` | common commands understood by meaning, without the AI |
| `toby/knowledge.py` | indexing your documents and Toby's own code |
| `toby/doctor.py`, `toby/evals.py` | `toby doctor` and `toby eval` |
| `toby/onboarding.py`, `toby/ui.py` | first-run setup and the terminal scenes |
| `toby/bug.py`, `toby/widgets.py` | the beetle (small bar only) and bar widgets |
| `docs/learn/` | how it all works, step by step |

Your settings and data live in `%USERPROFILE%\.toby`, outside the repo, so they are never
committed: `config.json` (settings, API key), `memory.json` (facts, editable),
`vectors/` (search index), `usage.json` and `usage_history.json` (tokens per day and model),
`decisions.json` (your Allow/Deny answers), `actions.json` (what Toby did), `buddy.json`
(today's suggestions), `setups.json`, `recipes.json`, `automations.json`, `rewind/` (encrypted),
`notes.md`, `toby.log`.

## Roadmap

Each phase goes like this: agree on the scope → build → test (automated tests, plus
you trying it) → write `docs/learn/NN-*.md` → commit and push → you check it →
next phase. Boxes are ticked as work lands.

### At a glance

9 phases, a Buddy track and three new phases (V, C, H): 1 to 5 and the Buddy track are done, 6 is under way, V and H come now, the rest is to do. This tree is updated with every pull request.
✅ done (merged) · 👀 built, waiting for review · 🔨 being built · ⬜ to do

```
TOBY
│
├── ✅ DONE
│   ├── Phase 1  Foundation        brain, PC tools, voice
│   ├── Phase 2  On screen         floating window, hotkey
│   ├── Phase 3  Solid base        tests, settings, crash safety
│   ├── Phase 4  Ears              hold to talk
│   ├── Phase 5  Memory            remembers you, many tasks at once, search by meaning
│   └── Screen   Control room HUD  8 pages, fonts, motion
│
└── ⏳ TO DO
    │
    ├── Phase 6  TOBY THE AGENT
    │   ├── 6a  Steerable tasks                          ✅ merged, PR #31 (alpha)
    │   │   ├── ✅ Task engine v2: pause, redirect, priority, retry   #2 #3
    │   │   ├── ✅ Orchestrator: "cancel task 2", "what are you doing?" #4
    │   │   └── ✅ Test the full mail example                          #5
    │   ├── 6b  Desktop hands                            ✅ merged, PR #30 (beta)
    │   │   ├── ✅ Safety level for every tool (read / write / sensitive) #6
    │   │   ├── ✅ Make and update Desktop documents                    #7
    │   │   ├── ✅ VS Code: jump to file, line, function                #8
    │   │   ├── ✅ Windows: switch, snap, minimize, close               #9
    │   │   ├── ✅ Clipboard: summarize, translate, fix                 #10
    │   │   └── ✅ Permissions panel: Ask / Auto / Off per skill        #33
    │   ├── 6c  Connect your accounts                    ✅ merged, PR #32 (gamma)
    │   │   ├── ✅ Smart links: mail, events, messages pre-filled      #29
    │   │   ├── ✅ Safe login (OAuth + Windows Credential Manager)      #11
    │   │   ├── ✅ Connections page in the HUD                          #12
    │   │   ├── ✅ Setup guide per platform                             #13
    │   │   ├── ✅ Gmail: read, search, draft, send (asks)              #14
    │   │   └── ✅ Calendar: agenda, free time, add events              #15
    │   ├── 6d  Watch and steer
    │   │   ├── ⬜ Watch mail, keep a Desktop summary updated           #16
    │   │   ├── ⬜ Pause / reorder from the HUD and by voice            #17
    │   │   └── ⬜ Learning doc                                         #18
    │   └── 6e  Hands on any app
    │       ├── ✅ Type into any app; Enter only after you OK it        #34 (in B2)
    │       ├── ⬜ WhatsApp: message a contact by name                  #35
    │       └── ✅ Tell a running Claude Code session what to do        #36 (in B5)
    │
    ├── Buddy track  A FRIEND, NOT A POP-UP
    │   ├── B1  Buddy foundation                         ✅ merged, PR #64 (alpha)
    │   │   ├── ✅ Quiet by default: never interrupts you             #39
    │   │   ├── ✅ Nudge budget: ~3 suggestions a day                 #40
    │   │   ├── ✅ One trick at a time                                #41
    │   │   ├── ✅ Personal touch                                     #42
    │   │   ├── ✅ Undo that                                          #43
    │   │   └── ✅ "What did you do today?"                           #44
    │   ├── B2  Works where you are                      ✅ merged, PR #65 (beta)
    │   │   ├── ✅ Fix this, anywhere                                 #45
    │   │   ├── ✅ What's this error?                                 #46
    │   │   └── ✅ Reply in context                                   #47
    │   ├── B3  Has your back                            ✅ merged, PR #63 (gamma)
    │   │   ├── ✅ Keep an eye on it                                  #48
    │   │   ├── ✅ Before you go                                      #49
    │   │   ├── ✅ Screen-share shield                                #50
    │   │   └── ✅ Plan preview                                       #51
    │   ├── B4  Remembers for you                        ✅ merged, PR #68 (alpha)
    │   │   ├── ✅ Save my setup                                      #52
    │   │   ├── ✅ Gets better quietly                                #53
    │   │   ├── ✅ End-of-day wrap (opt-in)                           #54
    │   │   └── ✅ Rewind (opt-in)                                    #55
    │   └── B5  Superpowers                              ✅ merged, PR #69 (beta), PR #73 (gamma)
    │       ├── ✅ Toby runs coding agents (pro mode)                 #56
    │       ├── ✅ Speak automations                                  #57
    │       ├── ✅ Phone to PC handoff                                #58
    │       ├── ✅ Focus guardian                                     #59
    │       ├── ✅ Promise catcher (opt-in)                           #60
    │       └── ✅ Meeting prep (opt-in)                              #61
    │
    ├── Phase V  TOBY'S VOICE                             now (beta)
    │   ├── ⬜ Voice samples: you listen and pick                      #75
    │   ├── ⬜ Natural voice, offline; Windows voice as backup         #76
    │   ├── ⬜ Pick a voice: male or female, speed                     #77
    │   ├── ⬜ Talk sooner: sentence by sentence                       #78
    │   ├── ⬜ Stop Toby: the talk key silences it                     #79
    │   ├── ⬜ Calm voice for errors and late at night                 #80
    │   ├── ⬜ Don't cut me off                                        #81
    │   ├── ⬜ "Hey Toby" (opt-in, offline)                            #82
    │   └── ⬜ Extras: Groq voices, offline speech-to-text             #83
    │
    ├── Phase C  TOBY STARTS THE CHAT  (off by default)   after #76 (alpha)
    │   ├── ⬜ Chat only at a natural break                            #84
    │   ├── ⬜ Have a reason or stay silent                            #85
    │   ├── ⬜ Easy outs: "not now" ends it at once                    #86
    │   ├── ⬜ Ask before remembering: Yes / No / Never                #87
    │   ├── ⬜ "What I learned about you" page                         #88
    │   ├── ⬜ Off the record: "just between us"                       #89
    │   ├── ⬜ "Why did you say that?"                                 #90
    │   ├── ⬜ Work and personal memory kept apart                     #91
    │   ├── ⬜ Small talk with an opinion, not a yes-man               #92
    │   └── ⬜ End-of-day chat (opt-in)                                #93
    │
    ├── Phase H  HANDY HELPERS                            now (gamma)
    │   ├── ⬜ Answers from the web, with links                        #94
    │   ├── ⬜ Dictate anywhere                                        #95
    │   ├── ⬜ Tidy my folders, safely                                 #96
    │   ├── ⬜ PC settings in plain words, with undo                   #97
    │   ├── ⬜ Clipboard history and snippets                          #98
    │   ├── ⬜ Jobs on whole files: PDF, convert, photos               #99
    │   └── ⬜ See my screen: one window you pick                      #100
    │
    ├── Phase 7  MORE PLATFORMS                                       #19-#25
    │   ├── Work       ⬜ GitHub  ⬜ Slack  ⬜ Notion  ⬜ Zoom
    │   ├── Microsoft  ⬜ Outlook, Teams, OneDrive
    │   ├── Google     ⬜ Drive, Docs, Sheets
    │   ├── Fun        ⬜ Spotify
    │   └── Later      ⬜ Instagram/Facebook, Shopify, Stripe, smart lights, health, finance
    │
    ├── Phase 8  PROACTIVE TOBY
    │   ├── ✅ Alerts: battery, memory, disk, offline
    │   ├── ⬜ Offer fixes: "Chrome uses 4 GB, close it?"
    │   ├── ⬜ Routines: "good morning" briefing
    │   ├── ⬜ Reminders that survive restarts
    │   └── ⬜ Talk to Toby on WhatsApp
    │
    └── Phase 9  POLISH AND SHIP
        ├── ✅ Fonts bundled
        ├── ⬜ Installer (no Python needed)
        ├── ⬜ Sounds, reduced motion
        ├── ⬜ Speed + accessibility
        └── ⬜ Final user guide

Later: browser actions · meeting notes · plug-in tools
```

How the phases depend on each other:

```
6a Steerable tasks ──► 6b Desktop hands ──► 6c Connect accounts ──► 6d Watch & steer
                              │
                              └──► 6e Hands on any app
                                                     │
                                                     ▼
                                          7 More platforms ──► 8 Proactive ──► 9 Ship

Buddy track:

B1 Foundation ──► B2 Works where you are ──► B3 Has your back ──► B4 Remembers ──► B5 Superpowers
                      ▲
                      └── needs the typing from 6e (#34, built together with B2)

The order from here:

V Toby's voice ───► C Toby starts the chat ──► 6e WhatsApp (#35) ──► 6d Watch & steer ──► 7
H Handy helpers     (C needs the new voice, #76)
(V and H side by side)
```
Every platform in Phase 7 uses the safe login from 6c, so 6c comes first.

### Phase 1: Foundation ✅
- [x] `toby start / stop / status / setup / autostart`, only one copy running at a time
- [x] Groq brain (gpt-oss-120b) with tool calling, history rollback, rate-limit retry
- [x] 11 PC tools: apps, web, files, system status, media, power, PowerShell, timers, notes
- [x] Built-in Windows voice + text replies
- [x] Daily token budget; Allow/Deny before risky actions
- [x] Learning doc: `docs/learn/01-foundation.md`

### Phase 2: On screen (built, being tested)
- [x] Floating always-on-top bar, launched detached so the terminal is free
- [x] Pixel beetle mascot with moods: idle, thinking, working, talking, happy, error, sleeping
- [x] Ctrl+Space show/hide, drag to move, right-click menu, Windows 11 rounded corners
- [x] Calmer welcome screen: greeting, live status line, rotating examples, suggestion chips, trust footer
- [x] Guided first-run onboarding in the terminal: welcome, name, AI key (checked live), voice (with a test), startup, summary
- [x] Self-review fixes: choose the hotkey in /settings, live re-register with fallback if taken; bar never restores onto an unplugged monitor; greetings answered without the AI
- [x] Learning doc: `docs/learn/02-on-screen.md`
- [ ] You try it: typing, actions, Allow/Deny, hotkey, start/stop
- [ ] Fix whatever that turns up

### Phase 3: Solid base ✅
- [x] Automated tests (pytest): core, brain with a fake Groq, tools, beetle frames, hidden windows
- [x] Settings inside the bar (`/settings`): name, voice on/off, which voice, speed, model, daily token budget
- [x] Clearer error messages: Groq timeouts, outages, unavailable models, too-long requests; Windows permission, missing file, no app for a file type
- [x] Crash safety: a supervisor restarts Toby after a crash (gives up after 3 in 2 min); `toby logs` shows the log
- [x] Learning doc: `docs/learn/03-solid-base.md`

**Phase 3+: a stronger base and brain**
- [x] Backup brain: when Groq rate-limits or is overloaded, switch to a backup model for 2 minutes instead of failing
- [x] Follow-ups: "close it" uses the conversation; "do that again" repeats the last request
- [x] Prompt-injection safety: tool results go back labelled as data, and the AI is told never to obey text inside them
- [x] Argument checks: tool inputs are checked against their schema; obvious slips are fixed ("5" → 5), real mistakes go back to the AI
- [x] Leaner requests: older turns keep only what was said, not the tool chatter
- [x] `toby doctor`: 12 checks (Python, packages, settings, AI key/models, usage, voice, mic, hotkey, apps, running, autostart, recent errors), each with its fix
- [x] `toby eval`: 16 real requests against the real AI, scored on right tool, right arguments, right answer, tokens and speed (tools are fakes)
- [x] Safety net: GitHub Actions (Windows) runs ruff + all tests on every push
- [x] Learning doc: `docs/learn/05-stronger-brain.md`

### Phase 4: Ears (talk to Toby) ✅ (built, needs your test)
- [x] Push-to-talk: tap the hotkey = show/hide, **hold** it = talk, release = send; or click the mic in the input
- [x] Live level meter, "Listening… release to send"
- [x] Speech-to-text with Groq Whisper (`whisper-large-v3-turbo`); your words appear in quotes and run like typed text
- [x] Trust: mic only on while held, nothing saved to disk, daily voice limit (30 min), clear messages for no mic / too short / didn't catch that
- [x] Voice input on/off in `/settings`; Esc cancels while listening
- [x] Learning doc: `docs/learn/04-ears.md`
- [ ] You try it: hold the hotkey and say "open spotify"
- Skipped by choice: "Hey Toby" wake word (push-to-talk only)

### Phase 5: Memory (Toby knows *you*) ✅
- [x] "Remember that my project folder is D:\work": facts saved locally (`memory.json`, editable)
- [x] Used automatically ("open my project" just works); "what do you know about me?" / "forget …" (local, no tokens)
- [x] Facts leave the PC only inside an AI request (capped at 1,500 chars); the HUD shows how many are saved
- [x] Learning doc: `docs/learn/06-memory.md`

### Phase 5b: Many tasks at once + mini mode ✅
- [x] Multitasking: send a new request while others are still running ("open notes and write xyz", then "check my calendar"); up to 3 run side by side
- [x] Task roster in the HUD: working / queued / needs you / done / failed, each with its age and answer
- [x] Cancel a task (× in the roster); Allow/Deny prompts from different tasks take turns, never mix
- [x] Mini mode (Ctrl+M): a small always-on-top box with the task list; double-click to expand
- [x] Crash fix: Python's garbage collector now runs only on the main thread (it could free a window on a worker thread and kill the process)
- [ ] Learning doc for multitasking and mini mode

### Phase 5c: Semantic understanding (search by meaning) ✅
- [x] Local embeddings (fastembed, bge-small) + a vector store: private, offline, no extra cost
- [x] Memory and past chats searchable by meaning ("what did I tell you about my exam?")
- [x] App and command matching by meaning ("open the thing I write code in" → VS Code, without AI tokens)
- [x] Toby's own project indexed: ask how Toby works
- [x] Your documents (Documents, Desktop: txt, md, pdf, docx) indexed with `toby index`; the AI can search them
- [x] Related memories and files show up in the Activity log when you ask something
- [x] Learning doc: `docs/learn/07-semantic.md`

### The screen: how the HUD got here
- [x] v1: full-screen dashboard with a spinning reactor and CPU/memory/storage panels
- [x] v2: "night pond" with live cards instead of stat panels (dropped: you preferred the HUD look)
- [x] v3, now: the **control room**, cyan light on black glass: chamfered panels, segmented core ring, usage limits, timers, PC pulse, tokens, task roster, activity log, Approve/Deny, no beetle
- [x] Personal colors: Cyan, Blue, Amber, Mono, or any custom color (saved)
- [x] Six connected pages from header tabs (Ctrl+1…6): Overview, Skills, Approvals, Tasks, Schedule, Usage; overview panels link to their pages
- [x] New data behind them: usage history per day and per model (tokens in/out), every Allow/Deny decision with its wait, the tool and the exact command waiting for approval, when each skill ran
- [x] Motion and type from the reference video: Chakra Petch, Saira and JetBrains Mono bundled (OFL, loaded only for Toby); tab icons; frame brackets; tasks circle the core as labelled markers; click the core for a roll call of Toby's parts; every waiting request gets its own Approve/Deny row that slides away when answered; detail titles decode into place; running task cards carry a moving light
- [ ] Next UI changes: you decide

### Phase 6: Toby the agent (many jobs, steerable)

Toby gets its own connectors and a task engine you can steer while it works. Every
platform is reached directly from your PC, only after you connect it and only with the
access you approved on that platform's own consent page.

Each action has a risk level:

| Level | Examples | What Toby does |
|---|---|---|
| Read | list mail, read calendar, search files | runs on its own |
| Write | create a draft, add an event, make a doc | follows your setting (ask or auto) |
| Sensitive | send mail, post, pay, delete, share | always asks on the Approvals page |

**Phase 6a: task engine v2 + orchestrator**
- [x] Task states: queued, running, waiting for you, paused, done, failed, cancelled
- [x] Each task has a priority, a parent, retries (2, with backoff, never for sensitive writes) and a step log
- [x] A task inbox: cancel, pause, resume or redirect a task while it runs
- [x] Orchestrator: sorts each message into new task(s), steer task N, cancel, pause, status or chat
- [x] "What are you working on?" answered from the task table, no AI call
- [x] Tested on the mail example with fake tools: redirect A, start B and C in parallel

**Phase 6b: desktop agent + tool registry v2**
- [x] One tool schema for desktop and cloud tools: risk level, scopes, can it be undone
- [x] Desktop documents: create and update docs on the Desktop
- [x] VS Code: open a project or jump to a file, line or symbol ("open VS Code at xyz")
- [x] Windows: switch to, minimize, snap, close by name
- [x] Permissions panel (Approvals page): Ask / Auto / Off for every skill; sensitive skills are never Auto
- [x] Clipboard: summarize, translate, fix what you copied

**Phase 6c: connectors + Gmail and Google Calendar**
- [x] Desktop OAuth login with PKCE: the browser opens the platform's consent page, Toby receives the login on a local address
- [x] Tokens kept in Windows Credential Manager (keyring), never in files; the AI never sees them
- [x] Connections page in the HUD (connect / disconnect / what Toby may do) and `toby connect <service>`
- [x] A setup guide per platform for registering your own OAuth app
- [x] Gmail: read, search, draft, send (send always asks)
- [x] Google Calendar: agenda, find free time, add events
- [x] Smart links: Toby opens Gmail, Outlook, Calendar, WhatsApp, Spotify or Maps already filled in; you press Send

**Phase 6d: watch tasks + steering from the HUD**
- [ ] Watch tasks: keep a Desktop summary doc up to date as today's mail arrives
- [ ] Pause, resume and reprioritise by voice and from the Tasks page
- [ ] Learning doc for Phase 6

**Phase 6e: hands on any app**
- [x] Type into any app: find the window, type, and press Enter only after you OK it (built inside B2, PR #65)
- [ ] WhatsApp: "go to Mom and type I'll be late", sent after you OK it
- [x] Tell a running Claude Code session what to do, or start a new one (#36, built inside B5, PR #69)

### Buddy track: a friend, not a pop-up

**The buddy rules.** Toby is quiet by default: about 3 unasked suggestions a day at
most, each with "Not now" and "Never", and one new trick at a time. Anything that watches
you stays off until you turn it on. This follows the research: help is welcome when it is
well timed and rare. It also follows the lesson of Windows Recall: people don't trust a
helper that records them without asking first.

B1 came first because everything after it uses these rules. B2 also needs the typing from 6e,
so that was built together with it. A box is ticked once its pull request is merged.

**B1: Buddy foundation** ✅ (merged, PR #64)
- [x] Quiet by default: never interrupts while you type, play, share your screen or use full screen (#39)
- [x] Nudge budget: about 3 unasked suggestions a day, each with Not now / Never (#40)
- [x] One trick at a time: teaches one new ability when it's useful, at most once a day (#41)
- [x] Personal touch: your name, your preferences, small wins, no nagging (#42)
- [x] "Undo that": takes back documents, window moves, calendar events, clipboard, timers, notes and facts (#43)
- [x] "What did you do today?": a friendly summary and an action log you can export (#44)
- [x] Learning doc: `docs/learn/09-buddy-foundation.md`

**B2: Works where you are** ✅ (merged, PR #65)
- [x] Fix this, anywhere: select text in any app and say what to do with it (#45)
- [x] What's this error?: reads the error on screen, then explains or fixes it (#46)
- [x] Reply in context: knows which chat or mail you're in (#47)

**B3: Has your back** ✅ (merged, PR #63)
- [x] Keep an eye on it: watches what you ask and stays silent until it happens (#48)
- [x] Before you go: at goodnight or shutdown, mentions only what matters (#49)
- [x] Screen-share shield: hides private cards while you share your screen (#50)
- [x] Plan preview: long jobs show their steps first, you approve once (#51)

**B4: Remembers for you** ✅ (merged, PR #68)
- [x] Save my setup: brings back your windows and folders, not browser tabs (#52)
- [x] Gets better quietly: jobs that worked become reusable recipes (#53)
- [x] End-of-day wrap (opt-in): three lines about today and tomorrow (#54)
- [x] Rewind (opt-in): "what was I working on?", from window titles only, kept on this PC (#55)

**B5: Superpowers** ✅ (merged, PR #69 and PR #73)
- [x] Toby runs coding agents (pro mode) (#56)
- [x] Speak automations: "whenever X, do Y" (#57)
- [x] Phone to PC handoff (opt-in): mail yourself a note or link and Toby does it (#58)
- [x] Focus guardian: "focus 45 minutes" (#59)
- [x] Promise catcher (opt-in): notices "I'll send it by Friday" and offers a reminder (#60)
- [x] Meeting prep (opt-in): a small card 10 minutes before a meeting (#61)

**After B4:** each AI request carries only the skills it needs (#71, PR #72) ✅

### Phase V: Toby's voice (now)
A natural male or female voice that runs on your PC.
- [ ] Voice samples: you listen and pick (#75)
- [ ] Natural voice, offline; Windows voice as backup (#76)
- [ ] Pick a voice: male or female, speed (#77)
- [ ] Talk sooner: Toby speaks sentence by sentence instead of waiting for the whole answer (#78)
- [ ] Stop Toby: the talk key silences it (#79)
- [ ] Calm voice for errors and late at night (#80)
- [ ] Don't cut me off: Toby knows when you've finished speaking (#81)
- [ ] "Hey Toby" (opt-in, offline) (#82)
- [ ] Extras: Groq voices, offline speech-to-text (#83)

### Phase C: Toby starts the chat (after the new voice, #76)
Casual chat between work, with a memory you control. Off until you switch it on. Toby never
makes leaving hard, never aims for more chat time, and doesn't just agree with you.
Why: in studies, messages at a [natural break](https://arxiv.org/abs/2601.10253) went down
better than mid-task ones, and [guilt at goodbye](https://arxiv.org/abs/2508.19258) made people want to quit.
- [ ] Chat only at a natural break (#84)
- [ ] Have a reason or stay silent: only the best openers get out, within the daily limit (#85)
- [ ] Easy outs: "not now" ends it at once (#86)
- [ ] Ask before remembering: Yes / No / Never (#87)
- [ ] "What I learned about you" page: see, fix or delete each memory (#88)
- [ ] Off-the-record chat: "just between us" (#89)
- [ ] "Why did you say that?": Toby names the memory it used (#90)
- [ ] Work and personal memory kept apart (#91)
- [ ] Small talk with an opinion, not a yes-man (#92)
- [ ] End-of-day chat (opt-in), picked up next morning (#93)

### Phase H: Handy helpers (now, next to V)
- [ ] Answers from the web, with links (#94)
- [ ] Dictate anywhere: talk, and the words appear at the cursor (#95)
- [ ] Tidy my folders, safely: shows a plan first, can be undone, never deletes (#96)
- [ ] PC settings in plain words, with undo (#97)
- [ ] Clipboard history and snippets (opt-in, skips passwords) (#98)
- [ ] Jobs on whole files: facts from a PDF, convert, sort photos (#99)
- [ ] See my screen: ask about one window you pick, only when you ask (#100)

**Later:** browser actions, meeting notes, plug-in tools.

### Phase 7: More platforms (one issue each)
- [ ] GitHub: issues, PRs, reviews, notifications
- [ ] Slack: read channels, draft and send messages
- [ ] Outlook / Microsoft 365: mail, calendar, OneDrive, Teams
- [ ] Google Drive, Docs and Sheets
- [ ] Zoom: meetings and recordings
- [ ] Notion: pages and databases
- [ ] Spotify: play, queue, playlists
- [ ] Then the rest: Meta (Instagram, Facebook pages), Shopify, Stripe, Philips Hue, health and finance apps

### Phase 8: Proactive Toby
- [x] Alerts in the HUD: battery low, an app hogging memory, disk almost full, offline
- [ ] Offer to act on them ("Chrome uses 4 GB, close it?")
- [ ] Routines: "good morning" = briefing + your apps; custom routines in /settings
- [ ] Reminders at a set time that survive restarts
- [ ] WhatsApp as another way to talk to Toby

### Phase 9: Polish and ship
- [x] The reference fonts bundled (Chakra Petch, Saira, JetBrains Mono)
- [ ] Installer: no Python setup needed; onboarding without a terminal
- [ ] Subtle toggleable sounds, reduced-motion option
- [ ] Performance (HUD under 3% CPU) and accessibility (font size, high contrast)
- [ ] Final docs: user guide + the full learning path in `docs/learn`

## Working on Toby together

Toby is built by an orchestrator and three AI agents working in parallel, each on its own
phase: see [docs/agents](docs/agents/README.md). What Phase 6 teaches is in
[docs/learn/08-toby-the-agent.md](docs/learn/08-toby-the-agent.md), and the Buddy foundation
in [docs/learn/09-buddy-foundation.md](docs/learn/09-buddy-foundation.md).

- The plan lives on the GitHub Project board **Toby roadmap** (To do, In progress,
  Review, Done). Each phase is a milestone and each checkbox above is an issue.
- Pick an issue, assign yourself, and move it to In progress.
- Work on a branch (`feature/<short-name>`), open a pull request into `main`, and ask
  for a review. CI (ruff + tests on Windows) must be green before it merges.
- Never commit keys or tokens: settings and logins stay in `%USERPROFILE%\.toby` and
  Windows Credential Manager.

## Future enhancements

Ideas for after the phases above. Not planned yet; each one gets a scope talk before it is built.

- **Offline brain:** a local model (for example through Ollama) as the last backup, so
  Toby still thinks when the internet is down or the daily token budget is spent.
- **Safer secrets:** keep the AI key in Windows Credential Manager instead of `config.json`.
- **Plug-in skills:** drop a Python file into `%USERPROFILE%\.toby\skills` and Toby picks
  it up, with the same schema checks and Allow/Deny as built-in tools.
- **Phone companion:** send a request to Toby from your phone on the same Wi-Fi.
- **Multi-monitor HUD:** choose which screen the control room and mini mode open on.
- **Updates in place:** `toby update` pulls the latest version and restarts Toby.
