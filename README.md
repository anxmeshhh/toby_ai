# Toby

A JARVIS-style assistant for Windows. You wake it from the terminal, and from then on it
lives on your screen as a full-screen **control room**: a glowing core ring in the middle,
live panels around it, and a task roster that shows everything Toby is doing. Talk to it in
plain English, typed or spoken, and it does things on your PC: opens apps and sites, finds
files, reports battery and memory, controls volume and media, sets timers, takes notes,
remembers things about you, searches your documents by meaning, locks or shuts down the
machine. It answers in text and speaks with a natural
voice that runs on your PC.

The terminal is only for starting and stopping Toby. Everything else happens on screen:
**tap Ctrl+Space** to show or hide Toby, **hold it** to talk (a tap or **Esc** also stops it
talking), **Esc** hides it, and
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

- **Version 0.4.0**, 1692 automated tests. The pre-commit guard was removed because it made every commit
  slow: each task runs the tests for what it changed, and the full set runs before each pull request
  is ready and again before each merge.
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
  Then came **V** (a natural voice), **H** (handy helpers) and **C** (Toby starts the chat).
  Newest: **6d** (see what Toby does, and change it halfway) and **6e** (work in any app).
- **Next:** six new phases: **U** the new look, **M** mini buddy, **P** parallel work you can see,
  **W** watch Toby work, **T** Toby talks first, **R** a real voice. Then Phase 7 more platforms → the "Later" items.
- **Two quick fixes for you:** run `pip install -e .` once to get the natural voice (the robotic one was the old
  Windows voice, used as a backup), and set **Chat** to "sometimes" in `/settings` if you want Toby to start a chat.
- **Waiting on you:** accepting Groq's terms for its Orpheus voice, so its samples can be made
  (V1, #75), and trying the new skills by hand. Everything new has only been tested with
  stand-ins, never with a real microphone, real windows, mail or Claude Code sessions. Also `toby index` and `toby eval`.

### What's new

- **Toby works in your other apps.** "Message Mom on WhatsApp that I'll be late" finds the chat,
  shows you the exact name and text, and sends only after your yes. "Click File > Save as in notepad"
  presses the app's own buttons.
- **You stay in control.** While Toby types or clicks, the bar shows "Toby is driving". **Esc** or STOP
  ends it at once. Toby holds still while you use the mouse or keyboard, and leaves logins to you.
- **You can trust "done".** Toby looks again after it makes a document, a mail or an event, and
  the task says CHECKED or NOT CONFIRMED.
- **Change your mind halfway:** "also CC Sam", "actually skip the PDF", "undo that step".
- **Off until you ask:** living summaries (a document Toby keeps up to date) and **Show me once**
  in `/settings` (you do it once, Toby repeats the clicks).
- **A natural voice (Kokoro), on your PC.** Run `pip install -e .` once after updating. The voice
  is a 124 MB download at the first start; until it's there, Toby uses the Windows voice. Pick
  another voice and hear it in `/settings`.
- **Handy helpers:** answers from the web with links, tidy a folder, change PC settings in plain
  words, convert files, ask about one window. **Off until you turn them on:** dictation in any app
  (hold **Ctrl+Alt+D**) and clipboard history ("Copied text" in `/settings`).
- **Toby can start a chat, but only if you want it to.** "Chat" in `/settings` is **Off** at first.
  Saying "let's chat" always works, and "back to work" ends it at once.
- **The MEMORY page (Ctrl+9)** shows what Toby learned about you, and when. Fix it, delete it, or
  mark it as work or personal.
- **The AI now asks before it saves a fact about you.** "Remember that …" still works right away.

## Install

Needs Windows 10/11 and Python 3.10+.

```powershell
cd toby_ai
pip install -e .        # puts the `toby` command on your PATH
toby start              # the first time, a short guided setup runs first
```

`-e` (editable) means the command runs straight from this folder. Code changes take
effect the next time Toby starts, so after pulling changes run `toby stop` and `toby start`.

After an update that adds packages, run `pip install -e .` again.

The first start downloads two models, once: the voice (124 MB) and a small one for search by
meaning (~70 MB). After that both work offline; Toby's answers still need the internet.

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
- `what's the latest version of Python?` · `what's the total in invoice.pdf?`
- `tidy my downloads` (shows the plan first) · `turn on dark mode` · `convert photo.png to jpg`
- `let's chat` · `just between us` · `why did you say that?`
- `message Mom on WhatsApp that I'll be late` (asks first) · `click File > Save as in notepad`
- `keep a doc updated with my Downloads folder` · `do the report one again`
- `find me a flight, give up after 10 minutes` · `also CC Sam` · `pause everything`
- `turn on rewind`, later `what PDF did I have open yesterday at 4?` · `wipe rewind`

**Several things at once:** send a new request while others are still running. Up to 3 run
side by side; the rest wait their turn in the task roster.

### Chatting with Toby

- **A chat can't do anything on your PC.** Ask for something to be done and it becomes a normal
  request.
- **"Not now", "having lunch" or "back to work"** ends it at once, with no guilt. If Toby started
  the chat, it won't start another one that day.
- **Toby asks first:** "Shall I remember that?" Yes, No or Never.
- **"Just between us"** goes off the record until you say "back on the record": nothing is saved on
  your PC, no memories are used and no jobs are done. Your words still go to Groq for an answer.
- **Work and personal stay apart:** a normal request gets your work memories, a chat your personal
  ones. Toby guesses which is which from English words; the BOX button on the MEMORY page corrects it.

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

**Off until you switch it on:** end-of-day wrap, end-of-day chat, Toby starting a chat, Rewind,
meeting prep, promise catcher, phone handoff, dictation, clipboard history, "Hey Jarvis", offline
speech-to-text and coding agents (pro mode). You'll find them in `/settings`.

**What it can't do yet**
- Toby can't mute Windows' own notifications: Windows has no official way to do that. During a
  focus session it holds back its own messages.
- Hands-free listens for "Hey Jarvis": there is no ready-made "Hey Toby" yet.
- The natural voice and offline speech-to-text know English only.
- Text size, pointer size and night light can't be changed by Toby; it opens the right Settings page.
- Deleting a memory doesn't remove the same words from the older activity log.
- Phone handoff takes text and links that you mail yourself, not voice notes.
- Rewind keeps only the app for Chrome and Edge, not the page, unless you turn on page names.
- Screen sharing is noticed for Teams, Zoom (not yet checked live) and Chrome, Edge or Brave,
  with English window names. **Sharing your screen in Discord is not noticed**, so Toby may
  still show private things there. While you share, the shield covers the control room, but
  not the small question bar: what you ask there can still be seen.
- An app that doesn't share its buttons and boxes with Windows can't be clicked or checked. Typing
  there still works.
- Toby knows risky buttons (Send, Delete, Pay) and CAPTCHA pages by English words. If you set
  clicking to Auto, a risky button in another language could be pressed without asking.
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

**Pages:** the tabs in the header (or **Ctrl+1 … Ctrl+9**) switch between nine pages. Panel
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
| Memory | what Toby learned about you: when, what you said, work or personal, Fix and Delete; and the earlier conversations it can recall, with Delete and Forget all |

**Your colors:** pick Cyan, Blue, Amber or Mono at the top, or **Custom** for any color.
Your choice is saved.

**Mini mode (Ctrl+M):** a small always-on-top box in the corner, so you can watch work happen
while you use other apps. Hover it for the task list, with PAUSE and STOP on each task. Click the
beetle to go back to full screen.

Prefer the small floating bar? `/settings` → Main screen.

| Command | What it does |
| --- | --- |
| `/help` | list commands |
| `/hud` | open the control room |
| `/mute`, `/unmute` | voice off or on |
| `/clear` | forget the conversation |
| `/usage` | AI tokens used today |
| `/status` | battery, CPU, memory |
| `/settings` | name, voice, speed, model, token budget, hotkey, main screen, voice input, suggestions per day, chat, and everything that is off until you turn it on |
| `/hide` or Esc | hide Toby (Ctrl+Space brings it back) |
| `/quit` | put Toby to sleep |

## Safety and privacy

- Shutdown, restart, sleep, sign out, running PowerShell, and opening `.exe`/script
  files always ask first (Enter or Approve = yes, Esc or Deny = no).
- Sending a message, and buttons like Send, Delete or Pay, always ask too. You see exactly who, what
  and how much. If you change the task, your earlier yes no longer counts.
- Toby never types into a password box. At a login, a CAPTCHA or a code, it's your turn.
- Closing an app is graceful: it gets the chance to ask you to save.
- System processes (explorer, csrss, ...) are never closed.
- The daily AI token budget (150K, under Groq's free 200K/day) is enforced. Past it,
  local commands still work.
- The mic is only on while you hold a talk key, or after you click the mic until you've finished.
  Only if you turn on **"Hey Jarvis"** does it stay open; that listening happens on your PC. Audio
  is never saved to disk; there is a daily voice limit (30 min).
- What you say goes to Groq to be turned into text, unless you turn on offline speech-to-text.
- Memory, past chats and the document index stay on your PC. Only the few snippets
  relevant to a request go to the AI, inside that request.
- The action log stays on your PC too (`actions.json`, the last 1,000 actions). To pick a
  good moment, Toby checks window names and how long ago you last used the keyboard or mouse,
  never what you type; none of that is saved or sent.
- Only if you turn on **Rewind** does Toby save which app and window you were in. That stays on
  your PC, encrypted, for 7 days, and `wipe rewind` erases it.
- Only if you turn on **clipboard history** does Toby keep what you copy: on your PC, encrypted, for
  a week. It skips password managers and text that looks like a password, but that check is a guess.
- The helpers send Groq only what they need: your web question, the parts of a file that fit your
  question, up to 5 matching copies, or a picture of one window after your yes each time.
- Only if you turn on the **promise catcher** do mails you wrote that sound like a promise go to
  Groq, to read the promise and its date.
- A **living summary** sends what's in its folder, page or mail search to Groq, every 3 hours unless
  you choose otherwise. There are none until you ask for one.
- Only if you turn on **Show me once**, and only between SHOW ME and STOP, does Toby note the names of
  the buttons you click. Never what you type, and no pictures.
- Jobs you asked for are kept on your PC (`tasks.json`, the last 200) so you can run one again: your
  request, not the answer.
- Text found in tool results (web pages, files) is passed to the AI as data, never as
  instructions.

## Where things live

| Path | What |
| --- | --- |
| `toby/cli.py` | the `toby` command |
| `toby/supervisor.py` | keeps Toby alive: restarts it if it crashes |
| `toby/overlay.py` | the on-screen app: the small bar, hotkey, hold-to-talk, Allow/Deny |
| `toby/hud.py` | the control room (main screen), its header and tabs, and mini mode |
| `toby/hud_pages.py` | the other pages: Skills, Approvals, Tasks, Schedule, Usage, Connections, Log, Memory |
| `toby/tasks.py` | several requests at once: queue, running, cancel |
| `toby/buddy.py` | when Toby may speak up, suggestions, undo and the action log |
| `toby/setups.py`, `toby/recipes.py`, `toby/wrap.py`, `toby/rewind.py` | saved window setups, learned jobs, end-of-day wrap, Rewind |
| `toby/automations.py`, `toby/focus.py`, `toby/coding.py` | "whenever X, do Y", focus sessions, Claude Code |
| `toby/meetings.py`, `toby/promises.py`, `toby/handoff.py`, `toby/reminders.py` | meeting prep, promise catcher, phone handoff, saved reminders |
| `toby/steps.py`, `toby/verify.py`, `toby/details.py`, `toby/limits.py` | how each step ended, the second look, the exact details in a question, limits per task |
| `toby/living.py`, `toby/history.py`, `toby/away.py` | living summaries, "do that again", while you were away |
| `toby/driving.py`, `toby/uia.py` | whose turn it is on the keyboard, STOP; reading and pressing an app's buttons |
| `toby/apps/`, `toby/showme.py` | messengers by name and ready-made recipes; show me once |
| `toby/chat.py` | casual chat: when Toby may start one, easy outs, off the record, "why did you say that?" |
| `toby/web.py`, `toby/tidy.py`, `toby/pc_settings.py`, `toby/filework.py`, `toby/looking.py` | web answers, tidy a folder, PC settings, jobs on whole files, one window's picture |
| `toby/dictate.py`, `toby/clips.py` | dictate anywhere, clipboard history and snippets |
| `toby/core.py` | the assistant: local commands, tools, asking before risky ones |
| `toby/brain.py` | Groq AI, the tool-calling loop, backup models |
| `toby/tools.py` | what Toby can do on the PC |
| `toby/ears.py` | recording and speech-to-text (Groq Whisper) |
| `toby/turn.py`, `toby/wake.py`, `toby/moonshine.py` | end of a sentence, "Hey Jarvis", offline speech-to-text |
| `toby/voice.py` | speaking, on a background thread, with the Windows voice (SAPI) as backup |
| `toby/kokoro.py`, `toby/orpheus.py` | the natural voice on your PC, and Groq's expressive one |
| `toby/memory.py` | facts about you and past chats, work and personal apart |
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
(today's suggestions), `chat.json` (when Toby last started a chat), `voice/` (voice models), `setups.json`, `recipes.json`, `automations.json`, `rewind/` (encrypted), `tasks.json` (past jobs), `living.json` (living summaries),
`notes.md`, `toby.log`.

## Roadmap

Each phase goes like this: agree on the scope → build → test (automated tests, plus
you trying it) → write `docs/learn/NN-*.md` → commit and push → you check it →
next phase. Boxes are ticked as work lands.

### At a glance

9 phases, a Buddy track and phases V, C and H: 1 to 6, the Buddy track, C and H are done, V waits only for the Groq samples, phases U, M, P, W, T and R come next, then 7 to 9, then the future enhancements. The codes (V4, E2) are in the issue titles. This tree is updated with every pull request.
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
│   └── Screen   Control room HUD  9 pages, fonts, motion
│
└── ⏳ TO DO
    │
    ├── Phase 6  TOBY THE AGENT                      ✅ all of it is merged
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
    │   ├── 6d  Watch and steer                          ✅ merged, PR #131 (alpha), PR #130 (beta)
    │   │   ├── ✅ D1 Living summaries (5 tasks)                     #16
    │   │   ├── ✅ D2 Steer better (5 tasks)                         #17
    │   │   ├── ✅ D3 Progress you can trust (3 tasks)               #112
    │   │   ├── ✅ D4 Change your mind mid-task (6 tasks)            #113
    │   │   ├── ✅ D5 Check the result (4 tasks)                     #114
    │   │   ├── ✅ D6 While you were away (3 tasks)                  #115
    │   │   ├── ✅ D7 Ask by risk, exact details (4 tasks)           #116
    │   │   ├── ✅ D8 Learning docs: lessons 13 and 14 (4 tasks)     #18
    │   │   ├── ✅ D9 Do that again (3 tasks)                        #117
    │   │   └── ✅ D10 Limits per task (3 tasks)                     #118
    │   └── 6e  Hands on any app                         ✅ merged, PR #133 (gamma), PR #129, #132 (theta)
    │       ├── ✅ Type into any app; Enter only after you OK it     #34 (B2)
    │       ├── ✅ Tell a running Claude Code session what to do     #36 (B5)
    │       ├── ✅ E1 WhatsApp by name (3 tasks)                     #35
    │       ├── ✅ E2 Use the app's own buttons (3 tasks)            #119
    │       ├── ✅ E3 Check before and after (4 tasks)               #120
    │       ├── ✅ E4 "Your turn" handoff (4 tasks)                  #121
    │       ├── ✅ E5 Kill switch (3 tasks)                          #122
    │       ├── ✅ E6 App recipes (2 tasks)                          #123
    │       ├── ✅ E7 More messengers (3 tasks)                      #124
    │       ├── ✅ E8 Show me once (opt-in) (3 tasks)                #125
    │       ├── ✅ E9 Show me first (2 tasks)                        #126
    │       └── ✅ E10 Undo app actions (3 tasks)                    #127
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
    ├── Phase V  TOBY'S VOICE                        ✅ merged, PR #104 (beta); V1 waits for you
    │   ├── ⬜ V1 Voice samples: you listen and pick (3 of 4 tasks)         #75
    │   ├── ✅ V2 Natural voice, offline; Windows voice as backup (6 tasks) #76
    │   ├── ✅ V3 Pick a voice: male or female, speed (3 tasks)             #77
    │   ├── ✅ V4 Talk sooner: sentence by sentence (3 tasks)               #78
    │   ├── ✅ V5 Stop Toby: the talk key silences it (4 tasks)             #79
    │   ├── ✅ V6 Calm voice for errors and late at night (2 tasks)         #80
    │   ├── ✅ V7 Don't cut me off (3 tasks)                                #81
    │   ├── ✅ V8 "Hey Jarvis" (opt-in, offline) (3 tasks)                  #82
    │   └── ✅ V9 Extras: Groq voices, offline speech-to-text (2 tasks)     #83
    │
    ├── Phase C  TOBY STARTS THE CHAT                ✅ merged, PR #105 (alpha), off by default
    │   ├── ✅ C1 Chat only at a natural break (6 tasks)                    #84
    │   ├── ✅ C2 Have a reason or stay silent (3 tasks)                    #85
    │   ├── ✅ C3 Easy outs: "not now" ends it at once (2 tasks)            #86
    │   ├── ✅ C4 Ask before remembering: Yes / No / Never (3 tasks)        #87
    │   ├── ✅ C5 "What I learned about you" page (4 tasks)                 #88
    │   ├── ✅ C6 Off the record: "just between us" (2 tasks)               #89
    │   ├── ✅ C7 "Why did you say that?" (3 tasks)                         #90
    │   ├── ✅ C8 Work and personal memory kept apart (3 tasks)             #91
    │   ├── ✅ C9 Small talk with an opinion (3 tasks)                      #92
    │   └── ✅ C10 End-of-day chat (opt-in) (2 tasks)                       #93
    │
    ├── Phase H  HANDY HELPERS                       ✅ merged, PR #103 (gamma)
    │   ├── ✅ H1 Answers from the web, with links (6 tasks)                #94
    │   ├── ✅ H2 Dictate anywhere (opt-in) (6 tasks)                       #95
    │   ├── ✅ H3 Tidy my folders, safely (6 tasks)                         #96
    │   ├── ✅ H4 PC settings in plain words, with undo (5 tasks)           #97
    │   ├── ✅ H5 Clipboard history (opt-in) and snippets (6 tasks)         #98
    │   ├── ✅ H6 Jobs on whole files: PDF, convert, photos (6 tasks)       #99
    │   └── ✅ H7 See my screen: one window you pick (3 tasks)              #100
    │
    ├── Phase U  THE NEW LOOK                        ⬜ next (alpha, beta)
    │   ├── ⬜ U0 A clickable mockup, for your OK first          #135 alpha
    │   ├── ⬜ U1 One theme file for every window                #136 alpha
    │   ├── ⬜ U2 A calm header: one clean row                   #137 beta
    │   ├── ⬜ U3 Dynamic layout: cards that fit the moment      #138 beta
    │   └── ⬜ U4 4 pages instead of 9, plus Ctrl+K search       #139 alpha
    │
    ├── Phase M  MINI BUDDY                          ⬜ next (gamma)
    │   ├── ⬜ M1 Small new moves: blink, doze, happy, worried   #140 gamma
    │   ├── ⬜ M2 A tiny info strip under the buddy              #141 gamma
    │   └── ⬜ M3 Hover for details, click to open               #142 gamma
    │
    ├── Phase P  PARALLEL WORK YOU CAN SEE           ⬜ next (alpha)
    │   ├── ⬜ P1 Every running task as a live card              #143 alpha
    │   ├── ⬜ P2 A task stack in the mini buddy                 #144 alpha
    │   └── ⬜ P3 Pause or stop any task from either window      #145 alpha
    │
    ├── Phase W  WATCH TOBY WORK                     ⬜ next (gamma)
    │   ├── ⬜ W1 Natural letter-by-letter typing                #146 gamma
    │   ├── ⬜ W2 The bar shows app, contact and exact words     #147 gamma
    │   └── ⬜ W3 Read it back before sending                    #148 gamma
    │
    ├── Phase T  TOBY TALKS FIRST                    ⬜ next (theta)
    │   ├── ⬜ T1 Tune the chats Toby already starts             #149 theta
    │   ├── ⬜ T2 A check-in after a long task                   #150 theta
    │   ├── ⬜ T3 Follow up on what you told Toby                #151 theta
    │   └── ⬜ T4 Small talk at natural breaks, else quiet       #152 theta
    │
    ├── Phase R  A REAL VOICE                        ⬜ next (beta)
    │   ├── ⬜ R1 Notice when the natural voice is missing       #153 beta
    │   ├── ⬜ R2 Better pauses and emphasis                     #154 beta
    │   ├── ⬜ R3 Mix two voices into your own sound             #155 beta
    │   └── ⬜ R4 A custom-trained voice (you choose how)        #156 beta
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
    │   └── ⬜ Offer fixes: "Chrome uses 4 GB, close it?"
    │
    ├── Phase 9  POLISH AND SHIP
    │   ├── ✅ Fonts bundled
    │   ├── ⬜ Sounds, reduced motion
    │   ├── ⬜ Speed + accessibility
    │   └── ⬜ Final user guide
    │
    └── FUTURE ENHANCEMENTS                          ⬜ ideas, no issues yet
        ├── ⬜ 1 Morning briefing: meetings, important mail, weather
        ├── ⬜ 2 Reminders that survive restarts
        ├── ⬜ 3 Talk to Toby from your phone: WhatsApp or Telegram to the PC
        ├── ⬜ 4 Routines: "work mode" opens apps, focus, music
        ├── ⬜ 5 Spots repeated work and offers to do it
        ├── ⬜ 6 Meeting helper: live notes and a to-do list
        ├── ⬜ 7 "What's this?" hotkey: explains what's on screen
        ├── ⬜ 8 Safety shield: ignores tricks hidden in web pages or emails
        └── ⬜ 9 Installer and auto-update

Later: browser actions · plug-in tools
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

V Toby's voice ✅ ──► C Toby starts the chat ✅ ──► 6e Hands on any app ✅ ──► 6d Watch & steer ✅ ──► next round ──► 7 ──► Later
H Handy helpers ✅

The next round:

U0 Mockup, your OK ──► U1 Theme ──► U2-U4, M, P, W2-W3 side by side
T, R1-R3 and W1 don't wait for the new look · R4 waits for your choice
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
- The wake word came later, as an option: "Hey Jarvis" (V8)

### Phase 5: Memory (Toby knows *you*) ✅
- [x] "Remember that my project folder is D:\work": facts saved locally (`memory.json`, editable)
- [x] Used automatically ("open my project" just works); "what do you know about me?" / "forget …" (local, no tokens)
- [x] Facts leave the PC only inside an AI request (capped at 1,500 chars); the HUD shows how many are saved
- [x] Learning doc: `docs/learn/06-memory.md`

### Phase 5b: Many tasks at once + mini mode ✅
- [x] Multitasking: send a new request while others are still running ("open notes and write xyz", then "check my calendar"); up to 3 run side by side
- [x] Task roster in the HUD: working / queued / needs you / done / failed, each with its age and answer
- [x] Cancel a task (× in the roster); Allow/Deny prompts from different tasks take turns, never mix
- [x] Mini mode (Ctrl+M): a small always-on-top box with the task list; click the beetle to expand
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

### Phase 6: Toby the agent (many jobs, steerable) ✅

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

**Phases 6d and 6e on screen.** Every feature shows in the UI: steps on the Tasks page, a
"Toby is driving" sign with STOP in the bar, a while-you-were-away card and recipes on the Skills
page. A new look for all of it is planned as Phase U.
The research behind them: [UFO2](https://arxiv.org/abs/2504.14603) (use an app's own buttons),
[InterruptBench](https://arxiv.org/abs/2604.00892) (AI agents struggle when you change your mind
mid-task) and [human supervision of computer use](https://learn.microsoft.com/microsoft-copilot-studio/human-supervision-computer-use)
(the agent pauses, asks a person, then goes on). Toby's own rule goes further: you do the logins and
CAPTCHAs, and you and Toby never act at the same time.

**Phase 6d: watch and steer** ✅
- [x] D1: Living summaries: keep a Desktop doc up to date (mail, a folder, a page) (5 tasks, #16, PR #130)
- [x] D2: Steer better: reorder tasks, "do X first", pause everything (5 tasks, #17, PR #131)
- [x] D3: Progress you can trust: every step shown as done, failed or now (3 tasks, #112, PR #130)
- [x] D4: Change your mind mid-task: "also CC Sam", "skip the PDF", "undo that step" (6 tasks, #113, PR #131)
- [x] D5: Check the result: make sure it really happened (4 tasks, #114, PR #130)
- [x] D6: While you were away: a card with what got done (3 tasks, #115, PR #130)
- [x] D7: Ask by risk, exact details: shows who, what and how much before anything that can't be undone (4 tasks, #116, PR #130)
- [x] D8: Learning docs: [13 Watch and steer](docs/learn/13-watch-and-steer.md) and
  [14 Hands on any app](docs/learn/14-hands-on-any-app.md) (4 tasks, #18)
- [x] D9: Do that again: run a past task again, changed if you like (3 tasks, #117, PR #130)
- [x] D10: Limits per task: time and AI usage, "give up after 10 minutes" (3 tasks, #118, PR #130)

**Phase 6e: hands on any app** ✅
- [x] Type into any app: find the window, type, and press Enter only after you OK it (#34, built inside B2, PR #65)
- [x] Tell a running Claude Code session what to do, or start a new one (#36, built inside B5, PR #69)
- [x] E1: WhatsApp by name: "go to Mom and type I'll be late", sent after you OK it (3 tasks, #35, PR #129)
- [x] E2: Use the app's own buttons: "File > Save As", without screenshots (3 tasks, #119, PR #133)
- [x] E3: Check before and after: right app, right chat, right box; then: did it really send? (4 tasks, #120, PR #133)
- [x] E4: "Your turn" handoff: at logins, CAPTCHAs or doubt, you take over (4 tasks, #121, PR #133)
- [x] E5: Kill switch: Esc stops typing, clicking and sending at once (3 tasks, #122, PR #133)
- [x] E6: App recipes: proven paths per app (2 tasks, #123, PR #129)
- [x] E7: More messengers: Telegram, Teams, Discord, Signal (3 tasks, #124, PR #129)
- [x] E8: Show me once: you do it once, Toby saves the steps (opt-in) (3 tasks, #125, PR #132)
- [x] E9: Show me first: outlines the button before using it (2 tasks, #126, PR #132)
- [x] E10: Undo app actions: where the app allows it (3 tasks, #127, PR #133)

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

### Phase V: Toby's voice ✅ (merged, PR #104)
A natural male or female voice that runs on your PC. V1 stays open: the Groq samples need the
account owner to accept the terms of its Orpheus voice.
- [ ] V1: Voice samples: you listen and pick (3 of 4 tasks, #75)
- [x] V2: Natural voice, offline; Windows voice as backup (6 tasks, #76)
- [x] V3: Pick a voice: male or female, speed (3 tasks, #77)
- [x] V4: Talk sooner: sentence by sentence (3 tasks, #78)
- [x] V5: Stop Toby: the talk key silences it (4 tasks, #79)
- [x] V6: Calm voice for errors and late at night (2 tasks, #80)
- [x] V7: Don't cut me off (3 tasks, #81)
- [x] V8: "Hey Jarvis" (opt-in, offline) (3 tasks, #82)
- [x] V9: Extras: Groq voices, offline speech-to-text (2 tasks, #83)
- [x] Learning doc: [docs/learn/10-toby-s-voice.md](docs/learn/10-toby-s-voice.md)

### Phase C: Toby starts the chat ✅ (merged, PR #105)
Casual chat between work, with a memory you control. Toby starting one is off until you switch it on. Toby never
makes leaving hard, never aims for more chat time, and doesn't just agree with you.
Why: in studies, messages at a [natural break](https://arxiv.org/abs/2601.10253) went down
better than mid-task ones, and [guilt at goodbye](https://arxiv.org/abs/2508.19258) made people want to quit.
- [x] C1: Chat only at a natural break (6 tasks, #84)
- [x] C2: Have a reason or stay silent (3 tasks, #85)
- [x] C3: Easy outs: "not now" ends it at once (2 tasks, #86)
- [x] C4: Ask before remembering: Yes / No / Never (3 tasks, #87)
- [x] C5: "What I learned about you" page (4 tasks, #88)
- [x] C6: Off the record: "just between us" (2 tasks, #89)
- [x] C7: "Why did you say that?" (3 tasks, #90)
- [x] C8: Work and personal memory kept apart (3 tasks, #91)
- [x] C9: Small talk with an opinion (3 tasks, #92)
- [x] C10: End-of-day chat (opt-in) (2 tasks, #93)
- [x] Learning doc: [docs/learn/12-toby-starts-the-chat.md](docs/learn/12-toby-starts-the-chat.md)

### Phase H: Handy helpers ✅ (merged, PR #103)
- [x] H1: Answers from the web, with links (6 tasks, #94)
- [x] H2: Dictate anywhere (opt-in) (6 tasks, #95)
- [x] H3: Tidy my folders, safely (6 tasks, #96)
- [x] H4: PC settings in plain words, with undo (5 tasks, #97)
- [x] H5: Clipboard history (opt-in) and snippets (6 tasks, #98)
- [x] H6: Jobs on whole files: PDF, convert, photos (6 tasks, #99)
- [x] H7: See my screen: one window you pick (3 tasks, #100)
- [x] Learning doc: [docs/learn/11-handy-helpers.md](docs/learn/11-handy-helpers.md)

**Later:** browser actions, plug-in tools.

### Next: phases U, M, P, W, T and R
This is the next work, before Phase 7. The mockup (U0) comes first, and no screen code starts until you
approve it. Then the theme (U1), which everyone builds on, then the rest side by side. T, R1 to R3 and W1
don't need the new look, so they don't wait for it.

**Phase U: The new look** ⬜ (alpha, beta)  
One calm look for every window. No code before you OK the mockup (U0).
- [ ] U0: A clickable mockup, for your OK first (#135, alpha)
- [ ] U1: One theme file for every window (#136, alpha)
- [ ] U2: A calm header: one clean row (#137, beta)
- [ ] U3: Dynamic layout: cards that fit the moment (#138, beta)
- [ ] U4: 4 pages instead of 9, plus Ctrl+K search (#139, alpha)

**Phase M: Mini buddy** ⬜ (gamma)  
The beetle gets livelier and tells you more.
- [ ] M1: Small new moves: blink, doze, happy, worried (#140, gamma)
- [ ] M2: A tiny info strip under the buddy (#141, gamma)
- [ ] M3: Hover for details, click to open (#142, gamma)

**Phase P: Parallel work you can see** ⬜ (alpha)  
Several tasks at once, each one in view.
- [ ] P1: Every running task as a live card (#143, alpha)
- [ ] P2: A task stack in the mini buddy (#144, alpha)
- [ ] P3: Pause or stop any task from either window (#145, alpha)

**Phase W: Watch Toby work** ⬜ (gamma)  
You see what Toby types, before it is sent.
- [ ] W1: Natural letter-by-letter typing (#146, gamma)
- [ ] W2: The bar shows app, contact and exact words (#147, gamma)
- [ ] W3: Read it back before sending (#148, gamma)

**Phase T: Toby talks first** ⬜ (theta)  
Builds on Phase C, with the same easy outs.
- [ ] T1: Tune the chats Toby already starts (#149, theta)
- [ ] T2: A check-in after a long task (#150, theta)
- [ ] T3: Follow up on what you told Toby (#151, theta)
- [ ] T4: Small talk at natural breaks, else quiet (#152, theta)

**Phase R: A real voice** ⬜ (beta)  
Builds on Phase V. R4 waits for your choice of how to make the voice.
- [ ] R1: Notice when the natural voice is missing (#153, beta)
- [ ] R2: Better pauses and emphasis (#154, beta)
- [ ] R3: Mix two voices into your own sound (#155, beta)
- [ ] R4: A custom-trained voice (you choose how) (#156, beta)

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

The morning briefing, routines, reminders and talking to Toby from your phone are now under
[Future enhancements](#future-enhancements).

### Phase 9: Polish and ship
- [x] The reference fonts bundled (Chakra Petch, Saira, JetBrains Mono)
- [ ] Subtle toggleable sounds, reduced-motion option
- [ ] Performance (HUD under 3% CPU) and accessibility (font size, high contrast)
- [ ] Final docs: user guide + the full learning path in `docs/learn`

## Working on Toby together

Toby is built by an orchestrator and three AI agents working in parallel, each on its own
phase: see [docs/agents](docs/agents/README.md). What Phase 6 teaches is in
[docs/learn/08-toby-the-agent.md](docs/learn/08-toby-the-agent.md), and the Buddy foundation
in [docs/learn/09-buddy-foundation.md](docs/learn/09-buddy-foundation.md). The newest lessons:
[10 Toby's voice](docs/learn/10-toby-s-voice.md), [11 Handy helpers](docs/learn/11-handy-helpers.md),
[12 Toby starts the chat](docs/learn/12-toby-starts-the-chat.md),
[13 Watch and steer](docs/learn/13-watch-and-steer.md)
and [14 Hands on any app](docs/learn/14-hands-on-any-app.md).

- The plan lives on the GitHub Project board **Toby roadmap** (To do, In progress,
  Review, Done). Each phase is a milestone and each checkbox above is an issue.
- Pick an issue, assign yourself, and move it to In progress.
- Work on a branch (`feature/<short-name>`), open a pull request into `main`, and ask
  for a review. Ruff and all tests must be green before it merges.
- Never commit keys or tokens: settings and logins stay in `%USERPROFILE%\.toby` and
  Windows Credential Manager.

## Future enhancements

Ideas for after the phases above. They have no issues yet; each one gets a scope talk before it is built.

- [ ] 1: **Morning briefing:** your meetings, important mail and the weather, when you say "good morning".
- [ ] 2: **Reminders that survive restarts:** today a timer ends when Toby stops.
- [ ] 3: **Talk to Toby from your phone:** send it a request on WhatsApp or Telegram, and the PC does it.
- [ ] 4: **Routines:** "work mode" opens your apps, starts focus and plays music. You make your own in `/settings`.
- [ ] 5: **Spots repeated work:** notices what you do again and again, and offers to do it.
- [ ] 6: **Meeting helper:** live notes during a meeting, and a to-do list after it.
- [ ] 7: **"What's this?" hotkey:** explains what is on your screen.
- [ ] 8: **Safety shield:** ignores tricks hidden in web pages or emails. Builds on the prompt-injection
  safety from Phase 3.
- [ ] 9: **Installer and auto-update:** no Python setup, onboarding without a terminal, and Toby updates itself.

Other ideas:

- **Offline brain:** a local model (for example through Ollama) as the last backup, so
  Toby still thinks when the internet is down or the daily token budget is spent.
- **Safer secrets:** keep the AI key in Windows Credential Manager instead of `config.json`.
- **Plug-in skills:** drop a Python file into `%USERPROFILE%\.toby\skills` and Toby picks
  it up, with the same schema checks and Allow/Deny as built-in tools.
- **Multi-monitor HUD:** choose which screen the control room and mini mode open on.
