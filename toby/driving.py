"""Toby's hands on your keyboard: who is using them now, and how to stop them at once.

There is one keyboard, so jobs that type or click take turns. Every skill that does so works like this:

    with driving.hands("typing into Notepad"):
        driving.check("typed nothing")      # right before every key press or click
        ...

check() raises a ToolError as soon as you stopped Toby. stop() also cancels the task, so the AI doesn't
try again another way, and it stops the jobs that were waiting for their turn. While Toby has the
keyboard, Esc in any app and Toby's hotkey both call it.

check() also waits while you use the mouse or keyboard yourself, and goes on when you've stopped.

At a login, a CAPTCHA or a code, a skill calls your_turn(why): the task pauses, the keyboard is yours, and
"go on" carries on. After that the skill must look at the screen again, because everything may have changed.
"""

from __future__ import annotations

import contextlib
import logging
import re
import threading
import time
from dataclasses import dataclass, field

from . import buddy, limits, tasks, timing, winapi

log = logging.getLogger("toby.driving")

LOOK = 0.02  # seconds between looks at Esc
QUIET, PATIENCE = 0.8, 60  # seconds without you touching anything before Toby goes on; and how long it waits for that
IN_USE = "you were using the PC"  # how that error starts: core tells you itself, without the AI
OWN = 0.15  # seconds; input this soon after Toby's own key press is that key press
POINT = 0.7  # seconds to say stop: while a button or box is outlined, and always before something is sent
SHOW_AFTER = 0.3  # seconds; quicker jobs would only make the sign on screen flicker

GO_ON = re.compile(r"(?:(?:ok|okay|yes|now)[, ]+)?(?:(?:you can )?(?:go on|carry on|go ahead|continue|resume)(?: now)?|(?:i'?m |all )?done"
                   r"|(?:it'?s )?your turn)(?:,? (?:toby|please))*")

show_first = False  # the bar turns this on when it's there to draw the cursor and the outline, and you want them
watch_typing = False  # the bar turns this on: messages are typed letter by letter, so you can follow

lock = threading.RLock()  # the keyboard and the clipboard: one user at a time


@dataclass(eq=False)
class Drive:
    what: str  # "typing into Notepad"
    task: tasks.Task | None
    since: float = 0.0  # when it got its turn; 0 = still waiting for it
    yours: str = ""  # why it's holding still for you now; "" = Toby is driving
    handed: bool = False  # you have to do something first, and then say "go on"
    holds: int = 0  # how often it held still: you may have moved the cursor meanwhile
    quiet_from: float = 0.0  # what you did before this doesn't count
    stopped: threading.Event = field(default_factory=threading.Event)
    over: threading.Event = field(default_factory=threading.Event)
    step: str = ""  # the part it's at: "pressing “Export”"
    aim: tuple[int, int, int, int] | None = None  # what to outline now: left, top, right, bottom on the screen
    window: int = 0  # the one it works in
    at: tuple[int, int] | None = None  # the spot it works at, for Toby's own cursor (cursor.py)


_drives: list[Drive] = []
_held: list[tasks.Task] = []  # the ones that wait for your answer or for another try: stop() ends those too
_mine = threading.local()  # .drive: the one this thread is in; .drove: when its last one in this step ended
SAME_JOB = 2.0  # seconds; an Esc this soon after the last part of a step was meant for it


def now() -> Drive | None:
    """The job that has the keyboard right now, else one that waits for you to do something."""
    started = [d for d in list(_drives) if d.since]
    return next((d for d in started if not d.handed), started[0] if started else None)


def shown() -> Drive | None:
    """The job to show on screen as "Toby is driving"."""
    drive = now()
    return drive if drive and time.time() - drive.since >= SHOW_AFTER else None


def pointers() -> list[tuple[Drive, tuple[int, int], int]]:
    """The jobs to show a cursor for: (the job, its spot, its place in the line). 0: it had its turn at the keyboard
    already. 1, 2 …: it still waits for that, at the spot of the job that has the keyboard. None if you turned it off."""
    if not show_first:
        return []
    drives, at_work = list(_drives), now()
    found = [(d, d.at, 0) for d in drives if d.since and d.at]
    if at_work and at_work.at:
        found += [(d, at_work.at, i) for i, d in enumerate((d for d in drives if not d.since), 1)]
    return found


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
        with timing.part("waiting for the keyboard"):
            lock.acquire()
        try:
            check("did nothing")  # you may have stopped it while it waited
            if winapi.locked():
                from .tools import ToolError

                raise ToolError("the PC is locked, and I can't work in apps then, so I did nothing. It has to be unlocked first")
            drive.since = drive.quiet_from = time.time()
            from_here()
            _mine.used = True
            if winapi.escape_pressed() and time.monotonic() - getattr(_mine, "drove", -SAME_JOB) < SAME_JOB:
                stop()  # between two parts of one step; an older Esc wasn't for Toby
                check("did nothing more")
            threading.Thread(target=_watch_escape, args=(drive,), daemon=True, name="toby-escape").start()
            yield drive
        finally:
            lock.release()
    finally:
        drive.over.set()
        _drives.remove(drive)
        _mine.drive, _mine.drove = None, time.monotonic()


def _watch_escape(drive: Drive) -> None:
    while not drive.over.wait(LOOK):
        if winapi.escape_pressed() and stop(by_key=True):
            return


def new_step() -> None:
    """Another step: go_back() no longer means the window of the last one."""
    _mine.was, _mine.drove = 0, -SAME_JOB


@contextlib.contextmanager
def stoppable():
    """Around a wait without the keyboard, for your answer or for another try: stop() ends the task in there as well."""
    task = tasks.current()
    if task:
        _held.append(task)
    try:
        yield
    finally:
        if task:
            _held.remove(task)
        _mine.drove = -SAME_JOB  # an Esc in there was your answer


def pause(seconds: float) -> None:
    """time.sleep(), but over as soon as you stop Toby. check() after this."""
    drive, task = getattr(_mine, "drive", None), tasks.current()
    while seconds > 0 and not (drive and drive.stopped.is_set() or task and task.cancelled.is_set()):
        began = time.monotonic()
        time.sleep(min(seconds, LOOK))
        seconds -= max(LOOK, time.monotonic() - began)


def from_here() -> None:
    """go_back() means the window you're in now, unless this step already had one."""
    if not getattr(_mine, "was", 0):
        _mine.was = winapi.front()


def go_back(win: winapi.Window) -> None:
    """The work in `win` is done: back to the window you were in, unless you went somewhere else yourself."""
    was, now = winapi.window(getattr(_mine, "was", 0)), winapi.window(winapi.front())
    if was and now and was.hwnd != now.hwnd and now.exe.lower() == win.exe.lower() and win.hwnd not in winapi.family(was.hwnd):
        winapi.focus(was.hwnd)


def check(done: str, hold: bool = True) -> None:
    """Right before every key press or click. done: what Toby says it did, if you stopped it.
    hold: also wait while you use the PC."""
    from .tools import ToolError

    drive, task = getattr(_mine, "drive", None), tasks.current()
    if drive and drive.stopped.is_set():
        raise ToolError(f"you stopped me; I {done}")
    if task and task.cancelled.is_set():
        raise ToolError(f"cancelled; I {done}")
    if hold and drive and drive.since and not drive.yours and _you_acted(drive):
        _hold_still(drive, done)


def wait_for_pause(done: str) -> None:
    """Before Toby takes the front from the app you're working in: never in the middle of a word or a click."""
    drive, idle = getattr(_mine, "drive", None), winapi.idle_seconds()
    if drive and not drive.yours and idle < QUIET and time.time() - idle > winapi.last_sent + OWN:
        _hold_still(drive, done)


def _you_acted(drive: Drive) -> bool:
    return time.time() - winapi.idle_seconds() > max(drive.quiet_from, winapi.last_sent) + OWN


def _hold_still(drive: Drive, done: str) -> None:
    from .tools import ToolError

    drive.yours, end = "go on working, I'll use your next pause", time.time() + PATIENCE
    try:
        with limits.your_turn(drive.task), timing.part("holding still"):
            while winapi.idle_seconds() < QUIET:
                check(done)
                if time.time() > end:
                    raise ToolError(f"{IN_USE}, so I gave up {drive.what}: I {done}")
                time.sleep(0.05)
    finally:
        drive.yours = ""
    drive.holds += 1
    drive.quiet_from = time.time()


def your_turn(why: str, done: str) -> None:
    """Hand the keyboard to you, and wait until you say "go on". why: "it asks for your password".
    Look at the screen again after this: nothing is sure to be as it was."""
    from .tools import ToolError

    drive, task = getattr(_mine, "drive", None), tasks.current()
    if not drive or not task:  # nothing that could be paused
        raise ToolError(f"{why}, so I {done}. Ask the user to do that part, and to ask again after it")
    drive.yours, drive.handed, task.status = why, True, "paused"
    task.resume.clear()
    task.on_pause()  # the next one in line may start
    buddy.notify(f"Your turn: {why}. Do that part yourself, and say \"go on\" when you're done.", "your turn",
                 asked=True, urgent=True)
    free = threading.Condition(lock)
    try:
        with limits.your_turn(task):
            while not task.resume.is_set() and not drive.stopped.is_set():
                free.wait(0.1)  # other jobs may use the keyboard meanwhile
    finally:
        drive.yours, drive.handed = "", False
        task.resume.set()
        task.status = "running"
    drive.holds += 1
    drive.quiet_from = time.time()
    check(done)
    if task.inbox:  # the AI reads it before the next step
        raise ToolError(f"the user changed the task meanwhile, so I {done}")


LAST_CHANCE = 3.0  # seconds to stop a message that goes out without a question


@timing.part("time to say stop")
def last_chance(what: str, text: str) -> None:
    """Count down before something is sent, with the STOP button on screen. Raises when you stopped it.
    It counts on while you work in another app. what: "sending to Mom"."""
    from .tools import ToolError

    with hands(what) as drive:
        left = LAST_CHANCE
        while left > 0:
            drive.step = f"{what} in {int(left + 0.99)}: “{text}”"
            drive.stopped.wait(0.1)
            check("sent nothing", hold=False)
            if drive.task and drive.task.inbox:
                raise ToolError("the user changed the task meanwhile, so I sent nothing")
            left -= 0.1


def waits_for_you() -> bool:
    """Whether a job waits for you to do something at the PC, like a login."""
    return any(d.handed for d in list(_drives))


def go_on(said: str = "") -> bool:
    """You did your part (said: your words, if you said it). False: nothing was waiting for that."""
    waiting = [d for d in list(_drives) if d.handed]
    if not waiting or said and not GO_ON.fullmatch(said.lower().replace("’", "'").strip(" .!")):
        return False
    for drive in waiting:
        drive.task.resume.set()
    return True


def arrive(hwnd: int) -> None:
    """This job's window is in front now: that's where Toby is, until it points at something in it."""
    drive = getattr(_mine, "drive", None)
    if drive and drive.window != hwnd:
        drive.window, rect = hwnd, winapi.place(hwnd)
        drive.at = _middle(rect) if rect else None


def _middle(rect: tuple[int, int, int, int]) -> tuple[int, int]:
    return (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2


def point(rect: tuple[int, int, int, int] | None, step: str) -> bool:
    """Say what's next ("pressing “Export”"), outline it, and give the user a moment to say stop.
    True: that took time, so check() and look at the window again."""
    drive = getattr(_mine, "drive", None)
    if drive:
        drive.step = step
    if not (drive and rect and rect[2] > rect[0] and rect[3] > rect[1]):
        return False
    drive.at = _middle(rect)
    if not show_first:
        return False
    drive.aim = rect
    try:
        with timing.part("time to say stop"):
            drive.stopped.wait(POINT)
    finally:
        drive.aim = None
    return True


def last_moment() -> None:
    """Before something is sent or can't be taken back, also when nothing is outlined: time to see it and say stop.
    check() and look at the window again after this."""
    with timing.part("time to say stop"):
        pause(POINT)


def note(how: str) -> None:
    """For a tool that works in an app: a few words to show behind its step, like "with the keyboard"."""
    _mine.note, _mine.used = how, True


def used() -> bool:
    """Whether this thread worked in an app since the last time you asked."""
    was, _mine.used = getattr(_mine, "used", False), False
    return was


def take_note() -> str:
    """What the tool that just ran on this thread left with note()."""
    how, _mine.note = getattr(_mine, "note", ""), ""
    return how


def stop(by_key: bool = False) -> bool:
    """Any thread: no more typing or clicking, by the job that's at it and those waiting, and no more open questions or
    tries. False: there was nothing to stop.
    by_key: Esc or the hotkey. Not while it's your turn, because then your keys are your own."""
    drive = now()
    if by_key and (not drive or drive.handed):
        return False
    stopping, held = list(_drives), list(_held)
    for drive in stopping:
        drive.stopped.set()
    for task in [d.task for d in stopping if d.task] + held:
        task.cancelled.set()
        task.resume.set()  # a paused task has to wake up to end
    return bool(stopping or held)


winapi.before_keys = lambda: check("pressed nothing more", hold=False)
