# Code map

Which file does what, and where your data is.

## Where things live

| Path | What |
| --- | --- |
| `toby/cli.py` | the `toby` command |
| `toby/supervisor.py` | keeps Toby alive: restarts it if it crashes |
| `toby/overlay.py` | the on-screen app: the small bar, hotkey, hold-to-talk, Allow/Deny |
| `toby/office.py` | real Word, PowerPoint, Excel and PDF files, from a text; new rows in an Excel sheet |
| `toby/canvas.py` | the main screen's canvas: only what changed is painted again |
| `toby/hud.py` | the control room (main screen), its header and tabs, and mini mode |
| `toby/hud_pages.py` | the other pages: Skills, Approvals, Tasks, Schedule, Usage, Connections, Log, Memory, Config |
| `toby/theme.py`, `toby/finder.py`, `toby/cursor.py` | colours, fonts and sizes for every window; the Ctrl+K search; Toby's own small cursors |
| `toby/tasks.py` | several requests at once: queue, running, cancel |
| `toby/buddy.py` | when Toby may speak up, suggestions, undo and the action log |
| `toby/setups.py`, `toby/recipes.py`, `toby/wrap.py`, `toby/rewind.py` | saved window setups, learned jobs, end-of-day wrap, Rewind |
| `toby/automations.py`, `toby/focus.py`, `toby/coding.py` | "whenever X, do Y", focus sessions, Claude Code |
| `toby/meetings.py`, `toby/promises.py`, `toby/handoff.py`, `toby/reminders.py`, `toby/timers.py` | meeting prep, promise catcher, phone handoff, saved reminders and timers, timers by words |
| `toby/door.py`, `toby/lock.py`, `toby/phones.py`, `toby/phone_pages.py`, `toby/phone_files.py`, `toby/ngrok.py` | Toby on your phone: the door, the encryption, which phones may do what, the way there ([how it works](phone.md)) |
| `toby/minutes.py` | meeting notes: speech to text on this PC, then a summary and a to-do list |
| `toby/install.py`, `installer/build.py` | the one file that installs Toby on a PC without Python ([how it works](installer.md)) |
| `toby/updates.py` | looks for a new Toby once a day, when you switched that on, and installs it after your yes |
| `toby/things.py` | what "it" and "the previous version" are, per job; "what am I working on?" |
| `toby/push.py` | notifications on your phone: "a job is done" or "he needs your yes", and nothing else |
| `toby/sources.py` | "how do you know that?", everything about one person or project, and the memory as a file |
| `toby/routines.py` | your routines: look, try without effect, change, delete; stops before anything that sends |
| `toby/leftoff.py` | "continue where I left off": what was open last time |
| `toby/moments.py` | when he is quiet: a call, a game, or because you said so |
| `toby/tricks.py` | finds sentences in pages, mails and files that try to give Toby orders, and keeps them out of the job |
| `toby/habits.py` | the third time you ask for the same thing at the same time, he offers a rule for it |
| `toby/fixes.py` | offers to fix the PC: an app that fills the memory, a full disk, a low battery |
| `toby/sounds.py` | small sounds, made in code: he heard you, needs your OK, a long job is ready |
| `toby/morning.py` | the morning briefing: calendar, reminders, important mail, weather |
| `toby/get_ready.py` | "get everything ready for the meeting", for class and for work |
| `toby/manner.py` | how he talks: short or long, relaxed or formal, jokes |
| `toby/hinglish.py` | everyday commands in Hindi and Hinglish, without the AI |
| `toby/steps.py`, `toby/verify.py`, `toby/details.py`, `toby/limits.py` | how each step ended, the second look, the exact details in a question, limits per task |
| `toby/journal.py`, `toby/survive.py`, `toby/ways.py` | what a task is doing, saved before it does it; "this is where we were" after a crash; undo that lasts |
| `toby/carry.py` | what a job took from one app for another one: "[[item 1]]", put into a later step letter for letter |
| `toby/claims.py` | two tasks never use the same window, file or account at once |
| `toby/work.py` | work mode: "let's work on my-app", the goal, what was decided, what is next |
| `toby/polite.py`, `toby/orchestrator.py` | drops "pls", "can you" and the like; whether your words are a new job or change a running one |
| `toby/timing.py` | where a task's time goes |
| `toby/living.py`, `toby/history.py`, `toby/away.py` | living summaries, "do that again", while you were away |
| `toby/driving.py`, `toby/uia.py`, `toby/buttons.py` | whose turn it is on the keyboard, STOP; reading and pressing an app's buttons; which buttons ask first |
| `toby/apps/`, `toby/showme.py` | messengers by name, one song in Spotify and ready-made recipes; show me once |
| `toby/trust.py` | whose idea a step was: your own words, or text from others |
| `toby/browser.py` | goes to a site's tab if it's open already, shows another tab for a moment |
| `toby/reading.py`, `toby/webpage.py` | reads a window, page or tab you name; a job with several steps on a web page |
| `toby/chat.py` | casual chat: when Toby starts one and what he says, remarks, easy outs, off the record, "why did you say that?" |
| `toby/web.py`, `toby/tidy.py`, `toby/pc_settings.py`, `toby/filework.py`, `toby/looking.py` | web answers, tidy a folder, PC settings, jobs on whole files, one window's picture |
| `toby/private.py`, `toby/shield.py` | private mode and the one gate for everything that leaves the PC; covering private things on the screen |
| `toby/dictate.py`, `toby/clips.py` | dictate anywhere, clipboard history and snippets |
| `toby/core.py` | the assistant: local commands, tools, asking before risky ones |
| `toby/brain.py` | Groq AI, the tool-calling loop, backup models |
| `toby/second.py` | the second brain: a model on your PC, with Ollama |
| `toby/tools.py` | what Toby can do on the PC |
| `toby/ears.py` | recording and speech-to-text (Groq Whisper) |
| `toby/turn.py`, `toby/wake.py`, `toby/moonshine.py` | end of a sentence, "Hey Jarvis", offline speech-to-text |
| `toby/voice.py` | speaking, on a background thread, with the Windows voice (SAPI) as backup |
| `toby/kokoro.py`, `toby/phonon.py` | the two natural voices on your PC (`toby/orpheus.py`, Groq's expressive one, is switched off) |
| `toby/memory.py` | facts about you (`about-you.md`) and past chats, work and personal apart |
| `toby/learn.py` | learns about you from your own words and habits, asks first about private things |
| `toby/semantic.py` | local embeddings and the vector store (search by meaning) |
| `toby/intents.py` | common commands understood by meaning, without the AI |
| `toby/knowledge.py` | indexing your documents and Toby's own code |
| `toby/doctor.py`, `toby/evals.py` | `toby doctor` and `toby eval`. Run `toby eval` before and after a change to what the AI is told; when it says "worse than before", the change doesn't go in |
| `toby/onboarding.py`, `toby/ui.py` | first-run setup and the terminal scenes |
| `toby/bug.py`, `toby/widgets.py` | the beetle (small bar only) and bar widgets |
| `docs/learn/` | how it all works, step by step |

Your settings and data live in `%USERPROFILE%\.toby`, outside the repo, so they are never
committed: `config.json` (settings, API key), `about-you.md` (what Toby knows about you, yours to edit) with `about-you.json`,
`vectors/` (search index), `usage.json` and `usage_history.json` (tokens per day and model),
`decisions.json` (your Allow/Deny answers), `actions.json` (what Toby did), `buddy.json`
(today's suggestions), `chat.json` (when Toby last started a chat), `voice/` (voice models), `setups.json`, `recipes.json`, `corrections.json` ("no, I meant …"), `automations.json`, `work.json` (work mode), `rewind/` (encrypted), `tasks.json` (past jobs), `journal.db` (unfinished jobs, and files from before a change, encrypted), `living.json` (living summaries),
`phones.json` and `phone_log.json` (your phones, and when they did something), `ngrok/`,
`notes.md`, `toby.log`.
