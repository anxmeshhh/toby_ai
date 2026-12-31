# First steps

For somebody who has never used Toby. It takes about ten minutes. You can't break anything: what can't be taken back always asks first.

## 1. Start him

You need Windows 10 or 11, Python 3.10 or newer, and a free key from [console.groq.com/keys](https://console.groq.com/keys).

```powershell
git clone https://github.com/anxmeshhh/toby_ai.git
cd toby_ai
pip install -e .
toby start
```

A short setup asks for your name and the key. The key goes into Windows Credential Manager, not into a file. The first start also downloads his
voice (209 MB) and search by meaning (about 70 MB). Something wrong? `toby doctor` says what, and how to fix it.

## 2. Talk to him

| You want to | Do this |
| --- | --- |
| say something | hold **Ctrl+Space**, speak, let go |
| type | write in the box at the bottom |
| stop everything he does with your screen | **Esc**, or STOP |
| know what's on your screen, like an error | **Ctrl+Alt+W** in that window, then ask on |
| see all his pages | type `/hud` |
| change something | type `/settings` |

## 3. Try these five

1. `open notepad`
2. `write three lines about the rain in notepad`: keep working meanwhile, he uses your next short pause
3. `set a 1 minute timer for tea`
4. `play Starboy` (with Spotify's app)
5. `undo that`, or `what did you do today?`

## 4. When he asks, and when he doesn't

- Everyday things just run. Messages, mail, deleting, paying and shutting down ask first, and show exactly who and what.
- Logins, passwords and CAPTCHAs are always your turn.
- Too many questions, or too few? **Changes** in `/settings`, or Ask, Auto and Off for each skill on the Approvals page.
- `go private`: no microphone, nothing leaves this PC, nothing is kept.

## 5. Switch these on when you want them

`Hey Jarvis` (he listens for his name), the morning briefing, dictation in any app, clipboard history, Rewind, and messages that go out at once.
All are off at first, in `/settings`. Gmail and Google Calendar: the Connections page.

## Everything he can do

One example for each skill. The names are the ones on the Skills page.

| Skill | Say |
| --- | --- |
| **Apps and windows** | |
| open app | `open spotify` |
| close app | `close notepad` |
| window control | `put chrome on the left` · `minimize this` |
| type into | `write a letter to my landlord in notepad` |
| click button | `click File > Save as in notepad` |
| read window | `what does this page say?` · `get the address from Chrome` |
| look at window | `what does the chart in this window show?` (he asks first) |
| window setup | `save this as study mode`, later `study mode` · `continue where I left off` |
| pc setting | `turn on dark mode` |
| system status | `how's my battery?` |
| media keys | `volume 30` · `next song` |
| play song | `play Halo by Beyonce` |
| power | `lock my pc` |
| run command | `show my IP address in PowerShell` (he shows the command first) |
| **Files** | |
| find files | `find my latest resume` |
| open path | `open my downloads` |
| ask file | `what's the total in budget.xlsx?` (PDF, Word, Excel, PowerPoint, text) |
| desktop doc | `make a ppt about space` · `add tea 40 to the costs sheet` |
| convert file | `make report.docx a pdf` · `convert photo.png to jpg` |
| tidy folder | `tidy my downloads` (he shows the plan first) |
| living doc | `keep a doc updated with my Downloads folder` |
| put file | `paste lamp.png into telegram` |
| search knowledge | `find my notes about neural networks` |
| **Messages, mail and dates** | |
| message contact | `message Mom on WhatsApp that I'll be late` |
| send file | `send report.pdf to Sam on WhatsApp` |
| send to phone | `send me my resume` (say it on your phone) |
| reply here | `reply saying I'll come at 6` (in the chat you have open) |
| compose | `write a mail to my teacher that I'm ill` (he fills it in, you send it) |
| meeting info | `get everything ready for the meeting` |
| **From one app into another** | |
| hold part | `send the opening hours from this page to Sam on WhatsApp` |
| clipboard | `summarize what I copied` |
| clips | `find the address I copied this morning` |
| rewrite selection | mark some words, then `make this more polite` |
| **Web** | |
| open web | `search youtube for lofi` |
| web answer | `what's the latest version of Python?` |
| web page | `open the shop page, search for lamps and download the price list` (in your own browser; logins and paying stay yours) |
| **Time and plans** | |
| set timer | `remind me in 2 hours to call the bank` |
| focus | `focus 45 minutes, block Discord` |
| automation | `whenever I open VS Code, play lofi` |
| watch | `tell me when the download is done` |
| plan | nothing: for a longer job he shows the steps, and you say yes once |
| **What he knows** | |
| memory | `remember that my exam is on Friday` · `how do you know that?` |
| notes | `take a note: buy milk` · `draft me a message to the team` |
| **For programmers** | |
| vscode open | `open my-app in VS Code` |
| open claude | `open a terminal and run claude` |
| claude prompt | `I want Claude to build a login page` |
| tell claude | `tell Claude to run the tests` |
| coding agents | `build a login page with 3 agents` (needs pro mode) |

He also does whole jobs in one sentence: `find my latest resume, make it a pdf and send it to Alex on WhatsApp`.

**Not sure?** Ask him: `what can you do?` More examples and every page: [Using Toby](using-toby.md). What is saved and sent:
[Safety and privacy](safety-and-privacy.md).
