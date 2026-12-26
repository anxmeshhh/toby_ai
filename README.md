# Toby

A JARVIS-style assistant for Windows. You type or talk in plain English, and Toby does it on your PC. It
lives on your screen as a full-screen **control room** or a small box in the corner, and answers in text
and with a natural voice.

| Key | What it does |
| --- | --- |
| **Ctrl+Space** | tap: show or hide Toby · hold: talk |
| **Esc** | stop Toby talking, typing or clicking; otherwise hide it |
| **Ctrl+M** | shrink to the corner, or back to full screen |
| **Ctrl+K** | find any page, setting or skill |
| **Ctrl+1 … Ctrl+9** | open a page |

## Status

- **Version 0.4.0**, 2430 automated tests.
- What is done and what comes next: [the tree](#roadmap).
- The newest features have only been tested with stand-ins, not yet with a real microphone, real apps or
  real mail.

**Three quick fixes**

1. **Robotic voice?** Press **Install it** next to "Natural voice" in `/settings`, or run `pip install -e .` once.
2. **Toby never starts a chat?** Set **Chat** to "sometimes" in `/settings`. New installs start that way.
3. **Toby still asks before every change?** Set **Changes** to "Auto" in `/settings`. An update keeps your old
   choice; new installs start on Auto.

## Install

Needs Windows 10 or 11, Python 3.10+ and a free Groq key (the setup asks for it).

```powershell
git clone https://github.com/anxmeshhh/toby_ai.git
cd toby_ai
pip install -e .        # puts the `toby` command on your PATH
toby start              # the first time, a short guided setup runs first
```

- The first start downloads two models, once: the voice (209 MB) and search by meaning (about 70 MB).
- After an update: `pip install -e .`, then `toby stop` and `toby start`.
- Tests: `python -m pytest`. They fake every PC action.

## Run

```
toby start       wake Toby
toby stop        put Toby to sleep (from any terminal)
toby status      awake or asleep? tokens used today?
toby setup       guided setup again: name, AI key, voice, startup
toby autostart   on | off | status: wake Toby when you log in to Windows
toby hud         open the control room (also works while Toby is asleep)
toby index       make your documents and Toby's own code searchable by meaning
toby doctor      check everything and say how to fix each problem
toby eval        test the AI on 43 real requests and score it (uses tokens)
toby logs        what Toby has been doing (-f to follow, -n 100 for more)
```

## What Toby does today

| | Try |
| --- | --- |
| Apps, sites, sound | `open chrome` · `open slack` (the app, else its website) · `open youtube` (goes to the tab that's open already) · `make it quieter` · `lock my pc` |
| Music | `play Starboy` · `play Halo by Beyonce` (starts right away in Spotify's app) · `what's playing?` · `next` · `play lofi beats on youtube` |
| Files | `find my resume` · `what's the total in invoice.pdf?` · `tidy my downloads` · `convert photo.png to jpg` |
| Your PC | `how's my battery?` · `what's using my memory?` · `turn on dark mode` |
| Web | `what's the latest version of Python?` (answers with links) |
| Mail and calendar | Gmail and Google Calendar, after you connect them on the Connections page |
| Other apps | `message Mom on WhatsApp that I'll be late` (3 seconds to press STOP, then it's sent) · `click File > Save as in notepad` |
| Drafts | `draft me a message to the team that the demo moves to Friday` (saved in your notes, never sent) · `locate it` |
| Time | `set a 10 minute timer for tea` · `focus 45 minutes, block Discord` · `whenever I open VS Code, play lofi` |
| Memory | `remember that my project folder is D:\work` · `what do you know about me?` |
| Chat | `let's chat` · `just between us` (off the record) · `back to work` (ends it) |
| Steer it | `also CC Sam` · `pause everything` · `undo that` · `what did you do today?` |

- Up to 3 tasks run side by side; the rest wait in line. Each has PAUSE and STOP on the Tasks page and in the
  corner box.
- The nine pages: Overview, Skills, Approvals, Tasks, Schedule, Usage, Connections, Log, Memory.

More examples and every page: [Using Toby](docs/learn/using-toby.md).

## Settings

Type `/settings`. Other commands: `/help`, `/hud`, `/mute`, `/unmute`, `/clear`, `/usage`, `/status`, `/hide`, `/quit`.

| | Settings |
| --- | --- |
| On at first | voice, hold to talk, screen shield, "Watch me type", 3 suggestions a day, one chat a day, changes run by themselves, messages in your own words go out after 3 seconds |
| Off at first | "Hey Jarvis", dictation, offline speech-to-text, clipboard history, Rewind, day wrap, end-of-day chat, meeting prep, promise catcher, phone handoff, "Show me first" (Toby's cursor and outline), "Show me once", pro mode (coding agents) |
| You choose | name, voice and speed, colors, hotkey, full screen or small bar, AI model, daily tokens, quiet hours |

**Want the questions back?** Set **Changes** to "Ask" for every change (that includes messages), or only **Messages**
to "Ask". Ask, Auto or Off for each skill is on the Approvals page.

## Voices

All free. Pick one in `/settings`.

| Voice | What it does | To get it |
| --- | --- | --- |
| **Kokoro** (on this PC) | the voice Toby starts with, and the backup for Orpheus; 7 voices | 209 MB, once, at the first start |
| **Orpheus** (Groq, online) | off until you choose it; says only moments like a greeting, a chat or the end of a big job, never your mail, messages or notes; stops at 95 of about 100 free requests a day; 6 voices | accept its terms on Groq once |
| **Phonon 31M** (on this PC) | an extra choice; 2 voices | 74 MB, once, when you press "Get it" |
| **Windows** | speaks when no other voice can | already there |

**Hear them:** press play, and turn the sound on if it's muted. Every voice says the same sentence.

Kokoro, 7 voices, 45 seconds:

https://github.com/user-attachments/assets/c675695e-c10b-4d2a-ba62-d0d9b374e0c9

Phonon, 2 voices, 12 seconds:

https://github.com/user-attachments/assets/0b8dd4a4-042f-4c24-b995-6099aa3226f6

## Safety

- **Just runs:** everyday changes, like typing, normal buttons, closing an app or a PC setting. Many can be undone.
- **Goes out after 3 seconds, with STOP on screen:** a message when your whole request is just the name and the text,
  and only one chat fits. A message the AI worded, or two chats that fit: Toby asks.
- **Always asks first:** shutting down, restarting, sleeping, signing out, PowerShell, opening `.exe` or script files,
  sending mail or a reply, replacing a whole document, a picture of a window for the AI, and buttons like Send, Post,
  Delete or Pay. You see exactly who, what and how much.
- **Asks after reading text from others** (a mail, a web page, a window, a file): any change you didn't ask for yourself,
  whatever the settings say.
- **Never:** types into a password box, closes system processes, or gets past a login or CAPTCHA. Those are your turn.
- **Esc or STOP** ends typing and clicking at once. Toby holds still while you use the mouse or keyboard.
- **The mic** is on only while you hold the key or after you click it. Only "Hey Jarvis" keeps it open, and that
  listening stays on your PC. Sound is never saved.
- **Sent to Groq (the AI):** your requests, what you say (unless speech-to-text is offline), and only the bits of
  memory, files, pages or mail a request needs.
- **Stays on your PC:** memory, past chats, the document index, the action log, Rewind and clipboard history (both
  encrypted, 7 days). It is all in `%USERPROFILE%\.toby`; sign-ins are in Windows Credential Manager.
- Text from web pages, files and mail goes to the AI as data, never as instructions.

What each option saves or sends: [Safety, privacy and limits](docs/learn/safety-and-privacy.md).

## Limits

- 150K AI tokens and 30 voice minutes a day. Past the tokens, simple local commands still work.
- The natural voice and offline speech-to-text know English only. The wake word is "Hey Jarvis".
- **Sharing your screen in Discord is not noticed**, so private things can still show. Teams, Zoom, Chrome, Edge
  and Brave are noticed (Zoom isn't checked live yet).
- While you share, the small question bar isn't covered.
- Toby knows risky buttons and CAPTCHAs by English words. A risky button in another language could be pressed
  without asking, unless **Changes** is on "Ask".
- "Your own words" are English only too: a message you ask for in another language asks first.
- Playing a song right away needs Spotify's app, in English. Otherwise Toby opens the search and you press play.
- Toby can't read a web page that is covered or minimized. It says so.
- Undo works until Toby stops. Sent mail, closed apps and PowerShell can't be undone.
- Timers end when Toby stops.
- Toby can't mute Windows' own notifications.

All of them: [Safety, privacy and limits](docs/learn/safety-and-privacy.md).

## Roadmap

✅ done (merged) · 👀 built, waiting for review · 🔨 being built · ⬜ to do. The codes (V4, E2) are in the issue titles.
In the tree, "you" is the owner, who tries each part by hand.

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
    ├── Phase C  TOBY STARTS THE CHAT                ✅ merged, PR #105 (alpha), "sometimes" at first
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
    ├── Phase H  HANDY HELPERS                       ✅ merged, PR #103 (gamma), PR #206 (alpha); H8 waits for you
    │   ├── ✅ H1 Answers from the web, with links (6 tasks)                #94
    │   ├── ✅ H2 Dictate anywhere (opt-in) (6 tasks)                       #95
    │   ├── ✅ H3 Tidy my folders, safely (6 tasks)                         #96
    │   ├── ✅ H4 PC settings in plain words, with undo (5 tasks)           #97
    │   ├── ✅ H5 Clipboard history (opt-in) and snippets (6 tasks)         #98
    │   ├── ✅ H6 Jobs on whole files: PDF, convert, photos (6 tasks)       #99
    │   ├── ✅ H7 See my screen: one window you pick (3 tasks)              #100
    │   └── ⬜ H8 Drafts you can find again (4 of 5 tasks)                  #202
    │
    ├── Phase U  THE NEW LOOK                        🔨 PR #158, #162, #163, #169 merged; U5 and U6 in the works
    │   ├── ✅ U0 A clickable mockup, for your OK first          #135 alpha
    │   ├── ✅ U1 One theme file for every window                #136 alpha
    │   ├── ✅ U2 A calm header: one clean row                   #137 beta
    │   ├── ✅ U3 Dynamic layout: cards that fit the moment      #138 beta
    │   ├── ✅ U4 All 9 tabs restyled, plus Ctrl+K search        #139 alpha
    │   ├── 🔨 U5 The main screen like the approved page         #208 beta
    │   └── 👀 U6 Parallel tasks, side by side                   #209 alpha, PR #214
    │
    ├── Phase M  MINI BUDDY                          ✅ merged, PR #167 (gamma)
    │   ├── ✅ M1 Small new moves: blink, doze, happy, worried   #140 gamma
    │   ├── ✅ M2 A tiny info strip under the buddy              #141 gamma
    │   └── ✅ M3 Hover for details, click to open               #142 gamma
    │
    ├── Phase P  PARALLEL WORK YOU CAN SEE           ✅ merged, PR #168, #170 (alpha)
    │   ├── ✅ P1 Every running task as a live card              #143 alpha
    │   ├── ✅ P2 A task stack in the mini buddy                 #144 alpha
    │   └── ✅ P3 Pause or stop any task from either window      #145 alpha
    │
    ├── Phase W  WATCH TOBY WORK                     ✅ merged, PR #159, #166 (gamma)
    │   ├── ✅ W1 Natural letter-by-letter typing                #146 gamma
    │   ├── ✅ W2 The bar shows app, contact and exact words     #147 gamma
    │   ├── ✅ W3 Read it back before sending                    #148 gamma
    │   ├── ✅ W4 Toby's own little cursor on your screen        #164 gamma
    │   └── ✅ W5 One cursor per task when tasks run together    #165 gamma
    │
    ├── Phase T  TOBY TALKS FIRST                    ✅ merged, PR #160 (theta)
    │   ├── ✅ T1 Tune the chats Toby already starts             #149 theta
    │   ├── ✅ T2 A check-in after a long task                   #150 theta
    │   ├── ✅ T3 Follow up on what you told Toby                #151 theta
    │   └── ✅ T4 Small talk at natural breaks, else quiet       #152 theta
    │
    ├── Phase R  A REAL VOICE                        🔨 PR #161, #175, #210, #211, #213 merged; R4.10 waits for you
    │   ├── ✅ R1 Notice when the natural voice is missing       #153 beta
    │   ├── ✅ R2 Better pauses and emphasis                     #154 beta
    │   ├── ✅ R3 Mix two voices into your own sound             #155 beta
    │   └── 🔨 R4 The best free voice: Orpheus first, Kokoro backup #156 gamma, theta
    │       ├── ✅ R4.1 Rest only as long as Groq asks              PR #175
    │       ├── ✅ R4.2 Make the free limit last: join short sentences
    │       ├── ✅ R4.3 "Best" mode: Orpheus for moments that matter
    │       ├── ✅ R4.4 Kokoro always ready as the backup
    │       ├── ✅ R4.5 Count today's Orpheus use
    │       ├── ✅ R4.6 Short lines kept on this PC: instant, free
    │       ├── ✅ R4.7 A little emotion where it fits
    │       ├── ✅ R4.8 One-time setup and a voice picker
    │       ├── ✅ R4.9 Try Phonon 31M on this PC
    │       ├── ⬜ R4.10 A sample of every voice; Orpheus's wait for its terms
    │       ├── ✅ R4.11 Says so when the groq package is too old
    │       ├── ✅ R4.12 Phonon as an extra voice to pick
    │       └── ✅ R4.13 Hear the voices in the README                PR #212
    │
    ├── Phase MN  MALNUTRITION                       ✅ merged, PR #188, #189, #193-#197, #203; MN1.6 and MN3.5 wait for you
    │   ├── ✅ MN1 Honest answers: "done" only when Toby checked    #184 beta
    │   │   ├── ✅ MN1.1 Tool results say exactly what happened, no more
    │   │   ├── ✅ MN1.2 The AI sees each step's check: worked, failed, unknown
    │   │   ├── ✅ MN1.3 Reply guard: "I couldn't check that it worked"
    │   │   ├── ✅ MN1.4 No skill for it? "I can't do that yet", and what works
    │   │   ├── ✅ MN1.5 Says plainly when it stopped because you used the PC
    │   │   ├── ⬜ MN1.6 All tests green; you try the real requests
    │   │   └── ✅ MN1.7 Questions name the app, not the song that is playing
    │   ├── ✅ MN2 Fast: measure every wait, cut the needless ones  #185 gamma
    │   │   ├── ✅ MN2.1 Time every step of a task in toby.log
    │   │   ├── ✅ MN2.2 Show the timings on the task's card
    │   │   ├── ✅ MN2.3 Measure real jobs and list the slowest waits
    │   │   ├── ✅ MN2.4 Cut waits that keep nobody safe
    │   │   ├── ✅ MN2.5 Fewer AI round trips for common requests
    │   │   ├── ✅ MN2.6 Before and after numbers; all tests green
    │   │   ├── ✅ MN2.7 Read WhatsApp through its fast window
    │   │   ├── ✅ MN2.8 Toby's cursor, outline and pause: off at first, one switch
    │   │   └── ✅ MN2.9 A request never waits while Toby reads its own files again
    │   ├── ✅ MN3 Accurate: the right thing, the first time        #186 theta
    │   │   ├── ✅ MN3.1 Old chats don't steer new requests
    │   │   ├── ✅ MN3.2 A bare "yes" or "no" only answers Toby's last question
    │   │   ├── ✅ MN3.3 "play X by Y" opens Spotify's search for X
    │   │   ├── ✅ MN3.4 Old answers are harmless now, nothing deleted
    │   │   └── ⬜ MN3.5 All tests green; you try the real requests
    │   └── ✅ MN4 Proof: real-request checks and the docs          #187 alpha
    │       ├── ✅ MN4.1 Today's real requests in toby eval
    │       ├── ✅ MN4.2 This phase in the README tree
    │       ├── ✅ MN4.3 A lesson: what it means, how to read the timings
    │       ├── ✅ MN4.4 README ticks kept in step
    │       └── ✅ MN4.5 A read-only check of the real apps on this PC
    │
    ├── Phase 7  MORE PLATFORMS                      🔨 PR #198-#201, #205 merged; PL2.7, PL3.4 and PL4.6 wait for you; #19-#24 to do
    │   ├── ✅ PL1 App or website, whichever you have               #190 alpha, PR #198
    │   │   ├── ✅ PL1.1 The missing websites: Slack, Notion, Zoom, Google Docs and more
    │   │   ├── ✅ PL1.2 One rule for "open X": the app, else its website
    │   │   ├── ✅ PL1.3 Toby says which way it took
    │   │   └── ✅ PL1.4 This phase in the README and the docs; all tests green
    │   ├── ✅ PL2 Fewer questions                                  #191 beta, PR #201
    │   │   ├── ✅ PL2.1 Safety net first: after reading others' text, Toby asks
    │   │   ├── ✅ PL2.2 Changes run on their own, with Undo where there is one
    │   │   ├── ✅ PL2.3 Enter in a search box is a search, not a send
    │   │   ├── ✅ PL2.4 Your exact words are the OK: 3 seconds to stop it
    │   │   ├── ✅ PL2.5 Always asks: delete, pay, post, shut down, run commands
    │   │   ├── ✅ PL2.6 The AI asks back less
    │   │   └── ⬜ PL2.7 All tests green; you try it by hand
    │   ├── ✅ PL3 Spotify: the exact song                          #25 theta, PR #199, #205
    │   │   ├── ✅ PL3.1 "play X by Y" presses that song's own Play button
    │   │   ├── ✅ PL3.2 "Playing X" only if Spotify's title says so
    │   │   ├── ✅ PL3.3 "next", "pause", "what's playing?" answer from the title
    │   │   ├── ⬜ PL3.4 All tests green; you try it by hand
    │   │   ├── ✅ PL3.5 Finds the Play buttons on Spotify's real page too
    │   │   ├── ✅ PL3.6 "open Spotify and play X" works like "play X"
    │   │   └── ✅ PL3.7 "play Starboy" starts a song right away, without asking back
    │   ├── ✅ PL4 Web pages in your browser                        #192 gamma, PR #200
    │   │   ├── ✅ PL4.1 Says so when the browser doesn't share its page
    │   │   ├── ✅ PL4.2 Dropped, not needed: a visible window shares its page anyway
    │   │   ├── ✅ PL4.3 Dropped together with PL4.2
    │   │   ├── ✅ PL4.4 Goes to the tab that's already open
    │   │   ├── ✅ PL4.5 A sign-in page is your turn
    │   │   └── ⬜ PL4.6 All tests green; you try it by hand
    │   ├── Work       ⬜ GitHub  ⬜ Slack  ⬜ Notion  ⬜ Zoom
    │   ├── Microsoft  ⬜ Outlook, Teams, OneDrive
    │   ├── Google     ⬜ Drive, Docs, Sheets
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

What each item means: [Roadmap in detail](docs/learn/roadmap-details.md).

## Learn more

| Guide | About |
| --- | --- |
| [Using Toby](docs/learn/using-toby.md) | every page, example and the buddy side |
| [Safety, privacy and limits](docs/learn/safety-and-privacy.md) | what is saved, what is sent, what Toby can't do |
| [Code map](docs/learn/code-map.md) | which file does what, and where your data is |
| [Roadmap in detail](docs/learn/roadmap-details.md) | every phase, step by step |
| Lessons | [1 Foundation](docs/learn/01-foundation.md) · [2 On screen](docs/learn/02-on-screen.md) · [3 Solid base](docs/learn/03-solid-base.md) · [4 Ears](docs/learn/04-ears.md) · [5 Stronger brain](docs/learn/05-stronger-brain.md) · [6 Memory](docs/learn/06-memory.md) · [7 Search by meaning](docs/learn/07-semantic.md) · [8 The agent](docs/learn/08-toby-the-agent.md) · [9 Buddy](docs/learn/09-buddy-foundation.md) · [10 Voice](docs/learn/10-toby-s-voice.md) · [11 Helpers](docs/learn/11-handy-helpers.md) · [12 Chat](docs/learn/12-toby-starts-the-chat.md) · [13 Watch and steer](docs/learn/13-watch-and-steer.md) · [14 Any app](docs/learn/14-hands-on-any-app.md) · [15 Malnutrition](docs/learn/15-malnutrition.md) |

## Working on Toby

- An orchestrator and AI agents build Toby in parallel: see [docs/agents](docs/agents/README.md).
- The plan is on the GitHub Project board **Toby roadmap**. Every checkbox is an issue.
- Work on a branch and open a pull request into `main`. Ruff and all tests must pass before it merges.
- Never commit keys or tokens.
