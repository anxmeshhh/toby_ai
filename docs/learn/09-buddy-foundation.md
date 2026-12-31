# 09 · The Buddy foundation: a friend, not a pop-up

From here on Toby starts to do things you didn't ask for that very second: offer a tip, or
tell you something finished. Done badly, that's a pop-up. B1 is the set of manners every
later Buddy feature has to use.

| Part | What you see or say | Where |
|---|---|---|
| Quiet by default | messages wait for a good moment | `buddy.py`, `winapi.py` |
| Nudge budget | at most 3 suggestions a day, **Not now** / **Never** | `buddy.py`, `/settings` |
| One trick at a time | one tip a day at most, each only once ever | `buddy.tip` |
| Personal touch | "That's done, Sam." after a long task | `buddy.finished` |
| Undo that | "undo that", or the UNDO button | `buddy.can_undo`, `buddy.undo` |
| What did you do today? | one paragraph, plus the LOG page (Ctrl+8) | `buddy.today`, `hud_pages.py` |

## One door for speaking up
Suggestions go through `buddy.notify(text, kind)`, or `buddy.tip` for tips. Because there is
only one door, the rules live in one place. Tips are the first to use it; new features that
speak up unasked, like B3's "keep an eye on it", have to use it too. Timers don't: you set
those yourself, so they tell you right away.

```
notify ──► a suggestion? ──► budget left, not "Never", not "Not now" today? ──no──► dropped
                                          │ yes
                                          ▼
                                  are you busy? ──yes──► held until a good moment
                                          │ no
                                          ▼
                                        shown
```

Something you asked for ("tell me when…") is marked `asked=True`. It costs nothing from the
budget and is never dropped, but it still waits politely. `urgent=True` skips the wait.

## How Toby knows you're busy
Toby asks Windows three small questions, and never reads what you type:

1. **Typing?** The front app is one you write in, and you touched the keyboard or mouse less
   than 4 seconds ago.
2. **Full screen?** The front window covers the whole screen, like a game or a film.
3. **Sharing your screen?** Teams, Zoom and Chrome-based browsers open a small "you're
   sharing" window, and Toby looks for its name.

A held message appears at the next **natural break**: you pause, switch apps, or a task
finishes. While you're in full screen or sharing, even a break doesn't count.

**Be honest about the third one.** It only works for apps that open such a window, with
English names. **Discord doesn't open one, so sharing there is not noticed.** Zoom's window
name still needs a live check. So don't treat this as a privacy guarantee.

## Undo: every tool leaves a way back
Only the tool knows how to reverse what it just did. So right after its change it hands over
a small function:

```python
before = winapi.get_clipboard()
winapi.set_clipboard(text)
buddy.can_undo(back)      # back() puts `before` on the clipboard again
```

Three rules keep it safe:

- **Never undo over your work.** Before restoring a document, Toby checks that it's still
  exactly what Toby wrote. If you edited it since, Toby leaves it alone, puts the version from
  before next to it, and says so.
- **Never undo a surprise.** If the last change can't be undone, Toby says that. It doesn't
  quietly undo an older one.
- **Say it up front.** When a sensitive step can't be undone, the question includes
  "I can't undo this."

A function can't be written to a file. So a way back that should last is a `functools.partial`:
the name of a function from a fixed list, and plain values (`toby/ways.py`). That, and the
document from before, goes into `journal.db`, encrypted, and "undo that" still works tomorrow.
Other ways back are gone when Toby stops.

## "What did you do today?" without the AI
Each step is written to `~/.toby/actions.json`: what, when, for which request, who allowed it,
and whether it worked. The answer is put together by counting those lines, so it's instant,
free, and can't make anything up. The log keeps the last 1,000 actions.

**A spreadsheet trap:** Excel treats a cell that starts with `=`, `+`, `-` or `@` as a formula.
A file name could start that way, so the export puts a `'` in front and Excel shows plain text.

## A lesson about tests
The screen tests sometimes hung on a busy PC. They called Tk's `update()`, which means
"handle everything that's waiting". But the control room draws again on a timer, and when
drawing was slower than the timer there was always something waiting. The tests now stop
after a quarter of a second. The rule: **a loop that waits for "nothing left to do" needs a
time limit.**

## Try it yourself
- Ask Toby to make a document on your Desktop, then say "undo that". Do it again, but edit
  the document first.
- Open the LOG page (Ctrl+8) and press Export.
- Add an app you write in to `TEXT_APPS` in `toby/buddy.py`.
