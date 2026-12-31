# 13 · Watch and steer: see what Toby does, and change it

Lesson 08 gave Toby a task engine: several jobs at once, each with steps. Phase 6d is about
trust. You can see what happened, Toby looks again to check it's true, and you can change your
mind halfway.

```
your request ──► step ──► does it need your OK? ──► do it ──► look again: is it really there?
                  ▲                                                      │
                  └──── before the next step: did you change anything? ◄─┘
```

| File | What it does |
|---|---|
| `steps.py` | how each step ended, and which ones to show |
| `verify.py` | the second look |
| `details.py` | the exact details in a question |
| `tasks.py`, `orchestrator.py` | the task itself, and understanding "also CC Sam" |
| `limits.py` | "give up after 10 minutes" |
| `living.py`, `history.py`, `away.py` | living summaries, "do that again", while you were away |

## A problem can't hide
Each step is a short list: `[what, ok, why]`. `ok` is `None` while it runs, then `True` or
`False`, and `why` says what went wrong. A small card has no room for every step, so problems
get a place first and the newest steps fill the rest. A card never shows five steps that worked
and leaves out the one that didn't.

## Did it really happen?
An AI can say "Done!" when nothing was done. So after some changes Toby looks again in the
real place. The skill leaves a small check behind, and the code runs it, not the AI:

```python
verify.later(lambda: verify.file_has(path, text))
```

A check has three answers, not two:

| Answer | Meaning |
|---|---|
| `True` | I looked, and it's there |
| `False` | I looked, and it isn't |
| `None` | I can't tell, for example because you're offline |

`None` is the interesting one. If "can't tell" counted as yes, Toby would lie. If it counted as
"it failed", the AI might do it again, and you'd have two events. So the task says **NOT
CONFIRMED**, and Toby tells you which step it means. When all checks say `True`, it says **CHECKED**.

This covers documents, notes, converted and tidied files, mail drafts, sent mail and calendar
events. Other steps show no badge. Typing in other apps has its own checks (lesson 14).

## Ask by risk, with the exact details
Every skill has a level: **read** just runs, **write** follows your setting (at first it just runs
too), and **sensitive** always asks. One exception: a message to someone you switched "send at once" on for, see [lesson
14](14-hands-on-any-app.md). The question is one sentence, but the details below it show everything:
who it goes to, the whole text, any amounts of money, and which button gets pressed.

- They come from the same values the step will run with, not from the AI's description of them.
  What you read is what happens.
- If you can't undo it and there's more than fits, you have to read to the end before you can say yes.
- A yes has an end: it counts for this task and account, for 15 minutes, and not after a change or a restart (`OK` in `details.py`).
- **Allow for this task** says yes to more steps of the same skill, in this task only. It's never
  offered for sensitive steps, or for steps that pick their window while they run.

## Change your mind
Say "also CC Sam", "actually skip the PDF" or "undo that step". With several tasks running, Toby
asks which one you mean. The change waits on the task until the current step is finished, and then
`Task.take()` reads it. Every change goes through that one place, and it does two things:

1. **The AI gets the full list of changes**, each marked as added, changed or dropped. A later one
   wins. With only the newest change, the AI could forget the one before.
2. **Your earlier yes ends.** You said yes to the old plan, not to the new one, so risky steps
   ask again.

The second rule came from a real mistake. A change that arrived at the very last moment took
another path through the code, and that path kept the old yes: a mail could have gone out without
a question. Now both paths go through `take()`. **When a safety rule matters, put it in the one
place everything passes**, not in each path.

The order can change too: "do task 4 before task 2", "pause everything except the mail one". A
paused task gives its place to the next one in line.

## Give up in time
"Find me a flight, give up after 10 minutes", or "use at most 5000 tokens". The code keeps the
limit; the AI isn't asked whether it agrees. Time spent waiting for you doesn't count. Toby looks at
the limit before each step and each AI request, so whatever is running is finished first, and the
last answer can go a little over.

## Living summaries
"Keep a doc updated with my Downloads folder." Toby makes a document on your Desktop and updates
its own part of it, every 3 hours unless you say otherwise. The source is a folder, a web page or a
Gmail search.

- Toby's part sits between two marker lines. Above and below it, the document is yours.
- Toby remembers a fingerprint (a hash) of what it wrote. If its part looks different, you changed
  it, so Toby stops and tells you instead of writing over your words.
- No change in the source means no AI request.
- What it finds goes to the AI as data, in a request **without any skills**. A web page that says
  "delete all files" can't make anything happen, because there's nothing there to do it with.

**Be honest about this one:** the contents of the source go to Groq, again and again, by
themselves. Toby says so before you agree, and there are none until you ask for one. They stop
for the day when half of the daily AI budget is used.

## Do that again, and while you were away
- **"Do the report one again, but with May"** runs a finished job once more, also after a restart.
  Toby keeps your request, the time and the AI usage, on this PC. It doesn't keep the answer.
- After **10 minutes** without a key press or mouse move, you count as away. When you're back,
  one message says what happened: first what needs your OK, then what went wrong, then the rest.
  Nothing happened? Then there's no message.

## Try it by hand
The tests use fakes only, so your own try is the first real one.

1. Say "make a doc called Test with three facts about foxes". On the Tasks page, look for CHECKED.
2. Ask for something with a few steps, and say "also add a title" while it runs. Look for your
   change on the task card.
3. Ask for a mail to yourself. Read the details, then say no.
4. Say "keep a doc updated with my Downloads folder". Change a word inside Toby's part, press
   UPDATE NOW on the Tasks page, and see that your word stays.
5. Give Toby a long job with "give up after 1 minute".
6. Start a job, leave the PC for 10 minutes, and come back.
7. Make `verify.file_has` always return `None`, and see which tests notice.
