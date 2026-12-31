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

**Measured without your hands** (pretend skills, real small language model, plugged-in laptop that was busy with other tests, 110 commands):
from your sentence to the start of the action half of them take 1 ms, 95 of 100 at most 10 ms, and the very first one after a start about 1 s.
While nothing happens (60 seconds, on a hidden screen, i5-13450HX, plugged in) the small bar uses 0.0% of the processor and the full screen 0.6%.
Run it yourself: `TOBY_REAL_MODEL=1 python -m pytest tests/test_local_speed.py -s`.

## 5. New: context, long jobs and meetings

| # | Say or do | It works when | Result |
| --- | --- | --- | --- |
| 24 | Put two Word files `toby resume 1` and `toby resume 2` in `toby-test`. `find my latest toby resume`, `make it a pdf`, `open it` | the newer one becomes a PDF that looks the same, and opens. Word itself never appears | 🧪 |
| 25 | `no, use the previous version` | he takes the older one | 🧪 |
| 26 | `continue where I left off` once (it switches on). Work for ten minutes, restart the PC, say it again | your windows, files and tabs are back in their places, nothing twice | 🧪 |
| 27 | Join a test call with yourself, then ask him something | he answers on the screen only | 🧪 |
| 28 | `take notes in this meeting`, talk for two minutes in English, `stop the notes` | the bar showed the microphone, and the file in Documents has a summary, a to-do list and your words | 🧪 |
| 29 | `how do you know where I live?` after you told him | your own words and the day | 🧪 |
| 30 | Give him a long job, and chat with him meanwhile | he answers at once, and the job goes on | 🧪 |
| 31 | `close notepad`, `minimize this`, `take a note: test` | at once, without the AI | 🧪 |

## 6. New: every day, accounts and your phone

| # | Say or do | It works when | Result |
| --- | --- | --- | --- |
| 32 | Press **Ctrl+Alt+W** in any window | he explains what's in it, and you can go on asking | 🧪 |
| 33 | Go through `/settings` with Tab, Enter and Space only | you see where you are, and every button works | 🧪 |
| 34 | `toby connect github` in a terminal, with [the steps](../connect/github.md). Then `what are my open issues?` | he lists them. Posting asks first | 🧪 |
| 35 | Connect your phone: [the steps](../../README.md#toby-on-your-phone) | both show the same 4 digits, and it only gets in after your yes | 🧪 |
| 36 | On the phone: `open notepad`, once typed and once said | it opens on the PC, and the answer is on the phone | 🧪 |
| 37 | Send a photo from the phone. Then say `send me` and the name of a file on the PC | the photo is in Downloads, "From your phone". The file comes after your yes | 🧪 |
| 38 | Switch notifications on (for that phone in `/settings`, then on the phone), close the page, and let a job end | the phone says that a job is done, not which one | 🧪 |
| 39 | Press **Remove** for that phone in `/settings` | it's out at once | 🧪 |

**Found something?** Tell what you said, what he did and the time. Leave out private words: this repo is public.
