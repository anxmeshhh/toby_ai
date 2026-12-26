# 15 · Malnutrition: does it really work, and where does the time go?

"Malnutrition" is the owner's name for a bug that no single line of code causes: Toby **says** it
works, but it is slow, picks the wrong thing, and says "done" without checking. It looks healthy
from the outside and isn't. This phase treats four causes, one part each.

| Part | What went wrong for real | The rule now |
|---|---|---|
| MN1 Honest | "Song should be playing now", but Toby had only pressed the play key | say what was done, not what you hope came of it |
| MN2 Fast | messages "feel so stuck" | measure first, then cut |
| MN3 Accurate | a bare "Yes" opened Spotify; an old question came back | old chats don't steer new requests |
| MN4 Proof | the tests were green all along | keep the real requests as checks |

What is finished and what isn't: [the tree in the README](../../README.md#roadmap).

## Why "done" is a dangerous word
The AI never sees your screen. All it knows is the sentence a tool sends back. If that sentence is
"play_pause done", the AI fills in the rest: you asked for a song, something is done, so the song
must be playing.

So the tool's sentence has to carry its own limits:

```
before:  play_pause done
now:     pressed play/pause; I can't see what's playing
```

That is the cheapest fix there is: no new model, no extra request, just a true sentence.
Lesson 13 has the other half, the second look with `True`, `False` and `None`. `None` means "I
couldn't check", and that is not the same as "it worked".

## How to read the step timings
"It feels slow" doesn't tell you what to fix. Toby could be waiting for the AI, for an app, or for
you. So `timing.py` puts a stopwatch around everything that takes time:

```python
with timing.part("looking"):      # around whatever takes time
    ...
```

Ask Toby something, then look at its card on the Tasks page, or run `toby logs`. Every finished task
has a line in the log like this one (the numbers are made up):

```
task 7 took 14.9s: looking 8.1s · AI thinking 3.2s · waiting for you 2.0s · typing 0.9s · time to say stop 0.7s
```

Read it from the left: the longest part comes first. The words mean:

| Part | Toby was… | Whose time is it? |
|---|---|---|
| understanding | checking if it can do this without the AI | Toby |
| remembering | looking up or saving what it knows about you | Toby |
| AI thinking | waiting for the AI's answer | Groq |
| waiting for Groq | told to slow down by Groq, or Groq was busy | Groq |
| working | running a skill, apart from the parts below | Toby or the app |
| looking | looking for a chat or a box in the app's window | Toby or the app |
| typing | typing | Toby |
| checking | taking the second look | Toby |
| time to say stop | pausing before it sends (3 seconds for a message in your own words), or while it shows you the spot | on purpose, for your safety |
| holding still | waiting because you were using the mouse or keyboard | you |
| waiting for the keyboard | waiting for another task to finish typing | another task |
| waiting for you | waiting for your yes, or for "your turn" | you |

Three things to know:

- **A second counts once.** Looking happens *inside* a skill. Those seconds go to "looking" and are
  taken off "working". Otherwise the parts would add up to more than the task.
- **Small parts are left out**, so the parts can add up to a little less than the total. The
  "took" line skips anything under 0.1 seconds.
- **Your words are never in these lines**, only the task's number and the skill's name.

Above the "took" line are the single steps, such as `task 7: looking 4.05s`. Use those when one part
is big and you want to know if it was one long wait or many short ones.

## From a number to a fix
On the owner's PC, WhatsApp shows Windows two windows, and Toby finds the same chats in each. Measured there:

| Window | Find the search box | Read the chats | Find the message box |
|---|---|---|---|
| the frame around the app | 2.4 s | 7.7 s | 2.4 s |
| the page inside it | 0.03 s | 0.1 s | 0.03 s |

Toby was reading the slow one. A faster AI would not have helped at all, and without numbers that is
the first thing you'd try. Now Toby reads the page, if it's sure that WhatsApp started it. On a pretend
WhatsApp with these times, a message went from 61 seconds to under 5.

`toby doctor` takes the same three looks at every messenger you have open, and says how long each took.
It never opens, types or presses anything, and shows no names. Over 2 seconds is a warning.

**Not every wait is waste.** Holding still while you type, the last look before sending, and the 0.7
seconds before it are there to keep you safe. The question is never "is this a wait?" but "what goes
wrong without it?"

## Why the tests didn't notice
Toby had over 1800 green tests when this happened. They use a pretend AI that says what the test tells
it to, so they prove the plumbing, not the judgement. `toby eval` asks the real AI, with pretend
tools. The requests that went wrong are now in it, in `REAL` in `evals.py`. Each one says:

1. which tool must be called, and with what;
2. what the answer must mention, such as *why* Toby stopped;
3. what the answer must **never** claim, such as "playing now" or "sent".

The third is the new one. Checking for the right words isn't enough when the bug is a confident
wrong sentence.

They also take Toby's real route: first the ready-made recipes, then the AI. Skip that and you test
a road Toby never drives on.

## Try it by hand
1. Ask for something small, like "how's my battery?", then for something that needs the AI. Run
   `toby logs` and compare the two "took" lines.
2. Open WhatsApp and run `toby doctor`. How long does reading your chats take on your PC?
3. Ask Toby to type a long text into Notepad and move the mouse meanwhile. Which part grows?
4. Read `REAL` in `toby/evals.py`. Which request of your own went wrong lately? Write its line: what
   must happen, and what may Toby never say?
5. Run `toby eval`. Nothing on your PC is touched, but it uses your AI tokens, about 1-2K for each of
   the 43 requests.
