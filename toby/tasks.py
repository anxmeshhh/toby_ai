"""Many requests at once.

Every request becomes a Task. Up to MAX_PARALLEL run side by side, each on its own
worker thread; the rest wait in the queue and start as soon as a slot frees up.

    "open notes and write xyz"   ─► task 1  running
    "check my calendar"          ─► task 2  running
    "find my resume"             ─► task 3  running
    "what's the weather"         ─► task 4  queued … starts when one finishes
    "open spotify"               ─► task 5  needs no AI, so it doesn't wait (need_ai)

A task knows its own steps (each tool it ran, ✓/✗) and its answer, which is what the
HUD's task cards and mini mode show. Code running inside a task can ask
`tasks.current()` which task it belongs to (a thread-local), so tool calls and
Allow/Deny prompts get filed under the right task.

Steering a task while it runs (v2). Every task has an inbox that it reads at each
checkpoint, which is the moment before it runs its next tool:

    cancel     the next tool call is refused and the answer is dropped
    pause      the task waits at its next checkpoint until resumed (the next in line takes its slot)
    redirect   "don't answer them": the next tool is skipped and the AI gets your note
    priority   higher-priority tasks leave the queue first
    move       a waiting task goes before or after another one, or last

An AI request already in flight can't be interrupted; steering takes effect at the next step.
"""

from __future__ import annotations

import itertools
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from . import journal, limits, private, timing, winapi

log = logging.getLogger("toby.tasks")

MAX_PARALLEL = 3
KEEP = 30  # finished tasks kept for the task list
_local = threading.local()
CHANGED = "note: before this step ran, the user changed this task"  # how a redirect reaches the AI
# what each kind of change means for the rest of the job (AIs often drop the old request, or mix the two up)
KINDS = {"add": "an extra: do this too, and keep everything else",
         "change": "a correction: it replaces the part it talks about, and the rest stays",
         "drop": "leave this out; if it's already done, say so"}

STATUS_WORDS = {"queued": "Waiting its turn", "running": "Working", "waiting": "Needs your OK",
                "paused": "Paused", "done": "Done", "failed": "Didn't work", "cancelled": "Cancelled"}


def current() -> Task | None:
    """The task the calling thread is working on (None outside a task)."""
    return getattr(_local, "task", None)


def from_afar() -> bool:
    """Whether the calling thread does something you asked for on your phone."""
    task = current()
    return bool(task and task.afar)


def hides() -> bool:
    """Whether you asked on a phone that may not see the log and memory: then not in words either."""
    return from_afar() and not current().sees


class Gone(Exception):
    """You cancelled the task while it waited in line for the AI: there's nothing left to do or say."""


def need_ai() -> None:
    """Called before the AI is asked. A task that started ahead of the line, because it might not need the AI, waits here."""
    task = current()
    if task and not task.slot:
        task.on_ai(task)


def place(task: Task) -> tuple[int, int]:
    """Sort key: the order in which waiting tasks start."""
    return -task.priority, task.id


@dataclass
class Task:
    id: int
    text: str
    spoken: bool = False
    status: str = "queued"  # queued, running, waiting, paused, done, failed, cancelled
    steps: list[list] = field(default_factory=list)  # [description, ok: True/False/None while running, why not, checked]: see steps.py
    reply: str = ""
    ok: bool = True
    created: float = field(default_factory=time.time)
    finished: float = 0.0
    cancelled: threading.Event = field(default_factory=threading.Event)
    asking: tuple[str, dict] | None = None  # the tool waiting for your OK, for the HUD
    priority: int = 0  # higher leaves the queue first
    parent: int | None = None  # the task this one was split from
    started: float = 0.0
    retries: int = 0  # tool calls repeated after a network error
    inbox: list[str] = field(default_factory=list)  # redirect notes, read at the next checkpoint
    changes: list[dict] = field(default_factory=list)  # every redirect: {"kind", "note", "seen": the AI got it}
    did: list[str] = field(default_factory=list)  # its changes in buddy's log, oldest first ("undo that step")
    window: int = field(default_factory=lambda: winapi.last_window)  # where you were when you asked
    resume: threading.Event = field(default_factory=threading.Event)  # cleared while paused
    on_pause: Callable = lambda: None  # the runner starts the next one in line
    slot: bool = True  # False: it started ahead of the line, without one of the MAX_PARALLEL places
    on_ai: Callable = lambda task: None  # the runner lets it wait in line
    turn: threading.Event = field(default_factory=threading.Event)  # its wait in line is over
    plan: object = None  # plans.Plan, once you were shown its steps
    secret: str = ""  # off the record: your real words, then the answer until it's shown; text and reply don't say
    private: bool = field(default_factory=lambda: private.on())  # you asked for it in private mode: it stays that way to its end
    work: Callable | None = None  # does this instead of the runner's own work: a rule's steps (automations.py)
    key: str = field(default_factory=lambda: uuid.uuid4().hex)  # its name in the journal, the same after a restart
    saved: bool = False  # the journal has it (journal.py)
    back: object = None  # survive.Back: it's a task from before a restart, and goes on where it was
    behind: int = 0  # it waits for this task, which uses the same window, file or account (claims.py)
    # what beta's 6d features keep on a task
    allowed: set = field(default_factory=set)  # details.OK: skills, or exact steps, you OK'd for the rest of this task. Never save these
    tokens: int = 0  # AI usage so far
    skills: set[str] = field(default_factory=set)  # what it used: decides which voice may tell you about it (overlay.py)
    waited: float = 0.0  # seconds spent paused or waiting for your OK: that's not Toby's time (limits.py)
    waiting_since: float = 0.0  # 0 = not waiting now
    max_seconds: float = 0.0  # "give up after 10 minutes"; 0 = no limit
    max_tokens: int = 0
    times: dict[str, float] = field(default_factory=dict)  # seconds by what they went to (timing.py)
    afar: bool = False  # it came from your phone, so maybe nobody is here to press STOP
    sees: bool = False  # ... and that phone may see the log and memory

    def __post_init__(self):
        self.resume.set()

    @property
    def active(self) -> bool:
        return self.status in ("queued", "running", "waiting", "paused")

    @property
    def holds_slot(self) -> bool:
        """Started and not finished: running, waiting for an OK, or paused mid-way."""
        return self.working or (self.status == "paused" and bool(self.started))

    @property
    def working(self) -> bool:
        return self.status in ("running", "waiting")

    @property
    def takes_slot(self) -> bool:
        """Counts towards MAX_PARALLEL. A paused task doesn't, or "pause everything" would block new requests. Nor does a
        cancelled one: it only waits for an answer nobody will see."""
        return self.slot and self.working and not self.cancelled.is_set()

    def checkpoint(self) -> str | None:
        """Called by the worker before each step: waits while paused and returns any
        redirect notes, joined, or None. Cancelling also ends a pause."""
        if not self.resume.is_set():
            self.status = "paused"
            self.on_pause()
            journal.status(self, "paused")
            # shortcut: once resumed it goes on at once, so for a while more than MAX_PARALLEL can run;
            # make it wait for a free slot if that ever hits the AI's rate limit
            while not self.resume.wait(0.1) and not self.cancelled.is_set():
                pass
            if self.status == "paused":
                self.status = "running"
            if not self.cancelled.is_set():
                journal.status(self, "running")
        return self.take()

    def take(self) -> str | None:
        """The redirect notes nobody has read yet, joined, or None."""
        notes = []
        while self.inbox:  # one by one: another thread may be adding one
            notes.append(self.inbox.pop(0))
        for c in self.changes:
            c["seen"] = c["seen"] or c["note"] in notes
        for note in notes:
            limits.take(self, note)  # "task 2: give up after 10 minutes"
        if notes:
            self.allowed.clear()  # an OK for the rest was for the task as it was
            if self.plan:
                self.plan.each = True  # you said yes to the old plan, not to the changed one
        return "; ".join(notes) or None

    def brief(self) -> str:
        """Every change so far, for the AI: it gets the whole list each time, so an earlier one isn't forgotten."""
        told = [f"{n}. \"{c['note']}\" ({KINDS[c['kind']]})" for n, c in enumerate(self.changes, 1)]
        return f"The user's changes so far, oldest first; a later one wins: {' '.join(told)}" if told else ""

    @property
    def last_step(self) -> str:
        return self.steps[-1][0] if self.steps else ""


class Runner:
    """work(text) -> (reply, ok) does a request; on_done(task) is called (from the
    worker thread) when a task finishes, fails or is cancelled. again(text) -> (reply, ok)
    goes on with a request you changed while its answer was being written.
    ahead: work calls need_ai() before it asks the AI, so a request can start while all places are taken."""

    def __init__(self, work, on_done, again=None, ahead: bool = False):
        self.work, self.on_done, self.again, self.ahead = work, on_done, again or work, ahead
        self.tasks: list[Task] = []
        self.lock = threading.Lock()
        self.ids = itertools.count(1)

    def submit(self, text: str, spoken: bool = False, priority: int = 0, parent: int | None = None,
               work: Callable | None = None, secret: str = "", afar: bool = False, sees: bool = False, back=None) -> Task:
        task = Task(next(self.ids), text, spoken, afar=afar or bool(back and back.afar), sees=sees, priority=priority, parent=parent, work=work, secret=secret,
                    on_pause=self._pump, on_ai=self._line_up, back=back)
        if back:
            task.key, task.changes = back.key, [{**c, "seen": True} for c in back.changes]
        with self.lock:
            self.tasks.append(task)
            done = [t for t in self.tasks if not t.active]
            for old in done[:-KEEP]:
                self.tasks.remove(old)
        self._pump()
        with self.lock:
            early = self.ahead and task.status == "queued"
            if early:
                task.status, task.started, task.slot = "running", time.time(), False
        if early:
            self._start(task)
        return task

    def active(self) -> list[Task]:
        return [t for t in self.tasks if t.active]

    def get(self, task_id: int) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def cancel(self, task_id: int) -> bool:
        t = self.get(task_id)
        if not (t and t.active):
            return False
        t.cancelled.set()
        t.resume.set()
        with self.lock:
            waiting = t.active and not t.started
            if waiting:  # never started: finished right away
                t.status, t.finished = "cancelled", time.time()
        t.turn.set()
        journal.status(t, "cancelled")
        if waiting:
            self.on_done(t)
        else:
            self._pump()  # its place is free now
        return True

    def pause(self, task_id: int) -> bool:
        t = self.get(task_id)
        if not (t and t.active and t.status != "paused"):
            return False
        t.resume.clear()
        if not t.started:
            t.status = "paused"  # stays out of the queue until resumed
        return True

    def resume(self, task_id: int) -> bool:
        t = self.get(task_id)
        if not (t and t.active and (t.status == "paused" or not t.resume.is_set())):
            return False
        t.resume.set()
        if not t.started:
            t.status = "queued"
            self._pump()
        return True

    def redirect(self, task_id: int, note: str, kind: str = "change") -> bool:
        with self.lock:  # so it can't slip in just after the task's last look at its inbox
            t = self.get(task_id)
            if not (t and t.active):
                return False
            t.changes.append({"kind": kind, "note": note, "seen": False})
            t.inbox.append(note)
        journal.changed(t)
        return True

    def prioritise(self, task_id: int, priority: int) -> bool:
        t = self.get(task_id)
        if not (t and t.active):
            return False
        t.priority = priority
        return True

    def first(self, task_id: int) -> bool:
        """Next in line, and awake if it was paused."""
        # the place comes before the wake-up, so it can't start from the back of the line
        moved = self.prioritise(task_id, max((t.priority for t in self.active()), default=0) + 1)
        self.resume(task_id)
        return moved

    def move(self, task_id: int, other: int | None = None, after: bool = False) -> bool:
        """Put a waiting task just before (or after) another waiting one, or last. False if one has started."""
        with self.lock:
            line = self.line()
            ids = [t.id for t in line]
            if task_id not in ids or task_id == other or other is not None and other not in ids:
                return False
            t = line.pop(ids.index(task_id))
            line.insert(len(line) if other is None else [x.id for x in line].index(other) + after, t)
            for place, x in enumerate(reversed(line)):  # the last one gets 0, so later requests still come after it
                x.priority = place
        return True

    def line(self) -> list[Task]:
        """Everything that hasn't started, in the order it will."""
        return sorted((t for t in list(self.tasks) if t.active and not t.started), key=place)

    def _pump(self) -> None:
        with self.lock:
            free = MAX_PARALLEL - sum(t.takes_slot for t in self.tasks)
            queue = [t for t in self.line() if t.status == "queued"]
            starting = queue[:max(0, free)]
            fresh = [t for t in starting if t.slot]  # the others have a thread already, waiting in _line_up
            for t in starting:
                t.status, t.started, t.slot = "running", time.time(), True
                t.turn.set()
        for t in fresh:
            self._start(t)

    def _start(self, task: Task) -> None:
        threading.Thread(target=self._run, args=(task,), daemon=True, name=f"toby-task-{task.id}").start()

    def _line_up(self, task: Task) -> None:
        """A task that started ahead needs the AI after all: from here on it waits its turn, like any other. Not when you only talk."""
        from . import chat

        if not task.cancelled.is_set() and chat.is_talk(task.secret or task.text):
            return
        with self.lock:
            if not task.cancelled.is_set():
                task.status, task.started = "queued", 0.0
        self._pump()
        task.turn.wait()
        if task.cancelled.is_set():
            raise Gone

    def _run(self, task: Task) -> None:
        from . import carry

        _local.task = task
        journal.begin(task)
        try:
            reply, ok = (task.work or self.work)(task.secret or task.text)
            while ok and not self._finish(task, reply):  # you changed it while the answer was being written
                more, ok = self.again(f"{task.text}\n(You just did this and answered: \"{reply[:500]}\". "
                                      f"But meanwhile the user changed it. {task.brief()} Do only what the changes "
                                      "still need, repeat nothing that's done, then answer for the whole request.)")
                reply = more if ok else f"{reply}\nThat was before your last change. I couldn't do the change: {more}"
        except Gone:
            if not task.active:  # cancel() has already said so
                journal.finish(task)
                return
            reply, ok = "Cancelled.", False
        except Exception:
            log.exception("task %s failed", task.id)
            reply, ok = "Something broke on my side. Run  toby logs  in a terminal to see why.", False
        finally:
            _local.task = None
            carry.over(task)
        if task.active:
            self._finish(task, reply, ok=False)
        journal.finish(task)
        timing.log.info("task %s took %.1fs: %s", task.id, task.finished - task.started, timing.words(task))
        self.on_done(task)
        self._pump()

    def _finish(self, task: Task, reply: str, ok: bool = True) -> bool:
        """The task is over; False (and it isn't) if it worked but a change came in that nobody has read."""
        with self.lock:
            if ok and not task.cancelled.is_set() and not task.work and not task.secret and task.take():
                return False
            if task.secret:
                task.secret, reply = reply, reply and task.text
            task.reply, task.ok = reply, ok
            task.finished = time.time()
            task.status = "cancelled" if task.cancelled.is_set() else "done" if ok else "failed"
        return True


# ---- watches: things to keep an eye on -------------------------------------------------
# A watch only looks, now and then, and speaks once. It never takes one of the task slots:
# all watches share one thread, which sleeps between checks and ends when none are left.

GIVE_UP = 5  # failed checks in a row before a watch says it can't go on


@dataclass
class Watch:
    id: int
    what: str  # "sam to write", for the Tasks page
    check: Callable[[], str | None]  # what to say once it happened, or None: not yet
    every: float  # seconds between checks
    tell: Callable[[str], None]
    next: float = 0.0
    status: str = "watching"  # watching, done, failed, cancelled
    said: str = ""
    failures: int = 0
    created: float = field(default_factory=time.time)
    finished: float = 0.0
    private: bool = False  # you asked for it off the record: it stays on this PC's screen


class Watches:
    def __init__(self):
        self.all: list[Watch] = []
        self.ids = itertools.count(1)
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.thread: threading.Thread | None = None
        self.fired: Callable[[Watch], None] | None = None  # rules that wait for a watch listen here (automations.py)

    def active(self) -> list[Watch]:
        return [w for w in list(self.all) if w.status == "watching"]

    def add(self, what: str, check: Callable[[], str | None], every: float, tell: Callable[[str], None]) -> Watch:
        watch = Watch(next(self.ids), what, check, every, tell, next=time.time() + every, private=bool((task := current()) and task.private))
        with self.lock:
            self.all = [w for w in self.all if w.status == "watching"] + [watch]
            if not self.thread:
                self.thread = threading.Thread(target=self._loop, daemon=True, name="toby-watches")
                self.thread.start()
        self.wake.set()
        return watch

    def cancel(self, watch_id: int) -> bool:
        with self.lock:
            return any(self._finish(w, "cancelled") for w in self.all if w.id == watch_id)

    def _finish(self, watch: Watch, status: str) -> bool:
        """Ends a watch once; the caller holds the lock. False if it had already ended."""
        if watch.status != "watching":
            return False
        watch.status, watch.finished = status, time.time()
        return True

    def tick(self, now: float) -> None:
        """Run every check that is due."""
        for w in self.active():
            if w.next > now:
                continue
            w.next = now + w.every
            try:
                said, status = w.check(), "done"
                w.failures = 0
            except Exception as exc:  # one bad moment (offline, a busy site) is normal; many in a row isn't
                if private.on():  # it couldn't look; it goes on when you end that
                    continue
                w.failures += 1
                log.info("watch %s: check failed (%s)", w.id, type(exc).__name__)
                said, status = None, "failed"
                if w.failures >= GIVE_UP:
                    said = f"I stopped watching {w.what}: {exc}"
            if not said:
                continue
            with self.lock:
                ended = self._finish(w, status)  # False when you cancelled it during the check
                w.said = said if ended else ""
            if ended:
                w.tell(said)
                if status == "done" and self.fired:
                    self.fired(w)

    def _loop(self) -> None:
        while True:
            with self.lock:
                waiting = [w.next for w in self.all if w.status == "watching"]
                if not waiting:
                    self.thread = None
                    return
            self.wake.wait(max(0.0, min(waiting) - time.time()))
            self.wake.clear()
            try:
                self.tick(time.time())
            except Exception:
                log.exception("watching failed")


watches = Watches()
