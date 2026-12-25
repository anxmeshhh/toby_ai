"""Where the time of a task goes: AI thinking, each step, and every wait inside it.

    with timing.part("looking"):      # around whatever takes time
        ...

A part inside another one is taken off the outer one, so a second counts once and the parts add up to the task.
They go on the task (for its card) and in toby.log, with the skill's name but never your words.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time

log = logging.getLogger("toby.timing")

LOGGED = 0.05  # seconds; shorter parts would only fill the log
SHOWN = 0.1  # same, for the card
_mine = threading.local()  # .inside: seconds already counted by the parts inside the one that's open


@contextlib.contextmanager
def part(name: str, skill: str = ""):
    from . import tasks

    outer, _mine.inside = getattr(_mine, "inside", 0.0), 0.0
    start = time.monotonic()
    try:
        yield
    finally:
        took = time.monotonic() - start
        own, _mine.inside = took - _mine.inside, outer + took
        task = tasks.current()
        if task:
            task.times[name] = task.times.get(name, 0.0) + own
            if own >= LOGGED:
                log.info("task %s: %s%s %.2fs", task.id, name, f" ({skill})" if skill else "", own)


def looks(seconds: float, step: float):
    """for _ in looks(5, 0.25): look again and again for 5 seconds by the clock, however long one look takes.
    At least twice: some looks only count when the one before saw the same."""
    end, n = time.monotonic() + seconds, 0
    while n < 2 or time.monotonic() < end:
        yield
        time.sleep(step)
        n += 1


def words(task) -> str:
    """"looking 4.2s · AI thinking 3.1s", the longest first."""
    parts = sorted(dict(task.times).items(), key=lambda p: -p[1])  # a copy: the task may be adding one
    return " · ".join(f"{name} {seconds:.1f}s" for name, seconds in parts if seconds >= SHOWN)
