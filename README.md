# Toby

A JARVIS-style assistant for Windows. You wake it from the terminal, and it moves
onto your screen as a floating bar with a little pixel beetle. Talk to it in plain
English and it does things on your PC: opens apps and sites, finds files, reports
battery and memory, controls volume and media, sets timers, takes notes, locks or
shuts down the machine. It answers in text and speaks with the built-in Windows voice.

The terminal is only for `toby start` and `toby stop`. Everything else happens on
screen: **Ctrl+Space** shows or hides the bar, **Esc** hides it, drag the beetle to
move it, right-click the beetle for a menu.

```
toby start     wake Toby: checks in the terminal, then it moves on screen
toby stop      put Toby to sleep (from any terminal)
toby status    awake or asleep? tokens used today?
toby setup     guided setup again: name, AI key, voice, startup
toby autostart on | off | status   wake Toby when you log in to Windows
toby logs      what Toby has been doing (-f to follow, -n 100 for more)
```

## Install

Needs Windows 10/11 and Python 3.10+.

```powershell
cd toby_ai
pip install -e .        # puts the `toby` command on your PATH
toby start              # the first time, a short guided setup runs first
```

Run the tests with `python -m pytest`. They use a throwaway settings folder and fake
every PC action, so they never open apps or show windows.

`-e` (editable) means the command runs straight from this folder, so code changes
take effect the next time you run `toby start`.

## Using it

In the bar, just type:

- `open chrome` · `open spotify` · `open downloads` · `open github.com`
- `play lofi beats on youtube` · `search wikipedia for black holes`
- `how's my battery?` · `what's using my memory?`
- `set volume to 30` · `pause the music` · `next song`
- `find my resume` · `set a 10 minute timer for tea` · `note: call mom at 8`
- `close notepad` · `lock my pc` · `shut down` (asks first)

Or **hold the hotkey (Ctrl+Space) and just say it**, then let go. Tap the hotkey to
show or hide the bar.

| Command | What it does |
| --- | --- |
| `/help` | list commands |
| `/mute`, `/unmute` | voice off or on |
| `/clear` | forget the conversation |
| `/usage` | AI tokens used today |
| `/status` | battery, CPU, memory |
| `/settings` | name, voice, speed, model, token budget |
| `/hide` or Esc | hide the bar (Ctrl+Space brings it back) |
| `/quit` | put Toby to sleep |

## Safety

- Shutdown, restart, sleep, sign out, running PowerShell, and opening `.exe`/script
  files always ask first in the bar (Enter = Allow, Esc = Deny).
- Closing an app is graceful: it gets the chance to ask you to save.
- System processes (explorer, csrss, ...) are never closed.
- The daily AI token budget (150K, under Groq's free 200K/day) is enforced. Past it,
  local commands still work.

## Where things live

| Path | What |
| --- | --- |
| `toby/cli.py` | the `toby` command: start, stop, status, setup, autostart |
| `toby/overlay.py` | the floating bar on screen (tkinter), hotkey, animations |
| `toby/supervisor.py` | keeps the bar alive: restarts it if it crashes |
| `toby/core.py` | the assistant: simple commands, tools, asking before risky ones |
| `toby/bug.py` | the pixel beetle and its moods |
| `toby/brain.py` | Groq AI and the tool-calling loop |
| `toby/tools.py` | what Toby can do on the PC |
| `toby/ui.py` | the terminal scenes for start/stop/status (rich) |
| `toby/voice.py` | Windows speech (SAPI) on a background thread |
| `toby/config.py` | settings and state in `%USERPROFILE%\.toby` |
| `docs/learn/` | how it all works, step by step |

Your API key and settings are stored in `%USERPROFILE%\.toby\config.json`, outside
the repo, so they are never committed.

## Roadmap

Each phase goes like this: agree on the scope → build → test (automated tests, plus
you trying the bar) → write `docs/learn/NN-*.md` → commit and push → you check it →
next phase. Boxes are ticked as work lands.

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
- [x] Calmer welcome screen: greeting, live status line, rotating examples, suggestion chips, trust footer (AI connected · voice · asks before risky actions)
- [x] Guided first-run onboarding in the terminal: welcome, name, AI key (checked live), voice (with a test), startup, summary
- [x] Self-review fixes: choose the hotkey in /settings (Ctrl+Space clashes with VS Code), live re-register with fallback if taken; bar never restores onto an unplugged monitor; greetings and "who are you" answered without the AI
- [x] Learning doc: `docs/learn/02-on-screen.md`
- [ ] You try it: typing, actions, Allow/Deny, hotkey, start/stop
- [ ] Fix whatever that turns up

### Phase 3: Solid base ✅
- [x] Automated tests (pytest): core, brain with a fake Groq, tools, beetle frames, hidden bar
- [x] Settings inside the bar (`/settings` or right-click the beetle): name, voice on/off, which voice, speed, model, daily token budget
- [x] Clearer error messages: Groq timeouts, outages, unavailable models, too-long requests; Windows permission, missing file, no app for a file type
- [x] Learning doc: `docs/learn/03-solid-base.md`
- [x] Crash safety: a supervisor restarts the bar after a crash (gives up after 3 in 2 min); `toby logs` shows the log

**Phase 3+: a stronger base and brain**
- [x] Backup brain: when Groq rate-limits or is overloaded, switch to a backup model for 2 minutes instead of failing
- [x] Follow-ups: "close it" uses the conversation; "do that again" / "one more time" repeats the last request
- [x] Prompt-injection safety: tool results go back labelled as data, and the AI is told never to obey text inside them
- [x] Argument checks: tool inputs are checked against their schema; obvious slips are fixed ("5" → 5), real mistakes go back to the AI to correct
- [x] Leaner requests: older turns keep only what was said, not the tool chatter
- [x] `toby doctor`: checks Python, packages, settings, AI key/models, usage, voice, mic (incl. Windows privacy), hotkey, apps, running, autostart, recent errors; prints the fix for each problem
- [x] HUD: full-screen live dashboard (`/hud`, Dashboard chip, `toby hud`): CPU/memory/storage/battery/network/uptime panels, spinning reactor, boot scan, numbers that glide, quick-launch buttons
- [x] HUD is Toby's main screen: type or hold-to-talk inside it; replies, actions and Allow/Deny (Enter/Esc) show under the reactor; the reactor and beetle react live to Toby's mood and your voice; hotkey tap toggles it; `/settings` → Main screen switches back to the small bar
- [x] Redesign, "night pond" (not a Jarvis copy): the beetle sits still on a lily pad; ripples show its mood and your voice; fireflies drift and carry each finished action to its card. Live cards replace the stat panels: now playing, timers with countdowns, actions (found files are clickable), alerts only when they matter (battery, memory hog, disk, offline). Stats shrink to one quiet line
- [x] `toby eval`: 16 real requests against the real AI, scored on right tool, right arguments, right answer, tokens and speed (tools are fakes: nothing on the PC is touched)
- [x] Safety net: GitHub Actions (Windows) runs ruff + all tests on every push

### Phase 4: Ears (talk to Toby) ✅ (built, needs your test)
- [x] Push-to-talk: tap the hotkey = show/hide, **hold** it = talk, release = send; or click the mic in the input
- [x] The beetle listens (sound waves follow your voice), live level meter, "Listening… release to send"
- [x] Speech-to-text with Groq Whisper (`whisper-large-v3-turbo`); you chose cloud. Your words appear in quotes and run like typed text
- [x] Trust: mic only on while held, nothing saved to disk, daily voice limit (30 min), clear messages for no mic / too short / didn't catch that
- [x] Voice input on/off in `/settings`; Esc cancels while listening
- [x] Learning doc: `docs/learn/04-ears.md`
- [ ] You try it: hold the hotkey and say "open spotify"
- Skipped by choice: "Hey Toby" wake word (push-to-talk only)

### Phase 5: Memory (Toby knows *you*) ✅
- [x] "Remember that my project folder is D:\work": facts saved locally (`memory.json`, editable)
- [x] Used automatically ("open my project" just works); "what do you know about me?" / "forget …" (local, no tokens)
- [x] HUD shows what Toby remembers (Session panel); facts leave the PC only inside an AI request (capped at 1,500 chars)
- [x] Learning doc: `docs/learn/06-memory.md`

### Phase 5b: Many tasks at once + mini mode ✅
- [x] Multitasking: send a new request while others are still running ("open notes and write xyz", then "check my calendar"); up to 3 run side by side
- [x] Task list in the HUD: queued / running / waiting for your OK / done / failed, each with its own steps and answer
- [x] Cancel a task; Allow/Deny prompts from different tasks take turns, never mix
- [x] Mini mode: the HUD shrinks to a small always-on-top box (beetle + task list) so you can watch work happen while you use other apps; expand back anytime

### Phase 5c: Semantic understanding (search by meaning)
- [x] Local embeddings + vector store: private, offline, no extra cost
- [x] Memory and past chats searchable by meaning ("what did I tell you about my exam?")
- [x] App and command matching by meaning ("open the thing I write code in" → VS Code, without AI tokens)
- [ ] Toby's own project indexed: ask how Toby works
- [ ] Your documents (Documents, Desktop) indexed: find notes and files by what's in them
- [ ] HUD recall cards: related memories and files appear when you ask something

### Phase 6: Useful skills (daily driver)
- [ ] Clipboard: summarize, translate, fix what you copied
- [ ] Windows: switch to, minimize, snap, arrange, close by name
- [ ] Files: recent files, move/rename in bulk (asks first), open a project in VS Code
- [ ] Instant local answers without AI: calculator, unit conversion; weather (Open-Meteo, no key)
- [ ] Opt-in "what's on my screen?" with a vision model and a big visible indicator

### Phase 7: Proactive Toby (the JARVIS feel)
- [ ] HUD alerts: battery low, an app hogging CPU/memory ("Chrome uses 4 GB, close it?"), disk almost full
- [ ] Routines: "good morning" = briefing + your apps; custom routines in /settings
- [ ] Focus mode: block distracting sites/apps for N minutes, with a countdown ring in the HUD
- [ ] Reminders at a set time that survive restarts

### Phase 8: Polish and ship
- [ ] Installer: no Python setup needed; onboarding without a terminal
- [ ] HUD themes (cyan, amber, green), subtle toggleable sounds, reduced-motion option
- [ ] Performance (HUD under 3% CPU) and accessibility (font size, high contrast)
- [ ] Final docs: user guide + the full learning path in `docs/learn`
