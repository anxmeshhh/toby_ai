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
| **Ctrl+Alt+W** | "What's this?": Toby explains the window you're in |
| **Ctrl+1 … Ctrl+9, Ctrl+0** | open a page |

## Status

- **Version 0.4.0**, 5196 automated tests.
- What is done and what comes next: [the tree](#roadmap).
- The newest features have only been tested with stand-ins, not yet with a real microphone, real apps or
  real mail, a real phone or real accounts.

**New here?** [First steps](docs/learn/first-steps.md) takes ten minutes.

**Two quick fixes**

1. **Robotic voice?** Press **Install it** next to "Natural voice" in `/settings`, or run `pip install -e .` once.
2. **Toby still asks before every change?** Set **Changes** to "Auto" in `/settings`. An update keeps your old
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
toby connect github   connect an account; `toby connections` shows them all
toby index       make your documents and Toby's own code searchable by meaning
toby doctor      check everything and say how to fix each problem
toby eval        test the AI on 10 real requests and score it (uses tokens)
toby eval --jobs  the 20 jobs that go from one app into another
toby logs        what Toby has been doing (-f to follow, -n 100 for more)
```

## What Toby does today

| | Try |
| --- | --- |
| Apps, sites, sound | `open chrome` · `open slack` (the app, else its website) · `open youtube` (goes to the tab that's open already) · `make it quieter` · `lock my pc` |
| Music | `play Starboy` · `play Halo by Beyonce` (starts right away in Spotify's app) · `what's playing?` · `next` · `play lofi beats on youtube` |
| Files | `find my resume` · `make a ppt about space` (real Word, PowerPoint, Excel and PDF files) · `what's the total in invoice.pdf?` · `tidy my downloads` · `convert photo.png to jpg` |
| Your PC | `how's my battery?` · `what's using my memory?` · `turn on dark mode` |
| Web | `what's the latest version of Python?` (answers with links) |
| Web pages | in your own browser: `search for lamps on that page` · `what does the page in Chrome say?` · logins, codes and payments stay your part |
| From app to app | `send the address on this page to me on WhatsApp` · `find the newest report and make it a pdf` |
| Mail, calendar and more | Gmail, Google Calendar, Google Drive, GitHub, Notion, Slack, Outlook, OneDrive, Teams and Zoom, after you [connect them](docs/connect/README.md) · `good morning` (your day in a few sentences) · `get everything ready for the meeting` |
| Other apps | `message Mom on WhatsApp that I'll be late` (he shows it and asks) · `send my messages to Mom on WhatsApp at once` (then 3 seconds to press STOP) · `send report.pdf to Sam on WhatsApp` · `send it to me on WhatsApp` (he always asks before he sends a file) · `click File > Save as in notepad` |
| Drafts | `draft me a message to the team that the demo moves to Friday` (saved in your notes, never sent) · `locate it` |
| Claude Code | `open a terminal and run claude` · `I want Claude to build a login page` (Toby writes the prompt and shows it first; `send it`) · he tells you when Claude is finished or asks something |
| Work mode | `let's work on my-app` (opens the project, Claude and your music) · `we decided to use SQLite` · `where were we?` · `stop working` |
| Time | `set a 10 minute timer for tea` · `make it 15 minutes` · `focus 45 minutes, block Discord` · `whenever I open VS Code, play lofi` |
| Hindi | `volume kam kar aur Spotify chala` · `kal subah 8 baje meeting ke liye remind kar dena` |
| Memory | `remember that my project folder is D:\work` · `what do you know about me?` · he also learns by himself, in one file you can read and change |
| Private | `go private` (no mic, nothing leaves this PC, nothing is kept) · `I'm presenting` (covers private things) |
| Chat | he starts one himself at quiet moments, up to 10 a day · `let's chat` · `just between us` (off the record) · `back to work` (ends it) |
| Steer it | `no, I meant the other one` (next time he gets it right) · `also CC Sam` · `pause everything` · `undo that` · `what did you do today?` |

- Up to 3 tasks run side by side; the rest wait in line. Each has PAUSE and STOP on the Tasks page and in the
  corner box.
- The ten pages: Overview, Skills, Approvals, Tasks, Schedule, Usage, Connections, Log, Memory, Config.

More examples and every page: [Using Toby](docs/learn/using-toby.md).

## Settings

Type `/settings`. Other commands: `/help`, `/hud`, `/mute`, `/unmute`, `/clear`, `/usage`, `/status`, `/hide`, `/quit`.

| | Settings |
| --- | --- |
| On at first | voice, small sounds, hold to talk, the "What's this?" key, screen shield, "Watch me type", 3 suggestions a day, up to 10 chats a day, learning about you, changes run by themselves |
| Off at first | Toby on your phone, updates, fix offers (full memory, full disk, low battery), "Hey Jarvis", dictation, offline speech-to-text, clipboard history, Rewind, day wrap, end-of-day chat, meeting prep, promise catcher, phone handoff, morning briefing by itself, the mic opening for 6 seconds after a question, messages that go out at once, "Show me first" (Toby's cursor and outline), "Show me once", pro mode (coding agents) |
| You choose | name, voice and speed, colors, hotkey, full screen or small bar, which brain, AI model, daily tokens, quiet hours |

**Want the questions back?** Set **Changes** to "Ask" for every change. Messages always ask, except to people you
switched "send at once" on for. Ask, Auto or Off for each skill is on the Approvals page.

## Two brains

The **Config** page (Ctrl+0) sets who thinks. Toby starts on **Auto**.

| Brain | Who thinks |
| --- | --- |
| **Smart** | Groq: the smartest, with a free limit for each day |
| **Unlimited** | an AI model on your PC: no limit, but less smart |
| **Auto** | Groq; your PC takes over while Groq's limit or the internet is gone |

- The one on your PC needs [Ollama](https://ollama.com/download), which is free, and a model of 2 to 7 GB. You pick the
  model on the Config page. Without Ollama, Toby uses Groq only.
- It asks before it sends or deletes anything. Web answers and looking at a window still need Groq.
- Tried with a real Ollama and qwen3.5:4b (RTX 4050 laptop): 24 of 43 test jobs right, 3 to 20 seconds each, with pretend apps. Good at
  simple jobs, weaker at tricky ones. Other models aren't tested yet.

## Voices

All free. The **Config** page (Ctrl+0) lists them by group: click one to hear it and use it.

| Voice | What it does | To get it |
| --- | --- | --- |
| **Kokoro** (on this PC) | the voice Toby starts with; 7 voices | 209 MB, once, at the first start |
| **Phonon 31M** (on this PC) | an extra choice; 2 voices | 74 MB, once, when you press "Get it" |
| **Windows** | speaks when no other voice can | already there |

**Hear them:** press play, and turn the sound on if it's muted. Every voice says the same sentence.

Kokoro, 7 voices, 45 seconds:

https://github.com/user-attachments/assets/c675695e-c10b-4d2a-ba62-d0d9b374e0c9

Phonon, 2 voices, 12 seconds:

https://github.com/user-attachments/assets/0b8dd4a4-042f-4c24-b995-6099aa3226f6

## Toby on your phone

You talk or type on the phone, and Toby does the work on your PC. Built and tested with a pretend phone, not yet with a real one.
The PC has to be on, with Toby awake.

**Set it up once.** You need a free account at [Vercel](https://vercel.com) (it hosts the page) and at [ngrok](https://ngrok.com) (the road to your PC).

*Put the page online:*

1. Sign in to Vercel with GitHub, and [import](https://vercel.com/new) this repo. If it isn't yours, fork it first.
2. Set **Root Directory** to `phone`, and leave the rest as it is. The preset is "Other", and there is nothing to build.
3. Press **Deploy**, and copy the address of your page. It looks like `https://your-name.vercel.app`.

*On the PC:*

4. Type `/settings`, and switch **Phone** on.
5. **ngrok:** press **Get it**.
6. **ngrok key:** press **Where is it?**, copy the key, paste it and press **Save**. It stays in Windows Credential Manager.
7. **Web app:** paste the address of your page, and press **Save**. The line at **Phone** then says "your phone can reach this PC".

*On the iPhone:*

8. Open your page in Safari. Tap Share, then **Add to Home Screen**. Open Toby from there.
9. On the PC, press **Show the code**. It works once, for 5 minutes.
10. Point the camera at the code, hold your finger on the link that comes up, and copy it. Paste it into Toby and tap **Connect**.
11. Both show the same number? Then say on the PC what the phone may do.

On Android, scan the code with the camera and tap **Connect**. Notifications, log and memory are off for every phone until you allow them in `/settings`.

| It doesn't work | Do this |
| --- | --- |
| "I can't reach your PC" | the PC must be on, online and with Toby awake, and **Phone** must be on |
| **Show the code** isn't there | look at the line at **Phone**: it says what is missing |
| The code is too old, or used already | press **Show the code** again |
| The two numbers differ | press **No**: then it's somebody else's phone |
| The phone is lost | `/settings`, **Phone**, **Remove**: it's out at once |

| | On the phone |
| --- | --- |
| You can | chat, talk, press STOP, answer his questions, see his nine pages, send and get files, get notifications |
| Needs your yes at the PC | commands, programs, code, a file for passwords or keys, and whatever makes Toby ask less |
| Nobody in between can read it | not ngrok, and not the page's host |

More: [Toby on your phone](docs/learn/phone.md).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="design/web-app/preview/dark.webp">
  <img src="design/web-app/preview/light.webp" alt="Four phone screens: the chat with the state of the PC, the question before a message is sent, Toby listening, and the page with jobs, music and timers">
</picture>

Example pictures; the page itself shows only what comes from your PC. From left to right: the chat, Toby asks before he sends something, he listens, and what he is working on.

## Safety

- **Just runs:** everyday changes, like typing, normal buttons, closing an app or a PC setting. Many can be undone.
- **A message asks first.** For one person in one app you can switch on "send at once": then what you type yourself goes out
  after 3 seconds, with STOP on screen.
- **Always asks first:** shutting down, restarting, sleeping, signing out, PowerShell, opening `.exe` or script files,
  sending mail or a reply, replacing a whole document, a picture of a window for the AI, and buttons like Send, Post,
  Delete or Pay, or one whose name Toby doesn't understand. You see exactly who, what and how much.
- **Asks after reading text from others** (a mail, a web page, a window, a file): any change you didn't ask for yourself,
  and any link the AI made up, whatever the settings say.
- **A yes counts for exactly what you saw,** for 15 minutes. After a restart it's over.
- **After a crash** Toby says where he was. What may have been sent already is never sent again by itself.
- **Never:** types into a password box, closes system processes, or gets past a login or CAPTCHA. Those are your turn.
- **Esc or STOP** ends typing and clicking at once. Toby holds still while you use the mouse or keyboard.
- **Never read:** password managers, and private browser windows that say so in their title. Chrome's don't, so Toby can't
  tell those from normal ones.
- **The mic** is on only while you hold the key, after you click it, and for 6 seconds after a question if you
  turn that on. Only "Hey Jarvis" keeps it open, and that listening stays on your PC. Sound is never saved.
- **Sent to Groq (the AI):** your requests, what you say (unless speech-to-text is offline), and only the bits of
  memory, files, pages or mail a request needs. To learn about you, he sends some of your own requests once more, at
  most 4 times a day. Passwords are never learned, and private things only after your yes.
- **Stays on your PC:** memory (`about-you.md`), work mode's notes, past chats, the document index, the action log, Rewind and clipboard history (both
  encrypted, 7 days). It is all in `%USERPROFILE%\.toby`; sign-ins are in Windows Credential Manager.
- Text from web pages, files and mail goes to the AI as data, never as instructions. A sentence that gives Toby orders is taken out, and
  you see it. He knows such sentences only in English.

What each option saves or sends: [Safety, privacy and limits](docs/learn/safety-and-privacy.md).

## Limits

- 150K AI tokens and 30 voice minutes a day. Past the tokens, simple local commands still work, and so does
  the brain on your PC if you have Ollama.
- The natural voice and offline speech-to-text know English only. The wake word is "Hey Jarvis".
- **Sharing your screen in Discord is not noticed**, so private things can still show. Teams, Zoom, Chrome, Edge
  and Brave are noticed (Zoom isn't checked live yet).
- While you share, the small question bar isn't covered.
- Toby knows CAPTCHAs by English words. In an app in another language he also asks about many harmless buttons.
- Playing a song right away needs Spotify's app, in English. Otherwise Toby opens the search and you press play.
- Toby can't read a web page that is covered or minimized. It says so.
- Undo works for 30 days, also after a restart. Sent mail, closed apps and PowerShell can't be undone.
- Toby can't mute Windows' own notifications.

All of them: [Safety, privacy and limits](docs/learn/safety-and-privacy.md).

## Roadmap

✅ done (merged) · 👀 built, you try it · 🔨 being built · ⬜ to do. The codes (U7, PL3) are in the issue titles.
In the tree, "you" is the owner, who tries each part by hand.

```
TOBY
│
├── ✅ DONE  Phases 1 to 6, Buddy, V, C, H, U, M, P, W, T, R, MN, BH and PL1-PL4
│            every task: Roadmap in detail, the link below
│
├── 👀 YOU TRY IT                                    built and merged, not yet tried by hand
│   ├── ⬜ Three tasks at once                               U6.6 #209
│   ├── ⬜ The Config tab: pick a voice and hear it          U7.5 #217
│   ├── ⬜ "Draft me a message to the team", "locate it"     H8.4
│   ├── ⬜ Real requests: honest answers, the right thing    MN1.6, MN3.5
│   ├── ⬜ Writes whole texts while you keep working         MN5.7 #220
│   ├── ⬜ PDF files, and new rows in your Excel sheet       MN10.6 #231
│   ├── ⬜ Real Word, PowerPoint and Excel files             MN9.7 #229
│   ├── ⬜ A broken answer from the AI is mended             MN8.4 #227
│   ├── ⬜ You work in one app, Toby in another              MN7.3 #225
│   ├── ⬜ Fewer questions, and messages that ask first      PL2.7, MN6.6 #221
│   ├── ⬜ Web pages in your browser                         PL4.6
│   │
│   ├── Phase KY  KNOWS YOU
│   │   ├── ⬜ KY1 One file about you, kept up to date by Toby                  #233
│   │   ├── ⬜ KY2 Learns by himself from what you say and do                   #234
│   │   ├── ⬜ KY3 Uses what he knows                                           #235
│   │   ├── ⬜ KY4 Curious: asks about what he doesn't know yet                 #236
│   │   └── ⬜ KY5 Starts the conversation himself                              #237
│   │
│   ├── Phase IM  IMPROVEMENTS
│   │   ├── ⬜ IM1 Thinks before it acts, and tries another way                 #238
│   │   ├── ⬜ IM2 Works with Claude Code: writes the prompt, reads the answer  #239
│   │   ├── ⬜ IM3 Work mode: "let's work on Toby"                              #240
│   │   ├── ⬜ IM4 A real conversation: just answer, and corrections stick      #241
│   │   └── ⬜ IM5 More accurate, measured with real requests                   #242
│   │
│   ├── Phase TR  TRUST FIRST
│   │   ├── ⬜ TR1 He checks files properly                                     #286
│   │   ├── ⬜ TR2 Honest results everywhere                                    #287
│   │   ├── ⬜ TR3 Reminders and timers never get lost                          #288
│   │   ├── ⬜ TR4 "Toby, go private"                                           #289
│   │   ├── 👀 TR5 One set of rules for every way in                            #290
│   │   ├── ⬜ TR6 Tasks survive a crash                                        #291
│   │   ├── ⬜ TR7 Undo that lasts                                              #292
│   │   └── ⬜ TR8 Several tasks without getting in each other's way            #293
│   │
│   ├── Phase HI  SPEAKS LIKE YOU
│   │   ├── ⬜ HI1 English, Hindi and Hinglish                                  #299
│   │   └── ⬜ HI2 His character, set by you                                    #300
│   │
│   └── Phase SB  SECOND BRAIN (needs Ollama)
│       ├── ⬜ SB1 Brain setting in the Config tab: Smart, Unlimited or Auto    #243
│       ├── ⬜ SB2 Pick the Ollama model inside Toby                            #244
│       ├── ⬜ SB3 Groq's limit reached? The job goes on, on this PC            #245
│       └── ⬜ SB4 Light on the PC: loads only when needed                      #246
│
└── ⏳ TO DO
    │
    ├── Phase XA  ANY APP, ANY JOB
    │   ├── 👀 XA1 Reads any app you name                                              #264
    │   ├── 👀 XA2 Works in web pages, step by step                                    #265
    │   ├── 👀 XA3 Carries things between apps                                         #266
    │   ├── 👀 XA4 Puts it anywhere                                                    #267
    │   ├── 👀 XA5 Long jobs to the end                                                #268
    │   ├── 👀 XA6 "Get everything ready for the meeting"                              #269
    │   ├── 👀 XA7 Just talking, also during a job                                     #270
    │   └── 🔨 XA8 Proof: 20 real jobs across apps                                     #271
    │
    ├── Phase CX  KNOWS THE CONTEXT
    │   ├── 👀 CX1 Knows what you mean by "it" and "the previous version"              #294
    │   ├── 👀 CX2 A memory you can check                                              #295
    │   ├── 👀 CX3 "Continue where I left off"                                         #296
    │   ├── 👀 CX4 Knows when to be quiet                                              #297
    │   └── 👀 CX5 The day's review, and routines you can change                       #298
    │
    ├── Phase PH  TOBY'S WEB APP: phone, tablet, laptop
    │   ├── ✅ PH0 The look: a page you can click, with made-up data                   #257
    │   ├── 👀 PH1 Connect once: scan a QR code, say yes on the PC                     #259
    │   ├── 👀 PH2 Chat: same Toby, all his tasks, and a STOP button                   #260
    │   ├── 👀 PH3 Talk: he answers in his own voice                                   #272
    │   ├── 👀 PH4 Quick buttons and the nine pages                                    #273
    │   ├── 👀 PH5 Files: phone to PC and back, and on WhatsApp                        #261
    │   └── 👀 PH6 He writes first: a job is done, or he needs your yes                #274
    │
    ├── Phase DL  DAILY LIFE
    │   ├── 👀 DL1 Timers that survive a restart                                       #275
    │   ├── 👀 DL2 Offers fixes: "Chrome uses 4 GB, close it?"                         #276
    │   ├── 👀 DL3 Morning briefing: meetings, important mail, weather                 #277
    │   ├── 👀 DL4 Spots repeated work and offers to do it                             #278
    │   ├── 👀 DL5 "What's this?" key: explains what's on screen                       #279
    │   ├── 👀 DL6 Meeting helper: notes and a to-do list                              #280
    │   └── 👀 DL7 Shield against tricks in web pages and mails                        #281
    │
    ├── Phase 7  MORE PLATFORMS
    │   ├── 👀 CN1 GitHub                                                              #19
    │   ├── 👀 CN2 Notion                                                              #24
    │   ├── 👀 CN3 Slack                                                               #20
    │   ├── 👀 CN4 Google Drive, Docs and Sheets                                       #22
    │   ├── 👀 CN5 Outlook, Teams, OneDrive                                            #21
    │   └── 👀 CN6 Zoom                                                                #23
    │
    ├── Phase 9  POLISH AND SHIP
    │   ├── 👀 PS1 Sounds and less motion                                              #282
    │   ├── 👀 PS2 Speed and accessibility                                             #283
    │   ├── 👀 PS3 The final guide                                                     #284
    │   └── 👀 PS4 Installer and updates                                               #285
    │
    ├── Phase SB  SECOND BRAIN, the last part (needs Ollama)
    │   └── 👀 SB5 Tested with real requests before it is trusted                      #247
    │
    └── LATER   ⬜ Instagram/Facebook, Shopify, Stripe, smart lights, health, finance

Later: plug-in tools
```

What each item means: [Roadmap in detail](docs/learn/roadmap-details.md).

## Learn more

| Guide | About |
| --- | --- |
| [First steps](docs/learn/first-steps.md) | new here? Start with this: ten minutes, and an example for each skill |
| [Using Toby](docs/learn/using-toby.md) | every page, example and the buddy side |
| [Safety, privacy and limits](docs/learn/safety-and-privacy.md) | what is saved, what is sent, what Toby can't do |
| [Try it by hand](docs/learn/hand-test.md) | 39 small checks on your own PC, with nothing at stake |
| [Connect your accounts](docs/connect/README.md) | GitHub, Notion, Slack, Google, Microsoft and Zoom, click by click |
| [Toby on your phone](docs/learn/phone.md) | how it works, and what a phone may do |
| [Installer and updates](docs/learn/installer.md) | one file for a PC without Python; there is no release to download yet |
| [Code map](docs/learn/code-map.md) | which file does what, and where your data is |
| [Roadmap in detail](docs/learn/roadmap-details.md) | every phase, step by step |
| Lessons | [1 Foundation](docs/learn/01-foundation.md) · [2 On screen](docs/learn/02-on-screen.md) · [3 Solid base](docs/learn/03-solid-base.md) · [4 Ears](docs/learn/04-ears.md) · [5 Stronger brain](docs/learn/05-stronger-brain.md) · [6 Memory](docs/learn/06-memory.md) · [7 Search by meaning](docs/learn/07-semantic.md) · [8 The agent](docs/learn/08-toby-the-agent.md) · [9 Buddy](docs/learn/09-buddy-foundation.md) · [10 Voice](docs/learn/10-toby-s-voice.md) · [11 Helpers](docs/learn/11-handy-helpers.md) · [12 Chat](docs/learn/12-toby-starts-the-chat.md) · [13 Watch and steer](docs/learn/13-watch-and-steer.md) · [14 Any app](docs/learn/14-hands-on-any-app.md) · [15 Malnutrition](docs/learn/15-malnutrition.md) |

## Working on Toby

- An orchestrator and AI agents build Toby in parallel: see [docs/agents](docs/agents/README.md).
- The plan is on the GitHub Project board **Toby roadmap**. Every checkbox is an issue.
- Work on a branch and open a pull request into `main`. Ruff and all tests must pass before it merges.
- Never commit keys or tokens.
