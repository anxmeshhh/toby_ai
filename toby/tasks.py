"""Many requests at once.

Every request becomes a Task. Up to MAX_PARALLEL run side by side, each on its own
worker thread; the rest wait in the queue and start as soon as a slot frees up.

    "open notes and write xyz"   ─► task 1  running
    "check my calendar"          ─► task 2  running
    "find my resume"             ─► task 3  running
    "what's the weather"         ─► task 4  queued … starts when one finishes

A task knows its own steps (each tool it ran, ✓/✗) and its answer, which is what the
HUD's task cards and mini mode show. Code running inside a task can ask
`tasks.current()` which task it belongs to (a thread-local), so tool calls and
Allow/Deny prompts get filed under the right task.

Cancelling can't interrupt an AI request already in flight, but the task's next tool
call is refused and its answer is dropped.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger("toby.tasks")

MAX_PARALLEL = 3
KEEP = 30  # finished tasks kept for the task list
_local = threading.local()

STATUS_WORDS = {"queued": "Waiting its turn", "running": "Working", "waiting": "Needs your OK",
                "done": "Done", "failed": "Didn't work", "cancelled": "Cancelled"}


def current() -> Task | None:
    """The task the calling thread is working on (None outside a task)."""
    return getattr(_local, "task", None)


@dataclass
class Task:
    id: int
    text: str
    spoken: bool = False
    status: str = "queued"  # queued, running, waiting, done, failed, cancelled
    steps: list[list] = field(default_factory=list)  # [description, ok: True/False/None while running]
    reply: str = ""
    ok: bool = True
    created: float = field(default_factory=time.time)
    finished: float = 0.0
    cancelled: threading.Event = field(default_factory=threading.Event)
    asking: tuple[str, dict] | None = None  # the tool waiting for your OK, for the HUD

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running", "waiting")

    @property
    def last_step(self) -> str:
        return self.steps[-1][0] if self.steps else ""


class Runner:
    """work(text) -> (reply, ok) does a request; on_done(task) is called (from the
    worker thread) when a task finishes, fails or is cancelled."""

    def __init__(self, work, on_done):
        self.work, self.on_done = work, on_done
        self.tasks: list[Task] = []
        self.lock = threading.Lock()
        self.ids = itertools.count(1)

    def submit(self, text: str, spoken: bool = False) -> Task:
        task = Task(next(self.ids), text, spoken)
        with self.lock:
            self.tasks.append(task)
            done = [t for t in self.tasks if not t.active]
            for old in done[:-KEEP]:
                self.tasks.remove(old)
        self._pump()
        return task

    def active(self) -> list[Task]:
        return [t for t in self.tasks if t.active]

    def cancel(self, task_id: int) -> None:
        for t in self.tasks:
            if t.id == task_id and t.active:
                t.cancelled.set()
                if t.status == "queued":  # never started: finished right away
                    t.status, t.finished = "cancelled", time.time()
                    self.on_done(t)

    def _pump(self) -> None:
        with self.lock:
            free = MAX_PARALLEL - sum(t.status in ("running", "waiting") for t in self.tasks)
            starting = [t for t in self.tasks if t.status == "queued"][:max(0, free)]
            for t in starting:
                t.status = "running"
        for t in starting:
            threading.Thread(target=self._run, args=(t,), daemon=True, name=f"toby-task-{t.id}").start()

    def _run(self, task: Task) -> None:
        _local.task = task
        try:
            reply, ok = self.work(task.text)
        except Exception:
            log.exception("task %s failed", task.id)
            reply, ok = "Something broke on my side. Run  toby logs  in a terminal to see why.", False
        finally:
            _local.task = None
        task.reply, task.ok = reply, ok
        task.status = "cancelled" if task.cancelled.is_set() else "done" if ok else "failed"
        task.finished = time.time()
        self.on_done(task)
        self._pump()
