# Try it by hand

The tests in this repo use pretend apps, so only you can see whether Toby really works on your PC. This list does that,
with nothing at stake: a throwaway folder, an empty Notepad, and WhatsApp only to **yourself**.

**Results:** ✅ live (you saw it work) · ❌ failed (note what you said and what he did) · 🧪 simulated (only the tests ran) · ⬜ untested.
Everything starts at 🧪. A row is only done at ✅.

**Before you start:** `git pull`, then `toby stop` and `toby start`. Make a folder `toby-test` on your desktop. Close what you don't want touched.

## 1. Trust

| # | Say or do | It works when | Result |
| --- | --- | --- | --- |
| 1 | `make a note called test: hello` · then `add world to test` | he says it's checked, and the note has both lines | 🧪 |
| 2 | `make a ppt about tea` | a real PowerPoint file opens | 🧪 |
| 3 | `set a 2 minute timer`, then `toby stop` and `toby start` | the timer still rings, once | 🧪 |
| 4 | `remind me in 3 minutes to stretch`, close Toby, start him after 5 | he tells you that you missed it, once | 🧪 |
| 5 | `go private`, then ask `what's the latest version of Python?` | he refuses, the mic is off, and the log has nothing about it | 🧪 |
| 6 | End private mode in the bar | he works as before | 🧪 |
| 7 | Rename a file in `toby-test` by asking, restart Toby, `undo that` | the old name is back | 🧪 |
| 8 | Give him a job with three steps, end `python` in Task Manager after the first, start him again | "This is where we were", and no step is done twice | 🧪 |

## 2. Messages (only to yourself)

| # | Say or do | It works when | Result |
| --- | --- | --- | --- |
| 9 | `send me hi on WhatsApp` | he shows chat and text, and sends only after your yes | 🧪 |
| 10 | The same, but press **No** | nothing is sent, and the box is empty | 🧪 |
| 11 | Leave half a message in the box, then ask again | he leaves your text alone and says so | 🧪 |
| 12 | Press **Esc** while he types into Notepad | he stops at once | 🧪 |

## 3. Every day

| # | Say or do | It works when | Result |
| --- | --- | --- | --- |
| 13 | `volume kam kar aur Spotify chala` | both happen, without the AI | 🧪 |
| 14 | `kal subah 8 baje meeting ke liye remind kar dena` | the reminder is for tomorrow, 8:00 AM. Delete it after | 🧪 |
| 15 | `good morning`, before noon | your day in a few sentences, and it's right | 🧪 |
| 16 | Make a test meeting with a Meet link, then `get everything ready for the meeting` | the page opens, the music stops, and he never presses Join | 🧪 |
| 17 | `play Halo by Beyonce` | the right song starts in Spotify | 🧪 |
| 18 | Write in one app while he fills in Notepad | your words stay yours, his land in Notepad | 🧪 |
| 19 | `write "one two three" in notepad` and `open youtube`, right after each other | both are done, and neither text is mixed up | 🧪 |

## 4. How fast and how light

Say each five times. Write down your PC, battery or plugged in, and the slowest one.

| # | What | Goal | Result |
| --- | --- | --- | --- |
| 20 | `mute`, `what time is it?`, `open notepad` | he reacts within 0.2 seconds | ⬜ |
| 21 | You stop talking, until he shows that he heard you | 0.5 seconds | ⬜ |
| 22 | Esc, until he stops | 0.15 seconds | 🧪 |
| 23 | Leave him alone for 10 minutes, look at Task Manager | under 2% of the processor | ⬜ |

**Found something?** Tell what you said, what he did and the time. Leave out private words: this repo is public.
