"""He sees that this PC is short of something and offers to fix it: "Chrome uses 4.2 GB, shall I close it?"

Off until you turn it on in /settings. Everything is measured on this PC and nothing goes to the AI. One offer at a time,
each kind of trouble once a day, and "no" ends them all for today. Nothing happens before your yes.
"""

from __future__ import annotations

import logging
import threading
import time
from functools import partial

import psutil

from . import buddy, tools, winapi

log = logging.getLogger("toby.fixes")

KIND = "fix"
FULL_MEMORY = 90  # percent. The HUD's cards use the same numbers (hud.alerts)
BIG = 1.5 * 2**30  # an app that uses less doesn't help enough
WAIT = 10  # seconds an app gets to close before he says that it's still open
_done = lambda: None  # noqa: E731  what the tests wait for


def look(cfg: dict) -> None:
    if buddy.is_busy() or buddy.current() or buddy.question_open() or buddy.turned_down(KIND):
        return
    for trouble in (_memory,):
        if buddy.did_today(f"fix {trouble.__name__}"):
            continue
        offer = trouble(cfg)
        if offer:
            text, label, fix = offer
            if buddy.notify(text, KIND, button=(label, partial(_start, fix))):
                buddy.once_today(f"fix {trouble.__name__}")
            return


def _start(fix) -> str:
    """Your yes. It runs next to the screen's thread, and says how it went."""
    def run() -> None:
        try:
            said = fix()
        except (tools.ToolError, OSError) as exc:
            log.warning("a fix didn't work: %s", exc)
            said = f"That didn't work: {exc}"
        buddy.notify(said, "fixed", asked=True)
        _done()

    threading.Thread(target=run, daemon=True, name="toby-fix").start()
    return "Okay, I'm on it."


# ---- an app that uses a lot of memory ----------------------------------------------------

def _memory(cfg: dict) -> tuple | None:
    if psutil.virtual_memory().percent < FULL_MEMORY or tools.permission("close_app", cfg) == "off":
        return None
    front = winapi.front_window()
    yours = {w.exe.lower() for w in winapi.windows()} - tools.NEVER_CLOSE - {front.exe.lower() if front else ""}
    exe, used = max(((n, b) for n, b in tools.memory_by_app().items() if n.lower() in yours), key=lambda app: app[1], default=("", 0))
    if used < BIG:
        return None
    name = next((n for n, e in tools.PROCESS_NAMES.items() if e.lower() == exe.lower()), exe.lower().removesuffix(".exe")).capitalize()
    return (f"Memory is almost full, and {name} uses {used / 2**30:.1f} GB. Shall I close it? It can still ask you to save.",
            f"Close {name}", lambda: _close(exe, name))


def _close(exe: str, name: str) -> str:
    tools.ask_to_close(exe)
    end = time.monotonic() + WAIT
    while still := any(w.exe.lower() == exe.lower() for w in winapi.windows()):
        if time.monotonic() > end:
            break
        time.sleep(0.5)
    buddy.record(f"asked {name} to close" if still else f"closed {name}", tool="close_app", allowed="you")
    if still:
        return f"I asked {name} to close, but it's still open. Maybe it asks you something, like saving."
    return f"{name} is closed. Memory is at {psutil.virtual_memory().percent:.0f}% now."
