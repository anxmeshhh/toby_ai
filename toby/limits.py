"""What a task may cost: how long it works, and how much AI it uses.

Only Toby's own time counts. While it waits for your OK, or you paused it, the clock stands still.
"""

from __future__ import annotations

import contextlib
import time


@contextlib.contextmanager
def your_turn(task):
    """Around everything that waits for you."""
    began = time.time()
    try:
        yield
    finally:
        if task:
            task.waited += time.time() - began


def count(task, tokens: int) -> None:
    if task:
        task.tokens += int(tokens or 0)


def worked(task) -> float:
    """Seconds Toby has spent on it."""
    if not task.started:
        return 0.0
    return max(0.0, (task.finished or time.time()) - task.started - task.waited)
