# 01 · Foundation: how Toby works, from power-on to doing a task

This walks through Phase 1 in the order things happen. Open each file next to it.

## The big picture

```
  Windows login
       │  (optional) Startup folder runs Toby.cmd   ← toby autostart on
       ▼
  toby start ──► cli.py ──► session.start()
                               │
     ┌─────────────────────────┴───────────────────────────┐
     │ BOOT      already running? → logo → checks → hello  │
     │ LISTEN    "you › "                                  │
     │ UNDERSTAND /command?  simple command?  else → AI    │◄─┐
     │ ACT       run tools (confirm risky ones)            │  │
     │ RESPOND   type the answer + speak it                │──┘
     └─────────────────────────┬───────────────────────────┘
                               ▼
         exit / Ctrl+C / `toby stop`  →  power-down animation
```

## 1. The `toby` command (`pyproject.toml`, `cli.py`)

`pyproject.toml` has:

```toml
[project.scripts]
toby = "toby.cli:main"
```

When you run `pip install -e .`, pip creates `toby.exe` in Python's `Scripts`
folder (already on your PATH). That exe just calls `toby.cli.main()`. `main()` uses
`argparse` to split `toby start --mute` into a sub-command (`start`) and options
(`--mute`), then calls the matching `cmd_*` function.

## 2. Starting the PC: autostart (`cli.py → cmd_autostart`)

Windows runs everything in
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup` when you log in.
`toby autostart on` writes a tiny `Toby.cmd` there that opens Windows Terminal and
runs `python -m toby start --boot`. The hidden `--boot` flag makes Toby wait up to
~30s for Wi-Fi, because the network often isn't up yet right after login.

`python -m toby` works because of `toby/__main__.py`. It's used instead of `toby.exe`
so autostart still works even if PATH changes.

## 3. Only one Toby at a time (`config.py`)

On start, Toby writes its process id (PID) to `~/.toby/toby.pid`.
`running_pid()` reads it back and asks `psutil` whether that process is still alive
**and** is actually Toby (Windows reuses PIDs, so a stale file could point at a
random program). A second `toby start` sees the live PID and refuses.

## 4. Boot (`session.py → Session.boot`, `ui.py`)

Each check is a small function returning `(status, detail)`. `ui.check()` runs it
inside a rich `Live` spinner:

```python
with Live(spinner, transient=True):   # Live redraws ~20×/s on its own thread
    status, detail = fn()             # main thread does the real work
print("✓ label  detail")              # transient=True erased the spinner
```

That's the core trick behind every animation in Toby: **the animation runs on a
background thread while the main thread does the real work.** The checks are real:
the voice engine starts up, Groq is contacted with your key (`models.list()` costs
no tokens), and the Start-menu app list is loaded.

## 5. Listen → understand (`Session.loop`, `quick_intent`)

Each line you type goes through three stages, cheapest first:

1. **`/commands`** like `/mute` or `/usage` are handled directly.
2. **`quick_intent()`** uses regular expressions for very common requests ("open
   chrome", "what time is it", "lock my pc"). These answer instantly, work
   offline, and cost **zero tokens**. If it isn't confident (app match score < 85),
   it returns `None`.
3. Everything else goes to **the brain**.

## 6. The brain: tool calling (`brain.py`)

An LLM can only produce text, so how does it open Chrome? With **tool calling**:

1. Toby sends Groq the system prompt, the recent conversation, and a JSON
   description of each tool (name, what it does, its parameters).
2. Instead of answering, the model can reply with:
   `tool_calls: [{name: "open_app", arguments: '{"name": "spotify"}'}]`
3. Toby runs `open_app(name="spotify")` and appends the result as a `tool` message:
   `"opened Spotify"`.
4. Toby calls Groq again. Now the model sees the result and replies:
   "Spotify's open."

That loop runs at most 6 rounds per request. It handles multi-step requests too
("check my battery and if it's low, lower the brightness"). Things to notice in
the code:

- **History rollback:** if anything fails halfway, the turn is removed from history.
  Otherwise an assistant `tool_calls` message would be left without its `tool`
  result, and Groq rejects that on the next request.
- **Trimming:** only the last 6 user turns are sent, to keep each request small.
- **Token budget:** every response's `usage.total_tokens` is added to
  `~/.toby/usage.json`, and Toby refuses new AI calls past the daily budget.
- **`reasoning_effort: low`:** gpt-oss is a reasoning model. Low effort is faster
  and uses fewer tokens, which is plenty for "open X".
- **Rate limits:** on a 429 response, Toby reads `retry-after`, shows a countdown
  and retries once.

## 7. Tools (`tools.py`)

A tool is a function plus the `@tool(...)` decorator, which stores its schema in
the `TOOLS` dictionary. Adding a new skill takes about 10 lines:

```python
@tool("Say hello to someone.", {"name": _str("Their name")}, ["name"],
      describe=lambda a: f"greeting {a.get('name')}")
def greet(name: str) -> str:
    return f"said hello to {name}"
```

How `open_app` finds programs, in order:
1. a built-in alias (`"vs code"` → `code`, `"settings"` → `ms-settings:`)
2. PowerShell `Get-StartApps`, which lists **every** Start-menu app (normal
   and Store apps) with an AppID. Toby picks the best fuzzy match and launches it
   with `explorer.exe shell:AppsFolder\<AppID>`.

Volume and media use **virtual key presses** (the same codes your keyboard's media
keys send) through `ctypes`, so no extra library is needed.

## 8. Asking before risky actions (`Session.run_tool`)

Every tool call goes through `run_tool()`, which:
- drops arguments the function doesn't accept (models sometimes invent extras)
- asks **y/N** if the tool's `confirm` says so (shutdown, run_command, .exe files)
- shows a spinner, then ✓ or ✗
- turns any crash into an `error: ...` string for the AI, so Toby never dies
  because of a single tool

## 9. Voice (`voice.py`)

Windows has a built-in speech engine, SAPI, exposed as a COM object
(`SAPI.SpVoice`). Toby talks to it through `comtypes`. **A COM object must be used
from the thread that created it**, so one worker thread owns the voice and everyone
else just puts text on a `queue.Queue`. Speech is asynchronous
(`Speak(text, ASYNC)`), and the worker polls `WaitUntilDone(80ms)`. That lets
`stop()` cut speech off mid-sentence when you type something new.

## 10. Stopping from another terminal (`cmd_stop`, `watch_for_stop`)

The main thread is blocked inside `input()` waiting for you, so it can't notice
anything. Toby solves this with a **signal file**:

1. `toby stop` creates `~/.toby/stop.signal` and waits for the PID to exit.
2. A watcher thread inside Toby checks for that file every 0.4s, plays the
   power-down animation, says goodbye, and calls `os._exit(0)`, which ends the
   process even though the main thread is stuck in `input()`.
3. If Toby doesn't exit within ~9s, `toby stop` force-terminates it.

## Try it yourself

1. Add a tool that tells a random joke (no AI needed, just a list).
2. Add `"open lofi"` to `quick_intent` so it opens a YouTube lofi stream.
3. Change the thinking animation's colors in `ui.py` (`ACCENT`, `ACCENT2`).
