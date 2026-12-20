# 03 · Solid base: tests, crash safety, settings, error messages

Phase 3 adds no new tricks for Toby. It makes everything built so far trustworthy.

## 1. Automated tests (`tests/`)

Run them with `python -m pytest` (~15 seconds, 100+ tests).

**The hard part of testing Toby:** almost everything it does has a side effect on a
real PC: it launches apps, opens the browser, presses volume keys, locks the screen,
calls Groq (which costs tokens). Tests must never do any of that. The answer is
**fakes**:

```python
# conftest.py: swap the real action for one that just writes down what would happen
monkeypatch.setattr(tools.webbrowser, "open", lambda url: log.browser.append(url))
...
def test_open_web(pc):
    tools.open_web(query="lofi beats", site="youtube")
    assert pc.browser == ["https://www.youtube.com/results?search_query=lofi+beats"]
```

`monkeypatch` replaces something only for the length of one test, then puts the
original back.

Other ideas worth stealing:
- **Fake Groq client** (`test_brain.py`): a class with the same shape as the real
  client (`client.chat.completions.create(...)`) that plays back scripted answers
  or raises scripted errors. This tests rate limits, bad keys and tool loops with no
  network.
- **Throwaway settings folder:** `TOBY_HOME` points at a temp folder. It's set
  *before* `toby` is imported, because `config.py` reads it at import time.
- **Testing a window without showing it** (`test_overlay.py`): the bar is built
  but kept withdrawn (invisible), `show`/`_focus` are switched off, and tests call
  the same handlers the keyboard would (`_on_enter`, `_on_escape`). Instead of
  `mainloop()`, a `pump()` helper drains messages and calls `root.update()` by
  hand.
- **Testing threads:** the Allow/Deny test starts a worker thread that blocks in
  `confirm()`, pumps until the question appears, presses "Enter", and checks that
  the worker got `True`.

## 2. Crash safety (`supervisor.py`)

```
toby start → supervisor (owns toby.pid) → bar (the window)
                    ▲                         │
                    └──── exit code ──────────┘
       0 = went to sleep on purpose → supervisor stops too
   other = crashed → log it, start a fresh bar (max 3 crashes in 2 minutes)
```

Why a separate process? A program can't reliably restart itself after a hard crash,
because the crash takes the restart code down with it. A tiny parent process that
does nothing but wait is very unlikely to crash.

The crash limit is a **circuit breaker**. If something is broken for good (say, a
missing file), restarting forever would just burn CPU and flood the log.

`toby logs` reads `~/.toby/toby.log`. The bar has no console (`pythonw`), so the log
is the only place its errors can go. The log is rotated past 1 MB so it can't grow
forever.

## 3. Settings in the bar

`/settings` draws a small panel of rows. The design choice that keeps it simple:
**after any change, save and redraw the whole panel.** There's no per-widget
syncing, so the panel can never show stale values.

Applying a change live:
- **model:** set `brain.model`; the next request uses it
- **budget:** the brain reads `cfg["daily_token_budget"]` on every call, and the
  panel edits that same dict
- **voice:** close the old `Voice` and start a new one on a thread. Because voices
  start up slowly, a quick double change could let an *older* voice finish last.
  Each voice remembers the settings it was made for (`wanted`), and the bar keeps it
  only if those still match.

The API key is deliberately **not** in the panel. Secrets shouldn't sit in a window
anyone walking past can see; `toby setup` asks for it with hidden typing.

## 4. Clear error messages

A good error message says what happened and what to do next:

| Instead of | Toby says |
| --- | --- |
| `NotFoundError 404` | The model X isn't available. Pick another one in /settings. |
| `APITimeoutError` | Groq took too long to answer. Try again in a moment. |
| `[WinError 5]` | Windows didn't allow that (it may need admin rights). |
| `[WinError 1155]` | No app is set up to open that kind of file. |

Order matters when catching exceptions: `APITimeoutError` is a *subclass* of
`APIConnectionError`, so it has to be caught first, or the general handler would
take it.

## Try it yourself

1. Write a test that `open spotify` in the bar shows a ✓ line. (Hint: copy
   `test_actions_show_spinner_then_tick`.)
2. Break something on purpose (e.g. `raise RuntimeError` in `Overlay._wake`), run
   `toby start`, then `toby logs`. Watch the supervisor restart it and then give up.
   Undo the change afterwards.
