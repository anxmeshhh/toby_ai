"""Toby's hands on your keyboard: who is using them now, and how to stop them at once.

There is one keyboard, so jobs that type or click take turns. Every skill that does so works like this:

    with driving.hands("typing into Notepad"):
        driving.check("typed nothing")      # right before every key press or click
        ...

check() raises a ToolError as soon as you stopped Toby. stop() also cancels the task, so the AI doesn't
try again another way, and it stops the jobs that were waiting for their turn. While Toby has the
keyboard, Esc in any app and Toby's hotkey both call it.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from dataclasses import dataclass, field

from . import tasks, winapi

log = logging.getLogger("toby.driving")

LOOK = 0.02  # seconds between looks at Esc
SHOW_AFTER = 0.3  # seconds; quicker jobs would only make the sign on screen flicker

lock = threading.RLock()  # the keyboard and the clipboard: one user at a time


@dataclass(eq=False)
class Drive:
    what: str  # "typing into Notepad"
    task: tasks.Task | None
    since: float = 0.0  # when it got its turn; 0 = still waiting for it
    stopped: threading.Event = field(default_factory=threading.Event)
    over: threading.Event = field(default_factory=threading.Event)


_drives: list[Drive] = []
_mine = threading.local()  # .drive: the one this thread is in


def now() -> Drive | None:
    """The job that has the keyboard right now."""
    return next((d for d in list(_drives) if d.since), None)


def shown() -> Drive | None:
    """The job to show on screen as "Toby is driving"."""
    drive = now()
    return drive if drive and time.time() - drive.since >= SHOW_AFTER else None


@contextlib.contextmanager
def hands(what: str):
    """Take the keyboard for this job, after the job that has it now. Inside another hands() it's the same job."""
    outer = getattr(_mine, "drive", None)
    if outer:
        yield outer
        return
    drive = _mine.drive = Drive(what, tasks.current())
    _drives.append(drive)
    try:
        with lock:
            check("did nothing")  # you may have stopped it while it waited
            drive.since = time.time()
            winapi.escape_pressed()  # forget an Esc from before
            threading.Thread(target=_watch_escape, args=(drive,), daemon=True, name="toby-escape").start()
            yield drive
    finally:
        drive.over.set()
        _drives.remove(drive)
        _mine.drive = None


def _watch_escape(drive: Drive) -> None:
    while not drive.over.wait(LOOK):
        if winapi.escape_pressed():
            stop()
            return


def check(done: str) -> None:
    """Right before every key press or click. done: what Toby says it did, if you stopped it."""
    from .tools import ToolError

    drive, task = getattr(_mine, "drive", None), tasks.current()
    if drive and drive.stopped.is_set():
        raise ToolError(f"you stopped me; I {done}")
    if task and task.cancelled.is_set():
        raise ToolError(f"cancelled; I {done}")


def note(how: str) -> None:
    """For a tool: a few words to show behind its step, like "with the keyboard"."""
    _mine.note = how


def take_note() -> str:
    """What the tool that just ran on this thread left with note()."""
    how, _mine.note = getattr(_mine, "note", ""), ""
    return how


def stop() -> bool:
    """Any thread: no more typing or clicking, by the job that's at it and those waiting. False: there was none."""
    stopping = list(_drives)
    for drive in stopping:
        drive.stopped.set()
        if drive.task:
            drive.task.cancelled.set()
            drive.task.resume.set()  # a paused task has to wake up to end
    return bool(stopping)
