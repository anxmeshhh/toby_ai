# Roadmap in detail

What each phase contains, with every finished task. **What comes next is in the tree in the [README](../../README.md#roadmap).**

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

You try what's built ──► SB Second brain ──► IM Improvements ──► 7 More platforms ──► 8 ──► 9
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

**Phase 6a: task engine v2 + orchestrator** (#2, #3, #4, #5, PR #31)
- [x] Task states: queued, running, waiting for you, paused, done, failed, cancelled
- [x] Each task has a priority, a parent, retries (2, with backoff, never for sensitive writes) and a step log
- [x] A task inbox: cancel, pause, resume or redirect a task while it runs
- [x] Orchestrator: sorts each message into new task(s), steer task N, cancel, pause, status or chat
- [x] "What are you working on?" answered from the task table, no AI call
- [x] Tested on the mail example with fake tools: redirect A, start B and C in parallel

**Phase 6b: desktop agent + tool registry v2** (#6, #7, #8, #9, #10, #33, PR #30)
- [x] One tool schema for desktop and cloud tools: risk level, scopes, can it be undone
- [x] Desktop documents: create and update docs on the Desktop
- [x] VS Code: open a project or jump to a file, line or symbol ("open VS Code at xyz")
- [x] Windows: switch to, minimize, snap, close by name
- [x] Permissions panel (Approvals page): Ask / Auto / Off for every skill; sensitive skills are never Auto
- [x] Clipboard: summarize, translate, fix what you copied

**Phase 6c: connectors + Gmail and Google Calendar** (#11, #12, #13, #14, #15, #29, PR #32)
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
A natural male or female voice that runs on your PC. The owner picked Kokoro
and Phonon.
- [x] V1: Voice samples: you listen and pick (#75)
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
Casual chat between work, with a memory you control. Toby starts one "sometimes" at first; you can turn it off. Toby never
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

## Phase H: Handy helpers ✅ (merged, PR #103, #206)
- [x] H1: Answers from the web, with links (6 tasks, #94)
- [x] H2: Dictate anywhere (opt-in) (6 tasks, #95)
- [x] H3: Tidy my folders, safely (6 tasks, #96)
- [x] H4: PC settings in plain words, with undo (5 tasks, #97)
- [x] H5: Clipboard history (opt-in) and snippets (6 tasks, #98)
- [x] H6: Jobs on whole files: PDF, convert, photos (6 tasks, #99)
- [x] H7: See my screen: one window you pick (3 tasks, #100)
- [ ] H8: Drafts you can find again: "draft me a message", then "locate it" (4 of 5 tasks, #202)
- [x] Learning doc: [docs/learn/11-handy-helpers.md](11-handy-helpers.md)

**Later:** browser actions, plug-in tools.

## Phases U, M, P, W, T, R and MN ✅ (merged)
The mockup (U0) came first, then the theme (U1), which everyone built on, then the rest side by side.

**Phase U: The new look** ✅ (merged, PR #158, #162, #163, #169, #214, #216, #218)  
One calm look for every window.
- [x] U0: A clickable mockup, for your OK first (#135, alpha)
- [x] U1: One theme file for every window (#136, alpha)
- [x] U2: A calm header: one clean row (#137, beta)
- [x] U3: Dynamic layout: cards that fit the moment (#138, beta)
- [x] U4: All 9 tabs restyled, plus Ctrl+K search (#139, alpha)
- [x] U5: The main screen like the approved page (#208, beta, PR #216)
- [x] U6: Parallel tasks, side by side (#209, alpha, PR #214); U6.7: a lighter screen; U6.6, you try it, is open
- [x] U7: A Config tab with every voice (#217, PR #218); U7.5, you try it, is open

**Phase M: Mini buddy** ✅ (merged, PR #167)  
The beetle gets livelier and tells you more.
- [x] M1: Small new moves: blink, doze, happy, worried (#140, gamma)
- [x] M2: A tiny info strip under the buddy (#141, gamma)
- [x] M3: Hover for details, click to open (#142, gamma)

**Phase P: Parallel work you can see** ✅ (merged, PR #168, #170)  
Several tasks at once, each one in view.
- [x] P1: Every running task as a live card (#143, alpha)
- [x] P2: A task stack in the mini buddy (#144, alpha)
- [x] P3: Pause or stop any task from either window (#145, alpha)

**Phase W: Watch Toby work** ✅ (merged, PR #159, #166)  
You see what Toby types, before it is sent.
- [x] W1: Natural letter-by-letter typing (#146, gamma)
- [x] W2: The bar shows app, contact and exact words (#147, gamma)
- [x] W3: Read it back before sending (#148, gamma)
- [x] W4: Toby's own little cursor on your screen (#164, gamma)
- [x] W5: One cursor per task when tasks run together (#165, gamma)

**Phase T: Toby talks first** ✅ (merged, PR #160)  
Builds on Phase C, with the same easy outs.
- [x] T1: Tune the chats Toby already starts (#149, theta)
- [x] T2: A check-in after a long task (#150, theta)
- [x] T3: Follow up on what you told Toby (#151, theta)
- [x] T4: Small talk at natural breaks, else quiet (#152, theta)

**Phase R: A real voice** ✅ (merged, PR #161, #175, #210, #211, #213)  
Builds on Phase V.
- [x] R1: Notice when the natural voice is missing (#153, beta)
- [x] R2: Better pauses and emphasis (#154, beta)
- [x] R3: Mix two voices into your own sound (#155, beta)
- [x] R4: The best free voice: Kokoro, and Phonon to pick (#156, gamma and theta)
  - [x] R4.1: Rest only as long as Groq asks (PR #175)
  - [x] R4.2: Make the free limit last: join short sentences
  - [x] R4.3: "Best" mode: Orpheus for moments that matter
  - [x] R4.4: Kokoro always ready as the backup
  - [x] R4.5: Count today's Orpheus use
  - [x] R4.6: Short lines kept on this PC: instant, free
  - [x] R4.7: A little emotion where it fits
  - [x] R4.8: One-time setup and a voice picker
  - [x] R4.9: Try Phonon 31M on this PC
  - [x] R4.10: A sample of every voice for the README (Orpheus is switched off)
  - [x] R4.11: Says so when the groq package is too old
  - [x] R4.12: Phonon as an extra voice to pick
  - [x] R4.13: Hear the voices in the README (PR #212)

**Phase MN: Malnutrition** ✅ (merged, PR #188, #189, #193-#197, #203)  
The owner's name for a Toby that was slow, picked the wrong thing and said "done" without checking.
The lesson: [15 Malnutrition](15-malnutrition.md).
- [x] MN1: Honest answers: "done" only when Toby checked (#184 beta)
  - [x] MN1.1: Tool results say exactly what happened, no more
  - [x] MN1.2: The AI sees each step's check: worked, failed, unknown
  - [x] MN1.3: Reply guard: "I couldn't check that it worked"
  - [x] MN1.4: No skill for it? "I can't do that yet", and what works
  - [x] MN1.5: Says plainly when it stopped because you used the PC
  - [ ] MN1.6: All tests green; you try the real requests
  - [x] MN1.7: Questions name the app, not the song that is playing
- [x] MN2: Fast: measure every wait, cut the needless ones (#185 gamma)
  - [x] MN2.1: Time every step of a task in toby.log
  - [x] MN2.2: Show the timings on the task's card
  - [x] MN2.3: Measure real jobs and list the slowest waits
  - [x] MN2.4: Cut waits that keep nobody safe
  - [x] MN2.5: Fewer AI round trips for common requests
  - [x] MN2.6: Before and after numbers; all tests green
  - [x] MN2.7: Read WhatsApp through its fast window
  - [x] MN2.8: Toby's cursor, outline and pause: off at first, one switch
  - [x] MN2.9: A request never waits while Toby reads its own files again
- [x] MN3: Accurate: the right thing, the first time (#186 theta)
  - [x] MN3.1: Old chats don't steer new requests
  - [x] MN3.2: A bare "yes" or "no" only answers Toby's last question
  - [x] MN3.3: "play X by Y" opens Spotify's search for X
  - [x] MN3.4: Old answers are harmless now, nothing deleted
  - [ ] MN3.5: All tests green; you try the real requests
- [x] MN4: Proof: real-request checks and the docs (#187 alpha)
  - [x] MN4.1: Today's real requests in toby eval
  - [x] MN4.2: This phase in the README tree
  - [x] MN4.3: A lesson: what it means, how to read the timings
  - [x] MN4.4: README ticks kept in step
  - [x] MN4.5: A read-only check of the real apps on this PC
- [x] MN5: Toby writes for real, in the background (#220)
  - [x] MN5.1: One drawing error no longer freezes the main screen
  - [x] MN5.2: Text goes straight into an app's own text box, like Notepad's: no keyboard needed
  - [x] MN5.3: Longer texts are pasted in one go, short ones typed letter by letter
  - [x] MN5.4: Waits for a short pause only, then gives you your window back
  - [x] MN5.5: "Write about ..." gives a whole text
  - [x] MN5.6: Groq at its limit? The next model answers at once
  - [ ] MN5.7: All tests green; you try it by hand
- [x] MN6: Ask once, not every time (#221)
  - [x] MN6.1: Harmless steps you asked for don't ask, also after reading a page
  - [x] MN6.2: Commands that only look just run
  - [x] MN6.3: One yes is enough for the very same command
  - [x] MN6.4: Take it back with Forget in /settings
  - [x] MN6.5: Still asks every time: sending in Toby's words, delete, pay, post, shut down
  - [ ] MN6.6: All tests green; you try it by hand
- [x] MN7: Side by side: you work, Toby works (#225)
  - [x] MN7.1: A question, a timer or listening never takes the keyboard from the app you're in
  - [x] MN7.2: After a button, a rewrite or a song, your window comes back
  - [ ] MN7.3: All tests green; you try it by hand
- [x] MN8: A broken answer from the AI no longer stops a task (#227)
  - [x] MN8.1: Toby mends the last brackets of an answer himself; nothing is guessed
  - [x] MN8.2: Two broken answers? The next model answers
  - [x] MN8.3: "Write about X in Notepad" always gets the typing skill, not a file on the Desktop
  - [ ] MN8.4: All tests green; you try it by hand
- [x] MN9: Real Word, PowerPoint and Excel files, and the right song (#229)
  - [x] MN9.1: Word files with a title, headings, points and tables
  - [x] MN9.2: PowerPoint slides: a cover, and one for each heading
  - [x] MN9.3: Excel sheets with numbers and totals
  - [x] MN9.4: A kind of file Toby can't make: he says so, and makes no fake one
  - [x] MN9.5: "Play me a song named X" looks for X
  - [x] MN9.6: An app that was just opened gets a moment to appear
  - [ ] MN9.7: All tests green; you try it by hand
- [x] MN10: PDF files, and new rows in your own Excel sheet (#231)
  - [x] MN10.1: Real PDF files, in every language
  - [x] MN10.2: Adding pages to a PDF; a locked or signed one is left alone
  - [x] MN10.3: New rows in an Excel sheet: above the total, and counted in it
  - [x] MN10.4: Rather no new row than a wrong sum or a lost chart
  - [x] MN10.5: The AI can't add the same thing twice by mistake
  - [ ] MN10.6: All tests green; you try it by hand

## Phase 7: More platforms
First what helps with every app, then the platforms one by one.
- [x] PL1: App or website, whichever you have (#190 alpha, PR #198)
  - [x] PL1.1: The missing websites: Slack, Notion, Zoom, Google Docs and more
  - [x] PL1.2: One rule for "open X": the app, else its website
  - [x] PL1.3: Toby says which way it took
  - [x] PL1.4: This phase in the README and the docs; all tests green
- [x] PL2: Fewer questions (#191 beta, PR #201)
  - [x] PL2.1: Safety net first: after reading others' text, Toby asks
  - [x] PL2.2: Changes run on their own, with Undo where there is one
  - [x] PL2.3: Enter in a search box is a search, not a send
  - [x] PL2.4: Your exact words are the OK: 3 seconds to stop it
  - [x] PL2.5: Always asks: delete, pay, post, shut down, run commands
  - [x] PL2.6: The AI asks back less
  - [ ] PL2.7: All tests green; you try it by hand
- [x] PL3: Spotify: the exact song (#25 theta, PR #199, #205)
  - [x] PL3.1: "play X by Y" presses that song's own Play button
  - [x] PL3.2: "Playing X" only if Spotify's title says so
  - [x] PL3.3: "next", "pause", "what's playing?" answer from the title
  - [x] PL3.4: All tests green; you try it by hand
  - [x] PL3.5: Finds the Play buttons on Spotify's real page too
  - [x] PL3.6: "open Spotify and play X" works like "play X"
  - [x] PL3.7: "play Starboy" starts a song right away, without asking back
- [x] PL4: Web pages in your browser (#192 gamma, PR #200)
  - [x] PL4.1: Says so when the browser doesn't share its page
  - [x] PL4.2: Dropped, not needed: a visible window shares its page anyway
  - [x] PL4.3: Dropped together with PL4.2
  - [x] PL4.4: Goes to the tab that's already open
  - [x] PL4.5: A sign-in page is your turn
  - [ ] PL4.6: All tests green; you try it by hand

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
- [ ] Offer to act on them ("Chrome uses 4 GB, close it?"): now DL2: now DL2

The morning briefing and timers are now in [Phase DL](#phase-dl-daily-life); work mode is IM3, and talking to
Toby from your phone is Phase PH.

## Phase 9: Polish and ship
- [x] The reference fonts bundled (Chakra Petch, Saira, JetBrains Mono)
- [ ] Subtle toggleable sounds, reduced-motion option
- [ ] Performance (HUD under 3% CPU) and accessibility (font size, high contrast)
- [ ] Final docs: user guide + the full learning path in `docs/learn`

## Phase KY: Knows you

Toby gets to know you, in one file that you can read and change, and starts conversations himself.

- [x] KY1: One file about you, that Toby keeps up to date (#233)
  - [x] KY1.1: The file: plain lines under headings (basics, work and projects, people, likes, habits, how Toby should be). It replaces memory.json, so there is one memory, not two
  - [x] KY1.2: What you change in the file by hand counts at once; a line you delete is not learned again
  - [x] KY1.3: Old memories move over, and nothing is lost
  - [x] KY1.4: On the MEMORY page: the headings, and a button that opens the file
- [x] KY2: Learns by himself from what you say and do (#234)
  - [x] KY2.1: From your own words: after a few requests, one small AI call at a quiet moment finds what is worth knowing
  - [x] KY2.2: From what you do, without AI: apps, music, projects and hours you often use
  - [x] KY2.3: Ordinary things are saved by themselves, with a short 'Learned: ...' and Undo. Health, money, beliefs and other people's private things: he asks first. Passwords and numbers of cards or IDs: never
  - [x] KY2.4: Never from text by others (mail, web pages, files), and never off the record
  - [x] KY2.5: A setting in the Config tab to turn it off
- [x] KY3: Uses what he knows (#235)
  - [x] KY3.1: Only the lines that fit a request are sent with it, within the token limit
  - [x] KY3.2: He writes messages and texts the way you write
  - [x] KY3.3: New replaces old: 'I moved to Pune' changes the line about where you live, with Undo
  - [x] KY3.4: 'What do you know about me?' and 'why did you say that?' name the lines he used
- [x] KY4: Curious: asks about what he doesn't know yet (#236)
  - [x] KY4.1: One question about an empty part of the file, at a good moment, at most one a day
  - [x] KY4.2: Your answer goes into the file, in the right place
  - [x] KY4.3: 'Not now' and 'Never' count for that question
- [x] KY5: Starts the conversation himself (#237)
  - [x] KY5.1: What he says is made for you: from the file, the time of the day and what you did today, and never the same twice
  - [x] KY5.2: More moments: the first time you sit down that day, after a break, when a job is done, and after a long quiet time
  - [x] KY5.3: Short remarks that need no answer, in the small Toby
  - [x] KY5.4: More often by default, and one setting for how often. Still never while you type, talk, focus, share your screen or are in full screen
  - [x] KY5.5: He goes on with what you talked about before

## Phase BH: Bug hunting

Two check cells go through the whole system. They only look and prove; every problem comes with a test that fails because of it.

- [x] BH1: Cell 1, safety and your data (#253)
  - [x] BH1.1: Files and settings survive a full disk, a crash or a damaged file
  - [x] BH1.2: A damaged search index no longer stops every request
  - [x] BH1.3: A full disk never costs you a document
  - [x] BH1.4: Programs and scripts always ask before they open
  - [x] BH1.5: A link the AI makes itself asks first
  - [x] BH1.6: Window titles and file names count as text from others
  - [x] BH1.7: Typing in a chat: the question names the chat, and it's checked again
  - [x] BH1.8: A message goes to the person you named, or he asks
  - [x] BH1.9: "Forget" takes only what you meant, and undo brings it back whole
  - [x] BH1.10: "Yes for good" only for commands that just look
  - [x] BH1.11: Private windows and password managers are never read
  - [x] BH1.12: A forwarded mail is not your own request
  - [x] BH1.13: One Enter answers one question
  - [x] BH1.14: A question about a rule or a plan shows the text that will be written
  - [x] BH1.15: A command stops at its time limit
  - [x] BH1.16: The log keeps no text of your messages
  - [x] BH1.17: `toby stop` only ever stops Toby
- [x] BH2: Cell 2, every feature, speed and intelligence (#254)
  - [x] BH2.1: Songs with a typo in the name started 2 seconds late
  - [x] BH2.2: `toby logs` showed broken signs
  - [x] BH2.3: Word and PDF files: headings without a # looked like plain text
  - [x] BH2.4: "Play music" plays, "volume 50" sets 50, "open yt" opens YouTube: no wrong key or app
  - [x] BH2.5: The AI knows what Toby just did without it: "open Spotify", then "close it"
  - [x] BH2.6: "Stop pls", "wait stop" and "stop the first one" stop
  - [x] BH2.7: pls, bro, kindly, can u: friendly words cost no AI request and don't end up in a song's name
  - [x] BH2.8: When Groq stops halfway, he says what is already done
  - [x] BH2.9: An empty answer is never "Done."
  - [x] BH2.10: A short answer to his question keeps the right skill
  - [x] BH2.11: One-step jobs are learned too, so the next time needs no AI
  - [x] BH2.12: "Also message Mom" during a job is a new job; "make it shorter" changes the running one
  - [x] BH2.13: The screen no longer freezes for a second when memory is nearly full
  - [x] BH2.14: The right skill is sent along for mail, directions, insta and scores
  - [x] BH2.15: Limit and model errors say what is true, and the next model takes over
  - [x] BH2.16: A slow app gets a second try
  - [x] BH2.17: Another task ending doesn't wipe his question
  - [x] BH2.18: "Message mom hi and rahul hello" is two messages
  - [x] BH2.19: "Play … on yt" is YouTube
  - [x] BH2.20: A stopped task makes room at once, and quick commands never wait in line
  - [x] BH2.21: Timers can be cancelled, changed and listed by words
  - [x] BH2.22: "Close this": he knows which app is in front
  - [x] BH2.23: Small ones: "remember this", and the AI's instructions no longer contradict each other
  - [x] BH2.24: All parts together: he asks one thing at a time, and "yes" is for the question on the screen

## Phase IM: Improvements

Smarter, better with Claude Code, a work mode, and a real conversation. Accuracy is measured, not guessed.

- [x] IM1: Thinks before he acts, and tries another way (#238)
  - [x] IM1.1: Easy requests stay fast; hard ones get more thinking
  - [x] IM1.2: When a step fails, he tries another way before he gives up, and never the same call again
  - [x] IM1.3: Several moves in one answer, so a job takes fewer requests
  - [x] IM1.4: The Usage page shows how many requests are left today
- [x] IM2: Works with Claude Code (#239)
  - [x] IM2.1: 'Open a terminal and run claude' just works, in the project used last
  - [x] IM2.2: From a rough idea to a clear prompt: the goal, the rules, how to check it. Two questions at most
  - [x] IM2.3: You see the prompt first, then 'send it' or 'change this'
  - [x] IM2.4: He tells you when Claude is finished, with a short version of the answer
  - [x] IM2.5: He tells you when Claude asks something, and never answers it for you
- [x] IM3: Work mode: "let's work on Toby" (#240)
  - [x] IM3.1: One sentence opens the project, Claude and your music, and puts distracting apps away
  - [x] IM3.2: He asks for today's goal, thinks along, and notes what you decide
  - [x] IM3.3: Quiet while you type; he speaks at breaks, when Claude is finished, or when you ask
  - [x] IM3.4: At the end: what we did, what we decided, what is next. Next time he starts from there
- [x] IM4: A real conversation: just answer, and corrections stick (#241)
  - [x] IM4.1: After a spoken question the mic opens by itself for a few seconds, with a sign on the screen, and a setting to turn it off
  - [x] IM4.2: 'No, I meant the other one' fixes it now, and he gets it right next time
  - [x] IM4.3: 'It', 'that one' and 'the second one' mean what you mean
- [x] IM5: More accurate, measured with real requests (#242)
  - [x] IM5.1: Every request that failed on the owner's PC becomes a permanent test, with made-up names
  - [x] IM5.2: A score before and after each change, run in small parts within Groq's free limit
  - [x] IM5.3: A change that makes the score worse does not go in
  - [x] IM5.4: At the start he checks voice, mic and AI, with a 'Fix it' button
  - [x] IM5.5: Songs start faster

## Phase SB: Second brain

When Groq's free limit is reached, or the internet is gone, a model on this PC goes on.

- [x] SB1: Brain setting in the Config tab: Smart, Unlimited or Auto (#243)
  - [x] SB1.1: SMART: Groq. UNLIMITED: a model on this PC, with Ollama. AUTO: Smart first, and Unlimited when the limit or the internet is gone
  - [x] SB1.2: The page shows which brain thinks now, and what is left of today's limit
  - [x] SB1.3: The choice counts at once, without a restart
- [x] SB2: Pick the Ollama model inside Toby (#244)
  - [x] SB2.1: A list with name, size, and 'fits this PC' or 'too big'
  - [x] SB2.2: Get, with progress and Stop; Use; Remove, which asks first
  - [x] SB2.3: Without Ollama: one clear line, and a button that opens its download page
- [x] SB3: Groq's limit reached? The job goes on, on this PC (#245)
  - [x] SB3.1: The job goes on where it was, also when the internet drops
  - [x] SB3.2: Toby says it once, and goes back to Smart by himself
  - [x] SB3.3: All safety rules stay. Until it is proven (SB5) he also asks before he sends or deletes anything
  - [x] SB3.4: Web answers and looking at a window need Groq: he says so
- [x] SB4: Light on the PC: loads only when needed (#246)
  - [x] SB4.1: It loads when it is needed, and leaves the memory after a few quiet minutes
  - [x] SB4.2: Too little memory free: he says so, and the PC stays fast
  - [x] SB4.3: Never loaded while you play in full screen
- [ ] SB5: Tested with real requests before it is trusted (#247)
  - [ ] SB5.1: The same real requests as IM5, on two or three models
  - [ ] SB5.2: The best one becomes the first choice, with its score next to its name

## Phase TR: Trust first

Toby is honest about what he did, asks at the right moment, and loses nothing. This comes before anything that lets him do more by himself.

- [x] TR1: He checks files properly (#286)
  - [x] TR1.1 An append is only confirmed when the file grew by exactly that text
  - [x] TR1.2 Replacing a file is only confirmed when all of it is the new text
  - [x] TR1.3 Word, Excel, PowerPoint and PDF files are checked in their own way
  - [x] TR1.4 A file that changed meanwhile is not overwritten
  - [x] TR1.5 Notes and living summaries use the same check
- [x] TR2: Honest results everywhere (#287)
  - [x] TR2.1 Six outcomes: checked, not checked, check failed, didn't work, partly done, cancelled
  - [x] TR2.2 A failed check is never shown or spoken as a success
  - [x] TR2.3 The same outcome on the bar, the big screen, in the log, the summaries and the day's review
  - [x] TR2.4 Old saved tasks still open
- [x] TR3: Reminders and timers never get lost (#288)
  - [x] TR3.1 Every reminder has its own number, so deleting one leaves its twin
  - [x] TR3.2 A reminder is only gone once you have seen it
  - [x] TR3.3 Short timers survive a restart, sleep and a changed clock
  - [x] TR3.4 Snooze, edit, cancel and undo work on the right one
  - [x] TR3.5 Tested with a crash right before and right after the notification
- [x] TR4: "Toby, go private" (#289)
  - [x] TR4.1 By voice, by text and with a switch that is always there
  - [x] TR4.2 The microphone, watching, copying, learning, small talk and all requests to the cloud stop at once
  - [x] TR4.3 The screen, notifications and voice show nothing private
  - [x] TR4.4 It stays on after a restart until you switch it off at the PC
  - [x] TR4.5 A sign that shows when he listens; listening after a question only if you switch that on
  - [x] TR4.6 A presentation switch by hand, and honest words about what he can't notice
- [x] TR5: One set of rules for every way in (#290)
  - [x] TR5.1 Voice, text, keys, rules, learned routines and both brains go through the same decision, also right before it happens
  - [x] TR5.2 Messages ask first; you can switch on "send at once" for one person in one app
  - [x] TR5.3 An OK counts for exactly what you saw, and not after a change or a restart
  - [x] TR5.4 Risky buttons in other languages ask too
  - [x] TR5.5 STOP and Esc stop typing, retries and open questions at once
- [x] TR6: Tasks survive a crash (#291)
  - [x] TR6.1 What a task wants, did and still needs is saved, without secrets
  - [x] TR6.2 After a restart he looks at what is really done, goes on with safe steps and asks about the rest
  - [x] TR6.3 A message or mail is never sent twice
  - [x] TR6.4 A short "this is where we were"
- [x] TR7: Undo that lasts (#292)
  - [x] TR7.1 Undo works after a restart
  - [x] TR7.2 A file you changed since is never overwritten: you get a copy next to it
  - [x] TR7.3 He says beforehand what can't be undone
  - [x] TR7.4 Old copies are cleaned up
- [x] TR8: Several tasks without getting in each other's way (#293)
  - [x] TR8.1 Two tasks never use the same window, file or account at the same time
  - [x] TR8.2 Tries again only what is safe to repeat, with a limit
  - [x] TR8.3 Another way when one fails, within what you allowed
  - [x] TR8.4 Three tasks at once, with pause, change, stop and a crash, tested

## Phase XA: Any app, any job

You say it once, in your own words. Toby works out which apps he needs, carries things from one to the next, and asks before he sends.

- [ ] XA1: Reads any app you name (#264)
  - [x] XA1.1 Read a window you name, not only the one you're in
  - [x] XA1.2 The whole page or document, not just the part you see
  - [ ] XA1.3 Knows which browser tab you mean
  - [ ] XA1.4 Tables and links come along, not only the words
  - [ ] XA1.5 Private windows and password managers stay closed to him
- [ ] XA2: Works in web pages, step by step (#265)
  - [ ] XA2.1 Open a page and go on in the same tab
  - [ ] XA2.2 Search and fill in boxes on a page
  - [ ] XA2.3 Click, scroll and go back
  - [ ] XA2.4 Download a file and know where it is
  - [ ] XA2.5 Stops at logins, payments and "are you a robot", and gives them to you
- [ ] XA3: Carries things between apps (#266)
  - [ ] XA3.1 He holds what he took: text, links, tables, pictures and files
  - [ ] XA3.2 Later steps get exactly that, and it doesn't go through the AI
  - [ ] XA3.3 His question shows the real content, not a placeholder
  - [ ] XA3.4 What came from others always asks before it is sent
  - [ ] XA3.5 What he holds is gone when the job is done
- [ ] XA4: Puts it anywhere (#267)
  - [ ] XA4.1 Into messages and mails
  - [ ] XA4.2 Into Word, Excel, PowerPoint and notes
  - [ ] XA4.3 Into a box in any open app
  - [ ] XA4.4 Pictures and files too
- [ ] XA5: Long jobs to the end (#268)
  - [ ] XA5.1 As many steps as the job needs, with a clear limit
  - [ ] XA5.2 A check after each step, and another way when one fails
  - [ ] XA5.3 Goes on where he stopped after a limit or a break, and does nothing twice
  - [ ] XA5.4 He tells you what's done and what's left
- [x] XA6: "Get everything ready for the meeting" (#269)
  - [x] XA6.1 Finds the meeting: the next one, or the one you name
  - [x] XA6.2 Opens the link, the files and the notes that belong to it
  - [x] XA6.3 Who is coming, and what you last talked about
  - [x] XA6.4 Puts distractions away
  - [x] XA6.5 The same for class and for work, and he learns your own
- [ ] XA7: Just talking, also during a job (#270)
  - [ ] XA7.1 Tells a chat from a job by himself
  - [ ] XA7.2 Chats while a job goes on
  - [ ] XA7.3 "And also …" adds to the job, a new wish becomes a new one
- [ ] XA8: Proof: 20 real jobs across apps (#271)
  - [ ] XA8.1 20 jobs across apps, with pretend apps and the real AI
  - [ ] XA8.2 A score, and what went wrong is fixed
  - [ ] XA8.3 A list for the owner to try by hand

## Phase CX: Knows the context

What you are working on, what you mean, and when to be quiet.

- [ ] CX1: Knows what you mean by "it" and "the previous version" (#294)
  - [ ] CX1.1 What you work on now: app, project, file, task, goal and next meeting, with your permission
  - [ ] CX1.2 "Find my latest resume, make it a PDF, open it, draft a mail, use the previous version" works in one conversation
  - [ ] CX1.3 Two jobs at once never mix up what "it" is
- [ ] CX2: A memory you can check (#295)
  - [ ] CX2.1 People, projects, files and events are linked
  - [ ] CX2.2 Where he knows it from, how sure he is, and until when
  - [ ] CX2.3 Look, correct, forget and take it with you; forgetting also clears what came from it
- [ ] CX3: "Continue where I left off" (#296)
  - [ ] CX3.1 Folders, files, tabs, terminals and music come back, also after a restart
  - [ ] CX3.2 What is missing is skipped, what is open isn't opened twice, and no command runs again by itself
- [ ] CX4: Knows when to be quiet (#297)
  - [ ] CX4.1 Gaming, coding, meeting, movie, presentation, study, focus, idle and away
  - [ ] CX4.2 Quiet hours, and a limit for each day
  - [ ] CX4.3 What you set by hand always wins
- [ ] CX5: The day's review and routines you can change (#298)
  - [ ] CX5.1 What got done and checked, what is open, what you decided, and what comes tomorrow
  - [ ] CX5.2 "Show me once" becomes a routine you can look at, try without effect, change and delete
  - [ ] CX5.3 He stops before the last step that sends something

## Phase HI: Speaks like you

English, Hindi and Hinglish, and a character you can set.

- [x] HI1: English, Hindi and Hinglish (#299)
  - [x] HI1.1 "Kal subah 8 baje meeting ke liye remind kar dena"
  - [x] HI1.2 "Volume kam kar aur Spotify chala"
  - [x] HI1.3 "Kal wala project khol de"
  - [x] HI1.4 Dates and times in your time zone, and a question when he isn't sure
  - [x] HI1.5 Honest about what works only in English without internet
- [x] HI2: His character, set by you (#300)
  - [x] HI2.1 Short or long, formal or relaxed, humour, and how often he speaks up
  - [x] HI2.2 It never changes what he may do

## Phase PH: Toby on your phone

The phone is only for talking to Toby; all the work happens on the PC. Vercel shows the page, ngrok is the road to the PC, and a lock of our own keeps both of them out.

- [ ] PH1: Connect the phone to Toby once, with a QR code (#259)
  - [x] PH1.1 A small door in Toby for the web app, off until you switch it on
  - [x] PH1.2 Toby starts and stops ngrok himself
  - [x] PH1.3 Our own lock: only the phone and the PC can read what is sent
  - [x] PH1.4 A QR code in Config; you say yes on the PC
  - [x] PH1.5 "Remove this phone"
  - [ ] PH1.6 The web app on Vercel; it goes live only when the owner publishes it
- [x] PH2: Chat with Toby from the phone (#260)
  - [x] PH2.1 Type and get answers, from the same Toby with the same memory
  - [x] PH2.2 All his tasks side by side, live
  - [x] PH2.3 A STOP button
  - [x] PH2.4 His questions as a card: Send or Don't send
  - [x] PH2.5 It reconnects by itself, and an old message never runs late
- [ ] PH3: Talk to Toby from the phone (#272)
  - [ ] PH3.1 Hold or tap the microphone and speak
  - [ ] PH3.2 The PC turns it into text
  - [ ] PH3.3 He answers in his own voice, on the phone only
  - [ ] PH3.4 Hands-free, and stop him by touching the screen
- [ ] PH4: Quick buttons and the nine pages on the phone (#273)
  - [ ] PH4.1 Music and volume
  - [ ] PH4.2 Lock the PC, battery, "what are you doing?"
  - [ ] PH4.3 Jobs, Schedule and Log with real data
  - [ ] PH4.4 Permissions, Memory and Skills: stricter works from the phone, looser needs a yes on the PC
  - [ ] PH4.5 Usage, Connections, Voice and brain
- [ ] PH5: Files between phone and PC, and files on WhatsApp (#261)
  - [ ] PH5.1 Phone to PC, up to 25 MB
  - [ ] PH5.2 PC to phone: "send me my resume", and a finished report opens right in the chat
  - [x] PH5.3 Send a file on WhatsApp: "send report.pdf to Sam"
  - [x] PH5.4 To yourself too: "send it to me on WhatsApp"
- [ ] PH6: Toby writes first: notifications on the phone (#274)
  - [ ] PH6.1 Switch on notifications
  - [ ] PH6.2 A job is done
  - [ ] PH6.3 He needs your yes
  - [ ] PH6.4 Nothing private in the notification itself

Rules: sending and deleting still ask, with a card on the phone. PowerShell commands and looser permissions stay at the PC. Only phones you
connected can talk to him. He never unlocks the PC and never shows its screen.

## Phase DL: Daily life

Small things he does for you every day.

- [x] DL1: Timers that survive a restart (#275)
  - [x] DL1.1 Timers are saved
  - [x] DL1.2 A timer that ended while Toby was off is told when he starts
- [ ] DL2: Offers to fix things on the PC (#276)
  - [ ] DL2.1 "Chrome uses 4 GB, close it?"
  - [ ] DL2.2 A full disk, and a battery that runs low
  - [ ] DL2.3 One offer, and "no" means no for today
- [x] DL3: Morning briefing (#277)
  - [x] DL3.1 Meetings, important mail and the weather, short
  - [x] DL3.2 By itself in the morning, or when you ask
- [ ] DL4: Spots repeated work (#278)
  - [ ] DL4.1 Notices what you ask for again and again
  - [ ] DL4.2 Offers to do it by himself, once
- [ ] DL5: "What's this?" key (#279)
  - [ ] DL5.1 One key explains what's on the screen
  - [ ] DL5.2 You can go on asking about it
- [ ] DL6: Meeting helper (#280)
  - [ ] DL6.1 Notes while the meeting goes on, only when you switch it on
  - [ ] DL6.2 A summary and a to-do list at the end
- [ ] DL7: Shield against tricks in pages and mails (#281)
  - [ ] DL7.1 Text that tries to give him orders is recognised and shown
  - [ ] DL7.2 It never becomes a step of a job

## Phase 7, the connectors

The first list is under [Phase 7](#phase-7-more-platforms).

- [ ] CN1: Connector, GitHub (#19)
  - [ ] CN1.1 Sign in with a key you make on GitHub
  - [ ] CN1.2 Read: my issues, pull requests and notifications
  - [ ] CN1.3 Search code and issues
  - [ ] CN1.4 Write: a new issue or a comment, after your yes
- [ ] CN2: Connector, Notion (#24)
  - [ ] CN2.1 Sign in with a key you make in Notion
  - [ ] CN2.2 Search and read pages
  - [ ] CN2.3 Write: a new page, or text added to one, after your yes
- [ ] CN3: Connector, Slack (#20)
  - [ ] CN3.1 Sign in
  - [ ] CN3.2 Read channels and messages that mention you
  - [ ] CN3.3 Search messages
  - [ ] CN3.4 Write: a message, after your yes
- [ ] CN4: Connector, Google Drive, Docs and Sheets (#22)
  - [ ] CN4.1 Sign in with the Google app you already use
  - [ ] CN4.2 Find and read files
  - [ ] CN4.3 Make a document or a sheet, and add to it
  - [ ] CN4.4 Share, only after your yes
- [ ] CN5: Connector, Outlook / Microsoft 365 (#21)
  - [ ] CN5.1 Sign in with Microsoft
  - [ ] CN5.2 Mail: search, read, draft and send after your yes
  - [ ] CN5.3 Calendar: read and add
  - [ ] CN5.4 OneDrive: find and fetch files
  - [ ] CN5.5 Teams: read, and write after your yes
- [ ] CN6: Connector, Zoom (#23)
  - [ ] CN6.1 Sign in
  - [ ] CN6.2 Your next meetings and their links
  - [ ] CN6.3 Make a meeting, after your yes

## Phase 9, polish and ship

The first list is under [Phase 9](#phase-9-polish-and-ship).

- [ ] PS1: Sounds and less motion (#282)
  - [ ] PS1.1 Small sounds, and a switch for them
  - [ ] PS1.2 Less motion when Windows asks for it
- [ ] PS2: Speed and accessibility (#283)
  - [ ] PS2.1 How long the start and everyday commands take, measured and improved
  - [ ] PS2.2 Everything works with the keyboard
  - [ ] PS2.3 Text and colours that everyone can read
- [ ] PS3: The final guide (#284)
  - [ ] PS3.1 Everything he can do, with an example for each
  - [ ] PS3.2 First steps, for somebody who never used him
- [ ] PS4: Installer and updates (#285)
  - [ ] PS4.1 One file that installs Toby
  - [ ] PS4.2 He says when there is a new version, and updates when you say yes

Other ideas:

- **Safer secrets:** keep the AI key in Windows Credential Manager instead of `config.json`.
- **Plug-in skills:** drop a Python file into `%USERPROFILE%\.toby\skills` and Toby picks
  it up, with the same schema checks and Allow/Deny as built-in tools.
- **Multi-monitor HUD:** choose which screen the control room and mini mode open on.
