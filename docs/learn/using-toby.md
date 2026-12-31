# Using Toby

Every page, more examples, and how Toby's buddy side behaves. The short version is in the
[README](../../README.md).

## What's new

- **GitHub.** "What are my open pull requests?", "any GitHub notifications?", "read owner/name#12", "make an issue in owner/name".
  You connect it once with a key you make there ([how](../connect/github.md)). He asks before he posts anything.
- **Notion.** "Find my reading list in Notion", "what does it say?", "add Dune to it". You choose which pages he sees
  ([how](../connect/notion.md)). He only adds, and asks each time.
- **Slack.** "Did anyone mention me on Slack?", "what's new in #general?", "tell Sam on Slack that I'm late"
  ([how](../connect/slack.md)). A message goes out as you, and only after your yes.
- **Google Drive, Docs and Sheets.** "Find the budget sheet in my Drive", "what does it say?", "make a Google Doc with this", "share it
  with sam@example.com" ([how](../connect/google.md)). He reads all your files, and only changes the ones he made himself.
- **Outlook, OneDrive and Teams.** "Any new mail in Outlook?", "add lunch on Friday to my Outlook calendar", "find the trip plan in my
  OneDrive", "tell Sam on Teams that I'm late" ([how](../connect/microsoft.md)). Each one is connected by itself, and he asks before he
  saves, adds or sends anything. Teams needs a work or school account.
- **Zoom.** "What's my next Zoom meeting?", "make a Zoom meeting about the trip tomorrow at 3" ([how](../connect/zoom.md)). He gives you the
  link, asks before he makes one, and invites nobody.
- **"Take notes in this meeting."** The microphone stays on until "stop the notes", and the bar shows it with a STOP button. Afterwards there is
  a file in Documents with a summary, what was decided, who does what, and all that was said. English only; with headphones he only hears you.
- **He knows what "it" is.** "Find my latest resume", "make it a PDF", "open it", "write a mail with it to Sam", "no, use the previous version".
  Two jobs at once never swap their files. Word documents become PDFs, made by your own Word. "What am I working on?" tells you.
- **"How do you know that?"** He shows the line, your own words, the day, and how sure he is. "Tell me everything about Sam" puts facts,
  reminders, projects, notes and earlier jobs together. "Forget Sam" also clears the earlier conversations about Sam, and "export your
  memory" saves it all as a file you can read.
- **From one app into another.** "Send the opening hours from this page to Sam on WhatsApp", "put this mail into a Word file",
  "add lamp.png to my report". What arrives is letter for letter what was there. He shows it, where it's from and who gets
  it, and waits for your yes. Then "send it to Alex too" works for ten minutes.
- **Your routines are yours to change.** "What does export the report do", "try it without doing it" (with its name), "remove step 2 from
  export the report", "delete the routine export the report". A routine gets everything ready and stops before Send, Submit or Pay.
- **A fuller evening review:** what got done and was checked, what you decided, what is open, and what comes tomorrow.
- **"Continue where I left off."** Apps, folders, files, browser tabs and music come back, also after a restart. What is open already
  isn't opened twice, and no command runs again. The first time you say it, Toby starts to remember; before that he keeps nothing.
- **Long jobs get finished.** Up to 24 rounds of steps for one job, and he waits up to a minute and a half for Groq instead of leaving it half done.
  If he has to stop, he says what is done and what is left. "Do the rest" goes on from there, also later that day, and never
  sends the same thing twice.
- **Talk while he works.** A chat never waits behind long jobs. "And a table at the end" changes the job you just asked for, "also open
  Spotify" is a new one, "are you done yet?" tells you how far he is, and "never mind" stops it.
- **He knows when to be quiet.** In a call nothing is said aloud, and in a full-screen game or film you only hear timers and
  answers to what you said yourself. "Don't disturb me until 5" and "you can talk again" always win. What he wants to suggest
  waits for the end of your quiet hours.
- **Small sounds** tell you that he heard you, needs your OK, or finished a long job that he doesn't read aloud. Off in calls, in
  full-screen films and games, in private mode and when he's muted. The switch is **Sounds** in `/settings`.
- **Less motion:** when "Animation effects" are off in Windows (Settings, Accessibility, Visual effects), nothing of Toby's moves by
  itself: no fading, gliding or spinning. He follows that at once, without a switch of his own.
- **Messages ask first again,** also in your own words. To skip that for one person in one app, say "send my messages to
  Mom on WhatsApp at once". Then your own typed words go out after 3 seconds, with STOP on screen. "Ask before messages to Mom" ends it.
- **He notices what you ask for again and again.** The third day you want the same thing at about the same time, he offers to do it by himself
  every day. He offers it once; say yes and it's a rule on the Automations page, with undo. Off together with Learning in `/settings`.
- **"What's this?" with one key:** press Ctrl+Alt+W on an error, a mail or any window, and he explains it simply. The box stays open, so you can
  go on asking. The text of that window goes to the AI, like when you ask in words; private windows stay closed to him. Switch it off in `/settings`.
- **Fix offers** (off until you switch them on in `/settings`): when memory is almost full, Toby offers to close the app that uses the most;
  when the disk is almost full, to empty the recycle bin; and when the battery is at 20%, to dim the screen. Nothing happens before your yes, and "no" means no for today.
- **"Good morning" gives you your day:** meetings, reminders and important mail in a few sentences. "Give me the morning briefing
  at 7:30" does it by itself. "Weather for Pune in the morning" adds the weather, from open-meteo.com, which only gets that place.
- **"Get everything ready for the meeting."** Its files, its page, who's coming, your last mails with them and your note about it,
  and the music stops. Also "for class" and "for work", by name ("the budget review meeting") and in Hinglish ("meeting ke liye sab
  ready karo"). Make it yours: "for meetings also open notion", "for meetings leave the music on". "Join the meeting" opens only
  its page. He opens links of Meet, Zoom, Teams, Webex and Whereby, and tells you when an invitation has another one.
- **Hindi and Hinglish, in the same second.** "Volume kam kar aur Spotify chala", "kal subah 8 baje meeting ke liye remind kar
  dena", "kal wala project khol de", also in देवनागरी. If a time could mean two things ("kal 8 baje"), he asks and you just say
  "subah". Anything else in Hindi goes to the AI, as before.
- **He talks the way you like.** "Keep it short", "be more formal", "no jokes", or **How he talks** in `/settings`. It never
  changes what he may do or what he asks first.
- **Fewer questions.** Everyday changes just run. What can't be taken back still asks: deleting, paying, posting, mail, shutting down, and a new PowerShell command.
  **Updated from an older version?** Toby keeps your old choice, so set **Changes** to "Auto" in `/settings`.
  **Want the questions back?** Set **Changes** to "Ask" there.
- **Say a song and it plays.** "Play Starboy" starts right away in Spotify's app, and Toby never asks which one you
  mean. Add the artist, like "play Halo by Beyonce", to get that one. Toby only says "Playing Halo by Beyoncé.", and
  only when Spotify shows it. "What's playing?" works too.
- **No second YouTube tab.** "Open youtube" goes to the tab that's open already.
- **Toby works in your other apps.** "Message Mom on WhatsApp that I'll be late" finds the chat,
  checks that it's the right one, shows you the message and sends it after your yes. "Click File > Save as in notepad"
  presses the app's own buttons.
- **You stay in control.** While Toby types or clicks, the bar shows "Toby is driving". **Esc** or STOP
  ends it at once. You can go on working: Toby uses your next short pause, puts you back in your window, and leaves logins to you.
- **You can trust "done".** Toby looks again after it makes a document, a mail or an event, and
  the task says CHECKED or NOT CONFIRMED.
- **Change your mind halfway:** "also CC Sam", "actually skip the PDF", "undo that step".
- **Off until you ask:** living summaries (a document Toby keeps up to date) and **Show me once**
  in `/settings` (you do it once, Toby repeats the clicks).
- **A natural voice (Kokoro), on your PC.** Run `pip install -e .` once after updating. The voice
  is a 209 MB download at the first start; until it's there, Toby uses the Windows voice. Pick
  another voice and hear it on the **Config** page (Ctrl+0).
- **Handy helpers:** answers from the web with links, tidy a folder, change PC settings in plain
  words, convert files, ask about one window. **Off until you turn them on:** dictation in any app
  (hold **Ctrl+Alt+D**) and clipboard history ("Copied text" in `/settings`).
- **Toby starts a chat himself**, at quiet moments: up to 10 times a day. **Starts talking** in `/settings` and on the
  CONFIG page makes it less, or turns it off.
- **Just answer.** Turn on **After a question** in `/settings`, and the mic opens for 6 seconds after Toby asked something
  aloud. The screen says so. Say nothing, and it closes again.
- **Go private.** Say it, or click **Go private**: no mic, nothing leaves this PC, nothing is kept, until you end it at the PC.
  **I'm presenting** covers private things while others see your screen.
- **Correct him.** "No, I meant the other one" fixes it now, and the next time you ask the same he gets it right.
  Saying "let's chat" always works, and "back to work" ends it at once.
- **Two brains.** On the **Config** page (Ctrl+0): Smart (Groq), Unlimited (a model on your PC, with Ollama) or Auto (your PC
  takes over while Groq's limit or the internet is gone). The Config page shows how many test jobs a model got right.
- **Toby learns about you** from your own words, says "Learned: …" with UNDO, and keeps it in `about-you.md`. You can open
  that file from the MEMORY page and change it.
- **The MEMORY page (Ctrl+9)** shows what Toby learned about you, and when. Fix it, delete it, or
  mark it as work or personal.
- **The AI now asks before it saves a fact about you.** "Remember that …" still works right away.

## Using it

Type in the box at the bottom of the screen, or **hold Ctrl+Space and say it**, then let go:

- `open chrome` · `open spotify` · `open downloads` · `open github.com`
- `open slack`: the app if you have it, else its website in your browser. Toby says which one it took.
  The same for Notion, Zoom, Outlook, Teams, Discord, Spotify, WhatsApp and Telegram. For the website
  even though you have the app, say `open slack.com`
- `open youtube`: if it's open in a tab already, Toby goes to that tab
- `play lofi beats on youtube` · `search wikipedia for black holes`
- `play Starboy` · `play Halo by Beyonce` · `open Spotify and play Halo` · `what's playing?` · `next` · `pause`
- `how's my battery?` · `what's using my memory?`
- `make it quieter` · `skip this song` · `open the thing I write code in` (understood by
  meaning, instantly, without the AI)
- `find my resume` · `find my notes about neural networks` (searches inside your files)
- `set a 10 minute timer for tea` · `add 5 minutes` · `how long is left` · `cancel the tea timer`
- `remind me in 3 days to pay the rent` · `note: call mom at 8`
- `draft me a message to the team that the demo moves to Friday` (saved in your notes, never sent), later `locate it`
  or `find my draft to the team`
- `remember that my project folder is D:\work` · `what do you know about me?` · `forget my project folder`
- `open a terminal and run claude` · `I want Claude to build a login page` (you see the prompt first: `send it`, or say what
  to change) · `tell Claude to run the tests`
- `let's work on my-app` · `we decided to use SQLite` · `block discord` · `where were we?` · `stop working`
- `make a ppt about space` · `make a pdf about software testing` (real files on your Desktop)
- `play music` · `volume 50` · `stop the music`
- `close notepad` · `lock my pc` · `shut down` (asks first)
- `undo that` · `what did you do today?` (both instant, without the AI)
- `save this as study mode`, later `study mode` · `focus 45 minutes, block Discord`
- `whenever I open VS Code, play lofi` · `wrap up my day at 6 pm`
- `what's the latest version of Python?` · `what's the total in invoice.pdf?`
- `tidy my downloads` (shows the plan first) · `turn on dark mode` · `convert photo.png to jpg`
- `let's chat` · `just between us` · `why did you say that?`
- `send report.pdf to Sam on WhatsApp` · `send it to me on WhatsApp` (he shows the file and who gets it, and waits for your yes)
- `get the address from Chrome` · `what does the Gmail tab say?` · `which links are on this page?` (while you're in another window)
- `open the shop page, search for lamps and download the price list` (in your own browser; he stops at logins and payments)
- `send the address on this page to Sam on WhatsApp` · `put what I copied into Notepad` · `mail report.pdf to sam@example.com` (with
  Gmail connected)
- `message Mom on WhatsApp that I'll be late` (asks first) · `send my messages to Mom on WhatsApp at once` · `click File > Save as in notepad`
- `keep a doc updated with my Downloads folder` · `do the report one again`
- `find me a flight, give up after 10 minutes` · `also CC Sam` · `pause everything`
- `turn on rewind`, later `what PDF did I have open yesterday at 4?` · `wipe rewind`

**Several things at once:** send a new request while others are still running. Up to 3 run
side by side; the rest wait their turn. Each one gets a number (#1, #2, #3) that is the same everywhere on the main screen.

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
  from you. A timer you set still tells you right away.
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

**Off until you switch it on:** end-of-day wrap, end-of-day chat, Rewind,
meeting prep, promise catcher, phone handoff, dictation, clipboard history, "Hey Jarvis", offline
speech-to-text and coding agents (pro mode). You'll find them in `/settings`.

### The control room

| Where | What it shows |
| --- | --- |
| Header | the ten tabs, the mic, what needs you, the clock |
| Centre | a greeting, a one-line summary, and the **core**: a segmented ring that turns faster while Toby works, with the task load (running / 3) |
| Beside the core | a **card** for each running task: its name, a bar with a piece for every step, "#1 WORKING 2/5", the step it's at, and PAUSE and STOP. A line ties it to the core, and its number circles the ring. Amber: it needs you. Red: something went wrong, and the card says what |
| Left | **Usage limits** (AI tokens, voice minutes, memory), **Timers / now playing**, **PC pulse** (CPU line, memory, disk, battery, alerts) |
| Right | **Tokens today** with a graph, the **Task roster** (a row for every task: working, queued, needs you, done; point at a row and × cancels it), **Activity** (a timestamped log of everything Toby does; found files are clickable) |
| Bottom | **Ask Toby**: what's executing, who's next in the queue, what's ready, and the input. More tasks than rows? It says "and 4 more", and a click opens the Tasks page. When Toby needs permission it becomes **Waiting on you**, with Approve and Deny |

**Pages:** the tabs in the header (or **Ctrl+1 … Ctrl+9** and **Ctrl+0**) switch between ten pages. Click a
panel's title on the overview to open the matching page.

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
| Config | every voice by group (Kokoro, Phonon, Windows): click one to hear it and use it; voice on or off, and speed |

**Your colors:** pick Cyan, Blue, Amber or Mono in `/settings`, or **custom** for any color.
Your choice is saved. A color too dark to read on black is made lighter.

**Mini mode (Ctrl+M):** a small always-on-top box in the corner, so you can watch work happen
while you use other apps. It says what Toby is doing, and how much runs and waits. Hover it for the
tasks, with PAUSE and STOP on each one, and a box to ask for more. Click the beetle to go back to full screen.

**No made-up numbers:** "2/5" shows only when Toby made a plan with 5 steps. Without a plan nobody knows how many there will
be, so it says "2 done" and shows no bar.

Prefer the small floating bar? `/settings` → Main screen.

**Ctrl+K** finds any page, setting or skill.

**Without a mouse:** Tab goes from the text box to everything you can click, and round again (Shift+Tab goes back). A light line
shows where you are; Enter or Space presses it. This works on the main screen, in the bar and in `/settings`. Esc goes back, and
Shift+F10 opens the bar's menu. A button for a question that came up only just now doesn't react at first, so a quick Enter is
never a yes by accident.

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

## Hindi without internet

| | With internet | Without internet |
|---|---|---|
| Typing the everyday commands (volume, music, apps, timers, reminders, yesterday's project) | works | works |
| Typing anything else in Hindi | the AI does it | needs a model on your PC |
| Speaking Hindi | works, with Groq's ears | doesn't work: the ears on your PC know English only |
| Toby speaking | answers these commands in English | the same |
