# 02 · On screen: the floating bar and the beetle

In Phase 1 Toby lived in the terminal. Now the terminal only wakes Toby up and puts
it to sleep, and Toby itself lives in a floating bar.

## Two processes

```
toby start  (terminal)                       pythonw -m toby overlay  (the bar)
 ├ beetle wakes up, runs checks               ├ window, beetle, input box
 ├ launches the bar as a DETACHED process ──► ├ writes ~/.toby/toby.pid  ("I'm up")
 ├ waits until toby.pid names that process    ├ listens for Ctrl+Space
 └ exits: the terminal is free again          └ polls ~/.toby/stop.signal
toby stop   (terminal) ── writes stop.signal ─► beetle sleeps, says bye, exits
```

- `pythonw.exe` is Python without a console window.
- `DETACHED_PROCESS` means the bar isn't tied to the terminal, so closing the
  terminal doesn't kill Toby.
- With no console, errors go to `~/.toby/toby.log`. If `toby start` fails, it
  shows the end of that log.

## Separating "thinking" from "showing" (`core.py`)

The brain and tools no longer print anything. They call an `events` object:
`thinking(on)`, `action_start(desc)`, `action_end(id, ok, note)`, `confirm(question)`.
The bar implements those methods. This is why the brain didn't need to change much
when Toby moved from the terminal to the screen.

## tkinter and threads (`overlay.py`)

tkinter has one rule: **only the main thread may touch widgets.** But asking Groq
takes seconds, and the window must keep animating during that time. So:

1. Enter starts a **worker thread** that calls `assistant.handle(text)`.
2. The worker never touches widgets. It puts messages like
   `("action_start", 3, "opening spotify")` on a `queue.Queue`.
3. The main thread runs `_drain()` every 30 ms, takes the messages and updates the
   screen.
4. `confirm()` is special: the worker must wait for your answer. It posts the
   question with a `threading.Event` and blocks on `event.wait()`. When you press
   Enter (Allow) or Esc (Deny), the main thread stores the answer and calls
   `event.set()`, which unblocks the worker.

## The beetle (`bug.py`)

The beetle is a grid of characters, one per pixel, with a palette that maps each
character to a color. `frame(state, t)` swaps rows (eyes, antennae, legs) and
moves the body up or down by a pixel to make each mood. To draw it:
- **terminal:** `▀` with a foreground and a background color draws 2 pixels in
  1 character cell
- **bar:** a Canvas with one rectangle per pixel. Only cells whose color changed
  are updated each frame.

## Windows-specific tricks

- **Global hotkey:** `RegisterHotKey` + a `GetMessageW` loop on its own thread.
  Windows sends `WM_HOTKEY` to the thread that registered it.
- **Rounded corners and border:** `DwmSetWindowAttribute(hwnd, 33 / 34, ...)`
  (Windows 11).
- **Focus:** Windows won't let a background app grab the keyboard focus
  (anti-focus-stealing). Clicking a borderless window doesn't always activate it
  either. `_focus()` briefly joins the input queue of the window that has focus
  (`AttachThreadInput`), then calls `SetForegroundWindow`. That's the standard
  workaround.
- **Crisp text:** `SetProcessDpiAwareness(1)`, with pixel sizes multiplied by the
  screen scale.

## Try it yourself

1. Add a new beetle mood (e.g. `"love"` with heart pixels) in `bug.frame()` and
   trigger it when you type "thanks".
2. Change the bar's default position in `_place()` to the bottom-right corner.
