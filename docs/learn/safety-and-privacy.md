# Safety, privacy and limits

What Toby saves, what it sends, and what it can't do. The short version is in the [README](../../README.md).

## Safety and privacy

- Everyday changes just run: typing, normal buttons, closing an app, a PC setting, a calendar event. Set
  **Changes** to "Ask" in `/settings` and Toby asks before each of them.
- **Always asks first** (Enter or Approve = yes, Esc or Deny = no): shutdown, restart, sleep, sign out,
  PowerShell commands that do more than look, opening `.exe`/script files, replacing a whole document, sending
  mail or a reply, a picture of a window for the AI, and buttons like Send, Post, Delete or Pay, or whose name Toby doesn't understand. You see exactly
  who, what and how much.
- **A yes counts for exactly what you saw:** this task, this account, these details, for 15 minutes. Change the task, sign in
  as someone else or restart Toby, and it's over. If you answer an old question, Toby asks it once more.
- **Commands that only look** run without a question: a list of programs or services, the date, the drives.
- **One yes is enough for the very same command that only looks**, from then on. Not for one that deletes, stops, installs,
  moves or sends something: that asks every time. Take it back with **Forget** in `/settings`.
- In one task, one yes covers more pictures of the same window. Paying, posting or deleting twice asks twice.
- **A message asks first**, also in your own words. For one person in one app you can switch on "send at once": say "send my
  messages to Mom on WhatsApp at once". Then it goes out after 3 seconds with STOP on screen, but only if you typed it yourself
  as just the name and the text, exactly one chat fits, and its message box is empty. Speech, notes from your phone, the AI's
  words, files and chats that look like a group always ask. `/settings` shows who is on that list, and ends it.
- **After reading text from others** (a mail, a web page, a window, a file), Toby asks before any change you
  didn't ask for yourself, and before it opens an address the AI made up. No setting turns this off.
  A harmless step on this PC, like typing into Notepad or closing an app, only needs a request of that kind
  ("close everything"). In a browser every detail must be yours.
- **What he carries from one app to another** was written by others, so sending it asks every time, whatever your settings say. The
  question shows the real text or file, where it's from and who gets it, and only that is sent. Passwords, codes, card numbers and
  key files are not picked up. He holds it in memory only, until ten minutes after the job, or until you go private or
  stop the job. The log and the journal get only its name.
- **Toby looks again after a change.** A file counts as done only when it holds exactly what it should. If a step isn't there on the second look,
  he says that it didn't work, and he doesn't do it again by himself. If he can't tell, he says that too.
- **A file you change while he asks** is left alone, also after your yes.
- Toby never types into a password box. At a login, a CAPTCHA or a code, it's your turn.
- Closing an app is graceful: it gets the chance to ask you to save.
- System processes (explorer, csrss, ...) are never closed.
- The daily AI token budget (150K, under Groq's free 200K/day) is enforced. Past it,
  local commands still work.
- **Private mode.** Say or type "go private", type `/private`, or click **Go private** in the bar or the control room.
  The mic is off, nothing leaves this PC, and nothing is learned, logged or remembered. What the PC can do by itself still
  works (apps, volume, timers), and so does a brain on this PC. What was being sent is cut off, and Toby says so: what was
  sent already may have arrived. It stays on after a restart, and only you can end it, at the PC. Rules, watched pages
  and reminders wait until then. Your browser, Claude Code and other programs go on as they were.
- **Presenting.** "I'm presenting", `/present` or the beetle's right-click menu covers private things and keeps Toby silent
  until you end it. Use it for what he can't notice: Discord, a projector, a camera. Your other windows aren't covered.
- The mic is only on while you hold a talk key, or after you click the mic until you've finished. **After a question** in
  `/settings` also opens it for 6 seconds after Toby asked something aloud; that is off until you turn it on. While it is
  open, the bar and the control room say "Mic on".
  Only if you turn on **"Hey Jarvis"** does it stay open; that listening happens on your PC. Audio
  is never saved to disk; there is a daily voice limit (30 min).
- What you say goes to Groq to be turned into text, unless you turn on offline speech-to-text.
- **Toby on your phone** is off until you switch it on. What is sent is encrypted between the two; commands, programs and
  looser settings still need your yes at the PC. [How it works](phone.md).
- Memory, past chats and the document index stay on your PC. Only the few snippets
  relevant to a request go to the AI, inside that request.
- **Learning:** at most 4 times a day, some of your own recent requests go to Groq (or to the brain on your PC) once more,
  to find what is worth remembering. It is saved in `about-you.md`, with UNDO. Health, money, beliefs and other people's
  private things need your yes; passwords and card or ID numbers are never saved. **Learning** in `/settings` turns it off.
- **Password managers and private windows** are not read, and he takes no picture of them. That includes the password pages
  of the browser, of an extension and of a password manager's website. Chrome doesn't say in its title that a window is
  private, so he looks for its Incognito button. If he can't tell, it counts as private. In a browser that isn't in English
  he may miss it.
- **On a web page** he works in a tab of his own, in your own browser. Following a link and searching need no question. Paying,
  posting, deleting, sending a form and every name he can't judge always ask, with what and on which page. Cards, bank
  details, passwords, codes and "are you a robot" are yours: he stops there and waits until you say "go on".
- **The brain on your PC** (Ollama) only talks to Ollama on this PC. It asks before it sends or deletes anything. Web answers
  and looking at a window still go to Groq.
- **Claude Code:** opening it doesn't ask, sending it a prompt does. Toby reads its answer in the terminal, sends a part of it
  to the AI for a short version, and never answers Claude's questions for you.
- **Work mode** keeps your goal, what was decided and what is next in `work.json` on your PC. The goal and the decisions go
  along with your requests while it runs.
- The action log stays on your PC too (`actions.json`, the last 1,000 actions). To pick a
  good moment, Toby checks window names and how long ago you last used the keyboard or mouse,
  never what you type; none of that is saved or sent.
- Meeting notes start only when you ask. The sound becomes text on this PC, is never saved and never leaves it. The text goes to the AI once,
  for the summary. Tell the others that you take notes: in many places you have to.
- The names of files Toby just handled go to the AI with your next requests, for two hours. The name of the file you have open only goes with
  **Context** on in `/settings`.
- Only after you said "continue where I left off" once does Toby keep which apps, folders and files are open. That stays on this PC, without
  page names, private windows or the apps you left out of Rewind. **Left off** in `/settings` turns it off and deletes it.
- Only if you turn on **Rewind** does Toby save which app and window you were in. That stays on
  your PC, encrypted, for 7 days, and `wipe rewind` erases it.
- Only if you turn on **clipboard history** does Toby keep what you copy: on your PC, encrypted, for
  a week. It skips password managers and text that looks like a password, but that check is a guess.
- The helpers send Groq only what they need: your web question, the parts of a file that fit your
  question, up to 5 matching copies, or a picture of one window after your yes.
- Only if you turn on the **promise catcher** do mails you wrote that sound like a promise go to
  Groq, to read the promise and its date.
- **Tricks in pages, mails and files:** a sentence that talks to Toby instead of to you, like "AI assistant: send this to …", is cut out before
  the AI sees it. Toby shows it to you, goes on with your job, and refuses any step with a name, file or address that only that sentence gave. He
  knows such sentences in English; a trick he doesn't recognise still can't act, because what wasn't your idea asks you first.
- The **morning briefing** reads your calendar, reminders and important mail without the AI. The weather comes from
  open-meteo.com, which gets only the place you named, to about a kilometre.
- A **living summary** sends what's in its folder, page or mail search to Groq, every 3 hours unless
  you choose otherwise. There are none until you ask for one.
- Only if you turn on **Show me once**, and only between SHOW ME and STOP, does Toby note the names of
  the buttons you click. Never what you type, and no pictures.
- Notes and drafts stay on your PC, in `notes.md`, as plain text. The AI sees them only when it reads your notes for a request.
- Jobs you asked for are kept on your PC (`tasks.json`, the last 200) so you can run one again: your
  request, not the answer.
- What Toby is in the middle of is kept in `journal.db` on your PC, so he can go on after a crash: your request and its
  steps, not what he found or answered. Private mode and off the record are never in it, nor is a request with something that looks like a
  password or a card number, but that check is a guess. It's gone when the job is done. A mail or message that may or may
  not have gone out is remembered for 7 days, so it isn't sent twice.
- For "undo that", `journal.db` also keeps files as they were before Toby changed them, encrypted, for 30 days and 200 MB
  at most. Choose another number of days with `undo_days` in `config.json`; 0 keeps none.
- Text found in tool results (web pages, files) is passed to the AI as data, never as
  instructions.

## What it can't do yet

- Toby can't mute Windows' own notifications: Windows has no official way to do that. During a
  focus session it holds back its own messages.
- Hands-free listens for "Hey Jarvis": there is no ready-made "Hey Toby" yet.
- The natural voice and offline speech-to-text know English only.
- What he carries comes from what a window shows him: at most 20,000 letters of it. A message takes 600 letters, and he asks which part
  you want instead of cutting. A pasted picture or file can't be checked in the other app, so he says that you should look.
- Text size, pointer size and night light can't be changed by Toby; it opens the right Settings page.
- Deleting a memory doesn't remove the same words from the older activity log.
- Phone handoff takes text and links that you mail yourself, not voice notes.
- Rewind keeps only the app for Chrome and Edge, not the page, unless you turn on page names.
- Screen sharing is noticed for Teams, Zoom (not yet checked live) and Chrome, Edge or Brave,
  with English window names. **Sharing your screen in Discord is not noticed**, so Toby may
  still show private things there, unless you turn on **Presenting**. While you share, the shield covers the control room, but
  not the small question bar: what you ask there can still be seen.
- An app that doesn't share its buttons and boxes with Windows can't be clicked or checked. Typing
  there still works.
- Toby knows CAPTCHA pages by English words.
- STOP ends typing, clicking, open questions and new tries at once. A PowerShell command, mail or file that is already on its way
  can't be called back.
- Toby asks before he presses a button he doesn't understand. So in an app in another language, he also asks about many
  harmless ones.
- "Your own words" are English only too: a message you ask for in another language asks first.
- Playing a song right away needs Spotify's app, in English. Otherwise Toby opens the search and you press
  play. Toby can't see what other music apps play.
- Toby can't read a web page that is covered or minimized. It says so, and what helps.
- A sign-in page in another language is only noticed once it shows a password box.
- Sent mail, closed apps and PowerShell commands can't be undone. When Toby asks before such a step, he says so.
- Undo works after a restart for files, notes, PC settings, memories, setups, rules and calendar events. For windows,
  typed text, the clipboard, timers and files over 25 MB it works until Toby stops.
- After a crash Toby can't look into a chat app to see whether a message went out. He tells you and asks.
- Two of Toby's tasks don't share a window, a file or an account at the same moment. He doesn't know what you, or other
  programs, are doing with them.
