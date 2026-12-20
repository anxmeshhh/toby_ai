# Toby

A JARVIS-style assistant that lives in your Windows terminal. You start it with a
command, talk to it in plain English, and it does things on your PC: opens apps and
sites, finds files, reports battery and memory, controls volume and media, sets
timers, takes notes, locks or shuts down the machine. It answers in text and speaks
with the built-in Windows voice.

```
toby start     boot Toby in this terminal
toby stop      shut it down (from any terminal)
toby status    running? tokens used today?
toby setup     Groq API key, your name, voice
toby autostart on | off | status   start Toby when you log in to Windows
```

## Install

Needs Windows 10/11 and Python 3.10+.

```powershell
cd toby_ai
pip install -e .        # puts the `toby` command on your PATH
toby setup              # paste a Groq key from https://console.groq.com/keys
toby start
```

`-e` (editable) means the command runs straight from this folder, so code changes
take effect the next time you run `toby start`.

## Using it

Inside Toby, just type:

- `open chrome` · `open spotify` · `open downloads` · `open github.com`
- `play lofi beats on youtube` · `search wikipedia for black holes`
- `how's my battery?` · `what's using my memory?`
- `set volume to 30` · `pause the music` · `next song`
- `find my resume` · `set a 10 minute timer for tea` · `note: call mom at 8`
- `close notepad` · `lock my pc` · `shut down` (asks first)

| Command | What it does |
| --- | --- |
| `/help` | list commands |
| `/mute`, `/unmute` | voice off or on |
| `/clear` | forget the conversation |
| `/usage` | AI tokens used today |
| `/status` | battery, CPU, memory |
| `exit` | shut Toby down |

Ctrl+C while Toby is thinking cancels that request. Ctrl+C at the prompt exits.

## Safety

- Shutdown, restart, sleep, sign out, running PowerShell, and opening `.exe`/script
  files always ask **y/N** first.
- Closing an app is graceful: it gets the chance to ask you to save.
- System processes (explorer, csrss, ...) are never closed.
- The daily AI token budget (150K, under Groq's free 200K/day) is enforced. Past it,
  local commands still work.

## Where things live

| Path | What |
| --- | --- |
| `toby/cli.py` | the `toby` command: start, stop, status, setup, autostart |
| `toby/session.py` | the life cycle: boot → listen → understand → act → respond → shutdown |
| `toby/brain.py` | Groq AI and the tool-calling loop |
| `toby/tools.py` | what Toby can do on the PC |
| `toby/ui.py` | terminal animations (rich) |
| `toby/voice.py` | Windows speech (SAPI) on a background thread |
| `toby/config.py` | settings and state in `%USERPROFILE%\.toby` |
| `docs/learn/` | how it all works, step by step |

Your API key and settings are stored in `%USERPROFILE%\.toby\config.json`, outside
the repo, so they are never committed.

## Roadmap

- [x] **Phase 1, foundation:** terminal life cycle, boot animation, Groq brain with tools, voice, start/stop/status, autostart
- [ ] **Phase 2, ears:** speech-to-text (hold a key and talk, then "Hey Toby")
- [ ] **Phase 3, memory:** remember facts about you between sessions
- [ ] **Phase 4, more skills:** weather, screenshots + vision, clipboard, window control, email/calendar
- [ ] **Phase 5, routines:** "good morning" briefings, scheduled tasks, multi-step workflows
