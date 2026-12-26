# 12 · Toby starts the chat: company, not a nag

Phase C lets Toby have a casual chat with you between work. That's nice from a friend and
awful from a pop-up, so most of this phase is about when to stay silent.

**New installs start on "sometimes"; older ones keep their choice.** Change it with **Chat** in `/settings`:

| Setting | What Toby does |
|---|---|
| Off | never starts one |
| Sometimes | at most once a day |
| Chatty | at most 3 times a day, with at least 2 hours between |

"Let's chat" always works, also when it's off.

Most of it lives in `chat.py`, the memory part in `memory.py`, and the MEMORY page in
`hud_pages.py`.

## Only at a natural break
There are two moments when Toby may speak: **a job you gave it just finished**, or **you came
back** after at least 5 minutes away. Then it waits 6 seconds, so you can read your answer
first, and checks again:

```
job finished, or you're back
        │
        ▼
turned on, chats left today, not in "No chats" hours? ──no──► silent
        │ yes
        ▼
typing, focusing, sharing, full screen, or a task running? ──yes──► wait, 90 seconds at most
        │ no
        ▼
a good enough reason? ──no──► silent
        │ yes
        ▼
Toby says one line
```

After 90 seconds the moment has passed, and Toby drops it. The "No chats" hours are 21:00 to
08:00 until you change them. A chat also uses up one of the day's suggestions (lesson 09).

## A reason, or silence
Each possible reason has a score. The best one must reach the bar: **50** for Sometimes, **30**
for Chatty.

| Reason | Score |
|---|---|
| Something you asked Toby to remember is today | 90 |
| A meeting just ended (only with Google Calendar on Auto) | 70 |
| You're back from a break after 90 minutes of work or more | 60 |
| A job that took a minute or more is done | 50 |
| Just curious: "Learned anything interesting lately?" | 35 |

The same kind of reason as last time loses 25 points, so Toby doesn't repeat itself. You can
see from the numbers that "just curious" only happens on Chatty. The scoring uses no AI: it's a
short list you can read in `reasons()`.

Ask **"why did you say that?"** and Toby names the reason, or the memories that seem to fit its
answer. It finds those by shared words, so it can miss one.

## Easy outs
"Not now", "having lunch", "back to work" or "bye" ends the chat at once. Toby says "Okay." or
"Enjoy." and nothing more. If Toby had started it, it doesn't start another that day.

- **Not now** on the message means not today. **Never** means never, until you allow it again
  in `/settings`.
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
5. Set **Chat** to Chatty in `/settings`, leave the PC for 5 minutes and come back. Toby may
   say something, or have no good moment and stay silent.
6. Change a score in `reasons()` in `toby/chat.py`, and see what the tests say.
