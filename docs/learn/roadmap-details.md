# Roadmap in detail

What each phase contains. **What is done and what comes next is in the tree in the [README](../../README.md#roadmap)**;
the boxes here can be behind it.

Each phase goes like this: agree on the scope → build → test (automated tests, plus
you trying it) → write `docs/learn/NN-*.md` → commit and push → you check it →
next phase. Boxes are ticked as work lands.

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
T, R1-R3 and W1 don't wait for the new look · R4 is paused
```
Every platform in Phase 7 uses the safe login from 6c, so 6c comes first.

## Phase 1: Foundation ✅
- [x] `toby start / stop / status / setup / autostart`, only one copy running at a time
- [x] Groq brain (gpt-oss-120b) with tool calling, history rollback, rate-limit retry
- [x] 11 PC tools: apps, web, files, system status, media, power, PowerShell, timers, notes
- [x] Built-in Windows voice + text replies
- [x] Daily token budget; Allow/Deny before risky actions
- [x] Learning doc: `docs/learn/01-foundation.md`

## Phase 2: On screen (built, being tested)
- [x] Floating always-on-top bar, launched detached so the terminal is free
- [x] Pixel beetle mascot with moods: idle, thinking, working, talking, happy, error, sleeping
- [x] Ctrl+Space show/hide, drag to move, right-click menu, Windows 11 rounded corners
- [x] Calmer welcome screen: greeting, live status line, rotating examples, suggestion chips, trust footer
- [x] Guided first-run onboarding in the terminal: welcome, name, AI key (checked live), voice (with a test), startup, summary
- [x] Self-review fixes: choose the hotkey in /settings, live re-register with fallback if taken; bar never restores onto an unplugged monitor; greetings answered without the AI
- [x] Learning doc: `docs/learn/02-on-screen.md`
- [ ] You try it: typing, actions, Allow/Deny, hotkey, start/stop
- [ ] Fix whatever that turns up

## Phase 3: Solid base ✅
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

## Phase 4: Ears (talk to Toby) ✅ (built, needs your test)
- [x] Push-to-talk: tap the hotkey = show/hide, **hold** it = talk, release = send; or click the mic in the input
- [x] Live level meter, "Listening… release to send"
- [x] Speech-to-text with Groq Whisper (`whisper-large-v3-turbo`); your words appear in quotes and run like typed text
- [x] Trust: mic only on while held, nothing saved to disk, daily voice limit (30 min), clear messages for no mic / too short / didn't catch that
- [x] Voice input on/off in `/settings`; Esc cancels while listening
- [x] Learning doc: `docs/learn/04-ears.md`
- [ ] You try it: hold the hotkey and say "open spotify"
- The wake word came later, as an option: "Hey Jarvis" (V8)

## Phase 5: Memory (Toby knows *you*) ✅
- [x] "Remember that my project folder is D:\work": facts saved locally (`memory.json`, editable)
- [x] Used automatically ("open my project" just works); "what do you know about me?" / "forget …" (local, no tokens)
- [x] Facts leave the PC only inside an AI request (capped at 1,500 chars); the HUD shows how many are saved
- [x] Learning doc: `docs/learn/06-memory.md`

## Phase 5b: Many tasks at once + mini mode ✅
- [x] Multitasking: send a new request while others are still running ("open notes and write xyz", then "check my calendar"); up to 3 run side by side
- [x] Task roster in the HUD: working / queued / needs you / done / failed, each with its age and answer
- [x] Cancel a task (× in the roster); Allow/Deny prompts from different tasks take turns, never mix
- [x] Mini mode (Ctrl+M): a small always-on-top box with the task list; click the beetle to expand
- [x] Crash fix: Python's garbage collector now runs only on the main thread (it could free a window on a worker thread and kill the process)
- [ ] Learning doc for multitasking and mini mode

## Phase 5c: Semantic understanding (search by meaning) ✅
- [x] Local embeddings (fastembed, bge-small) + a vector store: private, offline, no extra cost
- [x] Memory and past chats searchable by meaning ("what did I tell you about my exam?")
- [x] App and command matching by meaning ("open the thing I write code in" → VS Code, without AI tokens)
- [x] Toby's own project indexed: ask how Toby works
- [x] Your documents (Documents, Desktop: txt, md, pdf, docx) indexed with `toby index`; the AI can search them
- [x] Related memories and files show up in the Activity log when you ask something
- [x] Learning doc: `docs/learn/07-semantic.md`

## The screen: how the HUD got here
- [x] v1: full-screen dashboard with a spinning reactor and CPU/memory/storage panels
- [x] v2: "night pond" with live cards instead of stat panels (dropped: you preferred the HUD look)
- [x] v3, now: the **control room**, cyan light on black glass: chamfered panels, segmented core ring, usage limits, timers, PC pulse, tokens, task roster, activity log, Approve/Deny, no beetle
- [x] Personal colors: Cyan, Blue, Amber, Mono, or any custom color (saved)
- [x] Six connected pages from header tabs (Ctrl+1…6): Overview, Skills, Approvals, Tasks, Schedule, Usage; overview panels link to their pages
- [x] New data behind them: usage history per day and per model (tokens in/out), every Allow/Deny decision with its wait, the tool and the exact command waiting for approval, when each skill ran
- [x] Motion and type from the reference video: Chakra Petch, Saira and JetBrains Mono bundled (OFL, loaded only for Toby); tab icons; frame brackets; tasks circle the core as labelled markers; click the core for a roll call of Toby's parts; every waiting request gets its own Approve/Deny row that slides away when answered; detail titles decode into place; running task cards carry a moving light
- [ ] Next UI changes: you decide

## Phase 6: Toby the agent (many jobs, steerable) ✅

Toby gets its own connectors and a task engine you can steer while it works. Every
platform is reached directly from your PC, only after you connect it and only with the
access you approved on that platform's own consent page.

Each action has a risk level:

| Level | Examples | What Toby does |
|---|---|---|
| Read | list mail, read calendar, search files | runs on its own |
| Write | create a draft, add an event, make a doc | follows your setting (at first it just runs, since PL2) |
| Sensitive | send mail, post, pay, delete, share | always asks on the Approvals page; since PL2, a message in your own words gives you 3 seconds to stop it instead |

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
- [x] D8: Learning docs: [13 Watch and steer](13-watch-and-steer.md) and
  [14 Hands on any app](14-hands-on-any-app.md) (4 tasks, #18)
- [x] D9: Do that again: run a past task again, changed if you like (3 tasks, #117, PR #130)
- [x] D10: Limits per task: time and AI usage, "give up after 10 minutes" (3 tasks, #118, PR #130)

**Phase 6e: hands on any app** ✅
- [x] Type into any app: find the window, type, and press Enter only after you OK it (#34, built inside B2, PR #65)
- [x] Tell a running Claude Code session what to do, or start a new one (#36, built inside B5, PR #69)
- [x] E1: WhatsApp by name: "go to Mom and type I'll be late", sent after you OK it; since PL2 after 3 seconds to stop it (3 tasks, #35, PR #129)
- [x] E2: Use the app's own buttons: "File > Save As", without screenshots (3 tasks, #119, PR #133)
- [x] E3: Check before and after: right app, right chat, right box; then: did it really send? (4 tasks, #120, PR #133)
- [x] E4: "Your turn" handoff: at logins, CAPTCHAs or doubt, you take over (4 tasks, #121, PR #133)
- [x] E5: Kill switch: Esc stops typing, clicking and sending at once (3 tasks, #122, PR #133)
- [x] E6: App recipes: proven paths per app (2 tasks, #123, PR #129)
- [x] E7: More messengers: Telegram, Teams, Discord, Signal (3 tasks, #124, PR #129)
- [x] E8: Show me once: you do it once, Toby saves the steps (opt-in) (3 tasks, #125, PR #132)
- [x] E9: Show me first: outlines the button before using it (2 tasks, #126, PR #132)
- [x] E10: Undo app actions: where the app allows it (3 tasks, #127, PR #133)

## Buddy track: a friend, not a pop-up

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

## Phase V: Toby's voice ✅ (merged, PR #104)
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
- [x] Learning doc: [docs/learn/10-toby-s-voice.md](10-toby-s-voice.md)

## Phase C: Toby starts the chat ✅ (merged, PR #105)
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
- [x] Learning doc: [docs/learn/12-toby-starts-the-chat.md](12-toby-starts-the-chat.md)

## Phase H: Handy helpers ✅ (merged, PR #103)
- [x] H1: Answers from the web, with links (6 tasks, #94)
- [x] H2: Dictate anywhere (opt-in) (6 tasks, #95)
- [x] H3: Tidy my folders, safely (6 tasks, #96)
- [x] H4: PC settings in plain words, with undo (5 tasks, #97)
- [x] H5: Clipboard history (opt-in) and snippets (6 tasks, #98)
- [x] H6: Jobs on whole files: PDF, convert, photos (6 tasks, #99)
- [x] H7: See my screen: one window you pick (3 tasks, #100)
- [x] H8: Drafts you can find again: "draft me a message", then "locate it" (4 tasks, #202)
- [x] Learning doc: [docs/learn/11-handy-helpers.md](11-handy-helpers.md)

**Later:** browser actions, plug-in tools.

## Next: phases U, M, P, W, T and R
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
Builds on Phase V. R4 is paused.
- [ ] R1: Notice when the natural voice is missing (#153, beta)
- [ ] R2: Better pauses and emphasis (#154, beta)
- [ ] R3: Mix two voices into your own sound (#155, beta)
- [ ] R4: The best free voice: Orpheus first, Kokoro backup (#156, beta)
  - [x] R4.1: Rest only as long as Groq asks (PR #175)
  - [ ] R4.2: Make the free limit last: join short sentences
  - [ ] R4.3: "Best" mode: Orpheus for moments that matter
  - [ ] R4.4: Kokoro always ready as the backup
  - [ ] R4.5: Count today's Orpheus use
  - [ ] R4.6: Short lines kept on this PC: instant, free
  - [ ] R4.7: A little emotion where it fits
  - [ ] R4.8: One-time setup and a voice picker
  - [ ] R4.9: Try Phonon 31M on this PC
  - [ ] R4.10: A sample of every voice for the README

## Phase 7: More platforms
First what helps with every app, then the platforms one by one. The tasks are in the
[README](../../README.md#roadmap).
- [x] PL1: App or website, whichever you have (#190, PR #198)
- [x] PL2: Fewer questions: your exact words are the OK, with a safety net for other people's text (#191, PR #201)
- [x] PL3: Spotify: play the exact song, without a sign-in (#25, PR #199)
- [x] PL4: Web pages in your browser: goes to the open tab, and says so when it can't see a page (#192, PR #200)

Still open in PL2, PL3 and PL4: you try them by hand.

Then, one issue each:
- [ ] GitHub: issues, PRs, reviews, notifications
- [ ] Slack: read channels, draft and send messages
- [ ] Outlook / Microsoft 365: mail, calendar, OneDrive, Teams
- [ ] Google Drive, Docs and Sheets
- [ ] Zoom: meetings and recordings
- [ ] Notion: pages and databases
- [ ] Then the rest: Meta (Instagram, Facebook pages), Shopify, Stripe, Philips Hue, health and finance apps

## Phase 8: Proactive Toby
- [x] Alerts in the HUD: battery low, an app hogging memory, disk almost full, offline
- [ ] Offer to act on them ("Chrome uses 4 GB, close it?")

The morning briefing, routines, reminders and talking to Toby from your phone are now under
[Future enhancements](#future-enhancements).

## Phase 9: Polish and ship
- [x] The reference fonts bundled (Chakra Petch, Saira, JetBrains Mono)
- [ ] Subtle toggleable sounds, reduced-motion option
- [ ] Performance (HUD under 3% CPU) and accessibility (font size, high contrast)
- [ ] Final docs: user guide + the full learning path in `docs/learn`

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
