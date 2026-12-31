# Toby on your phone

You open Toby's web app on your phone, type, and Toby on your PC does it. This page is about the PC's side: how the
phone gets in, what it may do, and exactly what both sides send. The page itself is in `phone/`.

```
phone ── the web app ──► ngrok ──► 127.0.0.1 on your PC ──► the lock ──► the same Toby as at the PC
        encrypted all the way: ngrok and the page's host only carry it
```

| File | What it does |
|---|---|
| `door.py` | the door: who gets in, what each message does, what the phones are told |
| `lock.py` | the encryption |
| `phones.py` | your phones: name, what each may do, when it was here, the log |
| `phone_pages.py` | what each page shows |
| `ngrok.py` | fetches, starts and stops ngrok |

## Switching it on

Everything is in `/settings`, under **Phone**. It's off until you press it.

1. **ngrok:** press **Get it**. It comes from ngrok's own site, and Toby keeps it only if Windows says that ngrok signed it.
2. **ngrok key:** make a free account at ngrok, copy the key, paste it there. It goes to Windows Credential Manager.
3. **Web app:** the address where you published the page.
4. **New phone:** press **Show the code**, open its link on your phone, look whether both show the
   same 4 digits, and say on the PC what that phone may do.

Click by click, with Vercel and the iPhone: [the guide](../../README.md#toby-on-your-phone).

## What a phone may do

Each phone has its own switches: **see jobs**, **ask for things**, **send and get files**, **see log and memory**,
**get notifications**.
A new phone only sees jobs, unless you pick more. Log, memory and notifications are off for every phone until you switch them on in
`/settings`: they aren't offered while it connects. **Remove** ends its line at once, and its key opens nothing any more.

- What you ask from the phone always asks before it sends something to somebody. Your answer on the phone counts, once.
- **Only a yes at the PC** counts for: commands, starting a program or a script, Claude Code, typing into a terminal, and
  anything that makes Toby ask less. The phone then says "I need your yes at the PC for that."
- STOP at the PC and a no at the PC win over the phone.
- Off the record, or in private mode, the door is shut. You can't end that from the phone.
- The phone may start a protection, like "go private" or "I'm presenting", but never end one. "I'm done presenting", "turn on
  Rewind", or "go on" while Toby waits for you to log in: he says that you have to do that at the PC.
- "You can talk again" ends the quiet only at the PC. "Don't disturb me" from the phone can make it longer, never shorter.
- "Continue where I left off" opens your windows at the PC like any job that opens something, with the permission of `window
  setup`. The first time, when Toby starts to remember what is open, has to be at the PC.
- Without **see log and memory** a phone doesn't get them in words either: "what do you know about me", "tell me everything
  about Sam", "how do you know that?", "export your memory", "what am I working on?", "what have you done today?" and "wrap up my
  day". Toby says that this phone may not see that, and where you can allow it. It may still say "remember …" and "forget …".
  **A known limit:** for an answer the AI may still use what Toby knows about you, so a fact can turn up in one. Take **ask for
  things** away from a phone that must not hear any.
- A job from the phone stays one when Toby restarts in the middle of it.
- **Phone log** keeps when a phone did something, never what was in it.

## The lock

The QR code is a link: `<page>#c=<code>`. What comes after `#` is never sent to a web server. The code is base64url of

```json
{"v": 1, "door": "wss://…", "id": "…", "key": "…"}
```

Its key is 32 random bytes. It works once, for 5 minutes, and only to ask you whether this phone may come in. With your yes
the phone gets a key of its own.

Every connection starts with two open frames of text, and everything after that is encrypted:

| # | Who | What |
|---|---|---|
| 1 | phone | `{"v": 1, "id": …, "kind": "pair" or "phone", "n": 32 random bytes}` |
| 2 | PC | `{"v": 1, "n": 32 random bytes}` |
| 3 | phone | the first encrypted frame: `ping`, or `hello` with kind `pair`. It shows that the phone has the key |
| 4 | PC | only now: `state`, the jobs, the last answers and the open questions |

- Two keys, one per direction: HKDF-SHA256 of the shared key, salt = phone's `n` + PC's `n`, info `toby phone to pc` or
  `toby pc to phone`, 32 bytes each.
- A frame is AES-256-GCM of JSON in UTF-8. The nonce is the number of the frame in that direction, from 0, as 12 bytes,
  big-endian. It isn't sent. A frame that was changed, repeated, left out or comes from an older connection doesn't open, and
  then the line closes.
- **The check number:** while a new phone waits for your yes, both sides show the same 4 digits. If somebody else scanned
  your code first, the numbers differ, and you press No. It's HKDF-SHA256 of the QR code's key, salt = phone's `n` + PC's `n`,
  info `toby check`, 4 bytes, read as a big-endian number, modulo 10000, with zeros in front.
- While the PC asks you about a new phone (at most 2 minutes), that phone sends nothing: a second frame ends it.
- Bytes in JSON are base64url without `=`.
- `tests/phone_example.json` has one made-up connection with all keys and frames. Both sides are tested with it.

Whoever isn't let in only sees the line close, whatever was wrong. Five wrong tries in 10 minutes: no new phone gets in for
10 minutes. Your phones don't notice, also when they have to connect again, so a stranger can't lock you out. Of the lines
that haven't shown a key yet, only the 10 newest stay. One frame is at most 1 MB; a phone has at most 3 lines (the oldest
makes room) and 60 messages a minute (STOP always goes through). After 30 minutes a line closes, and the phone
connects again with fresh keys.

## What they say

Every message is `{"t": kind, …}`. A kind that isn't here is answered with `error`.

**The phone**

| Kind | With | Needs |
|---|---|---|
| `hello` | `name`: only when pairing | |
| `ping` | | |
| `ask` | `id`: a new one per request, up to 64 characters; `text`: up to 4,000; `at`: when you pressed Send, in seconds, **in the PC's time**; `sound`: true if he should say the answer on the phone | ask |
| `stop` | `job`; or `voice`: true, and he stops talking on this phone while the job goes on | ask |
| `answer` | `q`, `yes`: true or false | ask |
| `voice` | one part of what you say: `id`: a new one per request, like for `ask`; `i`: 0, 1, 2, …; `data`: the sound; `last`: true or false; and with the last part `at`: when you let go, in the PC's time, and `sound` as in `ask` | ask |
| `page` | `name`: which one | jobs; private for `Log` and `Memory` |
| `file` | to send one: `id`: a new one per file, `name`, `size` in bytes. When you have one of his: its `id` and `got`: true | files |
| `part` | a piece of the file you send: `id`, `i`: 0, 1, 2, …, `data` | files |
| `push` | nothing: "how do I switch notifications on?"; or `endpoint`, `p256dh`, `auth` of the subscription: on; or `on`: false: off | push |
| `do` | `what`: `permission`, with `skill` and `to`: `ask` or `off`; or `what`: `mute` | ask |

**The PC**

| Kind | With |
|---|---|
| `state` | `busy`, `locked`, `now`: the PC's time in seconds, `can`: what this phone may do (only after connecting and when you change it) |
| `job` | `id`, `title`, `step`, `status`: queued, running, waiting, paused, done, failed or cancelled |
| `said` | `id`: the one of the `ask` or `voice`, `who`: `toby` for his answer, `you` for what he understood when you talked, `text`, `job`: its id, or `""` |
| `question` | `q`, `title`, `text`: all the details, one per line, `to`: who gets it, or `""` |
| `question_gone` | `q`: answered, here or there, or not needed any more |
| `paired` | `id`, `key`: for kind `phone` from now on. Then the line closes |
| `voice` | his voice, a sentence at a time: `id`: of the `ask` or `voice` it answers, `data`: the sound, `rate`: how many numbers a second, `last` |
| `page` | `name`, `rows`: see below |
| `file` | about yours: `id`, and `ready`: true, now send the parts, or `saved`: the name it has on the PC. His: `id`, `ask`: the request it answers, `name`, `size` |
| `part` | a piece of his file: `id`, `i`: 0, 1, 2, …, `data` |
| `push` | `key`: this PC's public key, for `applicationServerKey`; `on`: whether notifications are on for this phone |
| `error` | `id`: of the `ask`, `voice` or `file`, `push`, the name of the `page`, or `""`; `text`: for you to read |
| `pong` | `now` |

What the page has to do:

- Work out the PC's time from `now`, and use that for `at`. The PC does nothing that is older than a minute, or from before
  Toby started. So a phone without a connection says so, and never sends an old message by itself.
- Take the newest `said` per `id` and `who`: after a reconnect the last 20 come again.
- A job's id starts with a part that is new each time Toby starts. When that part changes, forget the older jobs.
- After a reconnect, take away the questions that didn't come again.

### When you talk

- The sound is 16-bit numbers, little-endian, one channel, 16,000 a second, without a header. At most 60 seconds, in parts of
  at most 600,000 bytes (about 18 seconds). A part every few seconds, sent while you still talk, is quickest.
- The PC understands it like what you say into its own microphone: at Groq, or on the PC if you chose that in `/settings`. The
  sound is never saved, on the phone neither.
- First `said` with `who: "you"` shows what was understood. Then it runs like an `ask` that you *said*: a "send at once" that
  you allowed for typing at the PC never counts for it.
- One after the other: what comes while the PC still listens to the one before gets an `error`. When the line breaks while you
  talk, start again from part 0 on the next line.

### When he talks

- Only the phone that asked hears him, and only if it sent `sound: true` with that request. At the PC an answer for the phone is
  never said aloud.
- The voice is the one he has at the PC. Only Orpheus stays there, and Kokoro steps in: a phone answer uses nothing of its
  small daily limit. All of it is made on the PC.
- The sound is 16-bit numbers, little-endian, one channel, `rate` a second (24,000 or 22,050). Play the parts in the order they
  come; a long sentence comes in more than one. `last: true` ends that answer. When there is nothing to hear, because his
  voice is off, it comes alone: `data: ""`, `rate: 0`.
- He says about two minutes at most; all of the text is in `said`. After a break in the line the sound doesn't come again.
- When you touch the screen, stop the sound yourself at once and send `stop` with `voice: true`. A part 0 of `voice` and a new
  `ask` stop him as well. What was on its way still comes, so leave out sound for an `id` from before that.
- Hands-free is the page's work: it listens for when you start and when you're done, and sends each of them as `voice`.
- Mute at the PC is for the room, so it doesn't count for the phone.

### Files from the phone

- At most 25 MB (25,000,000 bytes), one at a time: a new `file` ends the one before. Parts of at most 600,000 bytes.
- Wait for `ready` before the first part. The first file of a phone needs a yes at the PC, so that can take up to two minutes; tell
  him to look at the PC. After that yes it comes at once.
- `saved` means that all of it is on the PC: in Downloads, in the folder "From your phone". It gets a safe name there, and
  never takes the place of another file. "Undo that" takes it away again.
- Only documents, pictures, sound, video and zip files. Whatever can run gets an `error`, also under another name. Windows
  marks each one like a download, so Word opens it without its macros. Toby never opens one by himself.
- When the line breaks, send `file` again with the same `id`: `saved` comes at once if it was there already, else start
  again from part 0.

### Files from the PC

- "Send me my resume" and "write a report on black holes and send it to me". A file with that word in its name needs no AI.
- He asks each time, with the name and the size, on the phone and at the PC. It goes only to the phone that asked.
- A file that looks like passwords or keys, by its name or kind (`passwords.txt`, `.env`, `.pem`), needs your yes at the PC.
  From a phone he doesn't read it out, convert it or send it to somebody either.
- He only takes a file that you name in that very request, or one he just made for it. Otherwise he asks for the name.
- First `file`, then the parts. When you have `size` bytes, send `file` with `got`: true. Only then does he say "Sent". An
  `error` with that `id` means: throw away what came.
- Show it in the chat, under the request `ask`. Open it only when it's pressed.

### Notifications

For when the phone is in your pocket. There are two, and nothing else: "a job is done" and "he needs your yes".

- **Off until you switch them on twice:** at the PC, in `/settings` under Phone, with **get notifications**; then on the phone. On
  an iPhone the page has to be on the Home Screen (iOS 16.4 or newer).
- The page sends `push` without more, uses `key` to subscribe (`userVisibleOnly: true`), and sends back `endpoint`, `p256dh`
  and `auth`. To switch off: unsubscribe, then `push` with `on`: false. Switched off at the PC, it's over at once.
- The service worker gets `{"k": "done"}` or `{"k": "yes"}`, with spaces behind it. It always shows a notification, with these
  words and nothing else: "Toby: a job is done" or "Toby needs your yes". A press opens the page, which gets the rest from the PC.
- When: a job from the phone, if the page is closed or it took 20 seconds or more. A question for the phone, if the page is
  closed or nobody answered for 20 seconds. A job from the PC only when it took that long and you left the PC (locked, or two
  minutes without a key), and only for a phone that may **see jobs**. Never for anything private or off the record.

**What leaves the PC:** one small message to the push service of the phone's maker: Apple, Google, Mozilla or Microsoft, and
no other address. It holds no name, no title and no text. Whether it's "done" or "yes" is encrypted, and only your phone has the
key; both are equally long. The service can see that something came, when, for which subscription, your PC's internet address,
and a key that says it's the same PC as last time. The service keeps it for at most an hour while the phone is off.

### The pages

A page is what the HUD on the PC shows, only to read. The phone asks for the one that is open, and again every 10 seconds or
so while it is: a page isn't sent by itself. What is on it never has a key, a mail address, a file's text, an answer of his or
anything from off the record.

Every row has `in`: the heading it goes under, `text`, and `note`: a little more, or `""`. Times are in seconds, in the PC's
time. Show a row you don't know as text and note. Headings without rows don't come.

| Page | Headings | More in the row |
|---|---|---|
| `Jobs` | Watching, Kept up to date, Automatic, Claude Code. The jobs themselves come as `job` | `since`; `last` (0: never) and `on`; `on` |
| `Schedule` | Timers and reminders, Automatic, Done since he started | `ends` and `total` (seconds, 0 for a reminder); `when` |
| `Permissions` | Looks things up, harmless; Changes things; Sensitive, never on its own | `skill`, `now`: auto, ask or off, `can`: what the phone may change it to |
| `Memory` | the headings of what he knows about you, Earlier chats | `number`: for "fix memory 3: …" |
| `Log` | Today, What he did, Your last answers | `when`, `how`: done, not confirmed, didn't work or undone |

| `Skills` | Try one, Jobs he learned, Your window setups, All skills | |
| `Usage` | Tokens a day (14 days, the last one is today, `text` is the date), Limits, By model, today | `used`, `most` |
| `Connections` | one per account: whether it's connected, then what he may do there; Phones | `on`; `last` |
| `Voice and brain` | Brain, How he speaks | `now`; `on` for "Aloud at the PC" |

### Changing something from the phone

- **Stricter works at once, looser only at the PC.** `do` with `permission` sets a skill to one of its `can`. The page
  comes again with what is true now. Anything looser gets an `error`, and nothing changes.
- `do` with `mute` ends his voice at the PC. It comes back only there. His voice on the phone stays as it is.
- Accounts, voices, the brain and the budget change only at the PC.
- **Memory** changes with words: `forget …`, `fix memory 3: …`. **Skills** too: put the words of "Try one" into the box, or
  say `bring back the … setup`.
- `go private` and `don't disturb me` are words as well. The phone can't end private mode: its line is closed from then on.

### Quick buttons

A button only sends words with `ask`, as if you typed them. There is no second way in, so whatever asks first at the PC asks
here too. These words need no AI:

| Button | Words |
|---|---|
| Play, pause | `play`, `pause the music` |
| Next, back | `next track`, `previous song` |
| Volume | `make it louder`, `make it quieter`, `mute the sound`, `volume 40` |
| Song | `what's playing?` |
| Lock the PC | `lock my pc`. `state` then says `locked: true` |
| How is it? | `how is my pc?`: battery, processor, memory and disk |
| What is he doing? | `what are you doing?` |

## Good to know

- Your PC must be on, awake and online, with Toby running.
- ngrok sees when your phone connects and how much is sent, not what. Its free plan has a monthly limit.
- If somebody gets into your Windows account, they have your keys as well, also for older connections they recorded.
- The page comes from the place where you published it. Whoever can change it there can read what you type in it.
