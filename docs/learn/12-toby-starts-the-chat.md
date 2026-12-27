# 12 · Toby starts the chat: company, not a nag

Toby starts a conversation himself, like a friend at the next desk. That's nice from a friend and
awful from a pop-up, so half of this lesson is about when to stay silent.

**It starts on "often".** Change it with **Starts talking** in `/settings` or on the CONFIG page:

| Setting | What Toby does |
|---|---|
| Often | at most 10 times a day, with at least half an hour between |
| Sometimes | at most 4 times a day, with at least an hour and a half between |
| Off | never starts one |

An older setting called "chattiness" isn't read any more: many PCs had an "off" saved there that
nobody chose.

"Let's chat" always works, also when it's off.

Most of it lives in `chat.py`, the memory part in `memory.py`, and the MEMORY page in
`hud_pages.py`.

## Only at a natural break
There are four moments when Toby may speak:

- **you sit down** for the first time that day. Past midnight is still yesterday
- **you came back** after at least 5 minutes away
- **a job you gave it just finished**
- **a short pause after two hours** without a word between you

Then it waits 6 seconds, so you can read your answer first, and checks again:

```
one of the four moments
        │
        ▼
turned on, chats left today, not in "No chats" hours? ──no──► silent
        │ yes
        ▼
typing, talking, focusing, sharing, full screen, or a task running? ──yes──► wait, 90 seconds at most
        │ no
        ▼
a good enough reason? ──no──► silent
        │ yes
        ▼
Toby says one line
```

After 90 seconds the moment has passed, and Toby drops it (15 minutes when you've just sat down,
because you may start typing right away). The "No chats" hours are 01:00 to 08:00 until you change
them. A chat doesn't use up the day's suggestions (lesson 09): those have their own number.

## A reason, or silence
Each possible reason has a score. The best one must reach the bar: **35** for Sometimes, **10**
for Often.

| Reason | Score |
|---|---|
| Something you asked Toby to remember is today | 90 |
| A meeting just ended (only with Google Calendar on Auto) | 70 |
| Something in your memories was a day or so ago: "How did it go?" | 80 |
| You've just sat down for the first time today | 65 |
| You're back from a break after 90 minutes of work or more | 60 |
| Something you two talked about another time | 60 |
| A job that took a minute or more is done | 55 |
| You're back after 45 minutes or more | 50 |
| You two haven't said a word for two hours | 45 |
| A part of `about-you.md` is still empty | 40 |
| Just curious, or a remark | 35 |

The same kind of reason as last time loses 25 points, so questions and remarks take turns. The
scoring uses no AI: it's a short list you can read in `reasons()`.

## Made for you, and never twice
*When* Toby speaks is decided on your PC. *What* he says is written by the small AI model, about
three times a day: a handful of lines for this morning, afternoon or evening. It gets your name,
the time, your personal memories and what you asked Toby today. Those go to Groq, like your
normal requests do. The code then drops every line with flattery or guilt in it.

- No line is used twice, and a memory that was used rests for a while.
- Delete a memory, and the lines that may use it are gone too.
- No internet, or less than a third of today's requests left? Then it's a sentence from
  `chat.py`. When he has said all of those, he's silent.

## Remarks
A **remark** needs no answer: "Friday afternoon. Nearly there." It has only a Never button, and
you can say something back within a minute.

Leave a question unanswered, and the next thing Toby says is a remark. After two unanswered
questions on one day, remarks are all he says until tomorrow.

## Getting to know you
A friend asks. When a part of `about-you.md` is still empty, Toby asks one question about it, at most
once a day: "What kind of music do you like?" Your answer goes under that heading, he says
"Learned: …", and "undo that" takes it back. Private things, like health or money, he asks about
before he saves them. **Not now** and **Never** count for that part only. With **Learning** off in
`/settings` he doesn't ask at all.

## Going on where you were
When a chat is over, only a few words of it stay: "painting your room". Another time Toby asks
about it, once. After two weeks it's gone. "Forget painting" and FORGET ALL on the MEMORY page
remove it, and nothing is kept off the record.

Ask **"why did you say that?"** and Toby names the reason, or the memories that seem to fit its
answer. It finds those by shared words, so it can miss one.

## Easy outs
"Not now", "having lunch", "back to work" or "bye" ends the chat at once. Toby says "Okay." or
"Enjoy." and nothing more. If Toby had started it and you never answered, it doesn't start another
that day. After a real chat, a goodbye is just a goodbye.

- **Not now** on the message means not today, no remarks either. **Never** means never, until you
  allow it again in `/settings`.
- Ten minutes of silence also ends a chat.

## Ask before remembering
If you mention something worth keeping, Toby asks: "Shall I remember that: Your sister is
called Ana." You answer **Yes**, **No** or **Never**. Without a yes, nothing is saved as a fact.
"Remember that …" is already your yes, so it saves right away.

## The MEMORY page (Ctrl+9)
The left side shows what Toby learned about you, with the date and, when Toby has them, your
own words. The right side shows earlier requests and answers it can recall. For each fact:

- **FIX** puts the sentence in the command box, so you can correct it.
- **DELETE** removes it. "Undo that" brings it back.
- **BOX** changes where it belongs (see below).

Deleting an earlier conversation, or **FORGET ALL**, is for good. Toby's activity log is
separate: deleting a memory doesn't remove the same words from older lines there.

## Work and personal boxes
You don't want your health to turn up in a work mail. So every fact is in a box: **work**,
**personal** or **any**.

- A normal request gets work and any.
- A casual chat gets personal and any.
- If your words are clearly about the other side, Toby uses that box instead.

Toby guesses the box from English words like "boss" or "sister". If both kinds are in a fact, it
becomes personal, the careful side. When the guess is wrong, click BOX.

## Off the record
Say **"just between us"**. Until you say "back on the record", or leave the chat, Toby:

- uses none of its memories, and offers to remember nothing
- does no jobs, because those go in the log
- shows "(off the record)" in the task list instead of your words

It doesn't end by itself after a silence. Otherwise you'd think it was still on while Toby
was writing things down again.

**Be honest about this one:** your words still go to Groq, because that's where the answer
comes from. Off the record means Toby keeps nothing. It doesn't mean nobody else gets the words.

## The hard rules
Some things Toby must never do, however the AI feels like answering:

- **No guilt.** No "leaving already?", no "I'll miss you", no "one more thing".
- **No flattery.** No "great question!" It may disagree with you, kindly and with a reason.
- **No question after question.** If its last line was a question, the next one isn't.
- **No doing things.** A chat has no skills. If you ask for a job, the chat ends and it becomes a
  normal request, with the normal questions.

The AI is told all this, but an instruction isn't a guarantee. So for the first three, the code
also takes such sentences out of the answer before you see it (`_plain`). It knows the common
English wordings, not every possible one.

## The end-of-day chat
This one is separate, and off by default. After the day wrap, Toby asks how it went and
what's first tomorrow. What you name comes back once the next day, and then it's forgotten.
Turning it on turns on the day wrap too, if it was off.

## Try it yourself
The tests use fakes only, so your own try is the first real one.

1. Say "let's chat", then "my sister is called Ana". Toby should ask before it remembers.
2. Open the MEMORY page (Ctrl+9), click BOX, then DELETE, then say "undo that".
3. Say "just between us", chat a bit, then say "back on the record".
4. Say "let's chat" again, then "back to work". See how little Toby says.
5. Leave the PC for 5 minutes and come back. Toby should say something within a few seconds, unless
   you start typing or he spoke in the last half hour. Then ask "why did you say that?".
6. Change a score in `reasons()` in `toby/chat.py`, and see what the tests say.
