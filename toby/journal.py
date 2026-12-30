"""What Toby is in the middle of, kept on disk, so a crash can't lose it or make him do it twice.

    a task starts                    its request is saved
    a step wants to do something     that is saved first, and only then does it run
    the step is over                 done, failed, or unsure: it may have reached the outside
    the task is over                 its lines go. Only an unsure step stays, for a week

What is left after a crash says where he was; survive.py looks what is really done and goes on.

One small SQLite file, journal.db. Never in it: anything off the record, what was found or answered, and words that
look like a password, a key or a card number.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
import uuid

from . import config

log = logging.getLogger("toby.journal")
FILE = config.HOME / "journal.db"
RUN = uuid.uuid4().hex  # this start of Toby: lines with another one are from before
UNSURE_DAYS = 7
HIDE = "•••"
CANT_SAVE = "I couldn't save what I was about to do (is the disk full?), so I did nothing"

TABLES = """
CREATE TABLE IF NOT EXISTS task (key TEXT PRIMARY KEY, run TEXT, text TEXT, whole INTEGER, rule INTEGER, status TEXT,
    changes TEXT DEFAULT '[]', at REAL, tries INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS step (id INTEGER PRIMARY KEY, task TEXT, run TEXT, tool TEXT, what TEXT, state TEXT,
    out INTEGER, target TEXT, content TEXT, seen TEXT DEFAULT '{}', at REAL);
"""

_lock = threading.RLock()
_db: sqlite3.Connection | None = None


class Unsaved(Exception):
    """The disk is full or can't be written to."""


def _connect() -> sqlite3.Connection:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(FILE, timeout=2, check_same_thread=False)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(TABLES)
    except BaseException:
        db.close()
        raise
    return db


def close() -> None:
    global _db
    with _lock:
        if _db:
            _db.close()
        _db = None


def _set_aside() -> None:
    close()
    aside = FILE.with_name(f"{FILE.stem}.damaged-{dt.datetime.now():%Y%m%d-%H%M%S}{FILE.suffix}")
    os.replace(FILE, aside)
    for more in ("-wal", "-shm"):
        FILE.with_name(FILE.name + more).unlink(missing_ok=True)
    log.error("%s was damaged; it's kept as %s", FILE.name, aside.name)


def _do(work, surely: bool = False):
    """work(db) as one change: all of it or nothing. surely: on the disk before this returns, even if the power goes."""
    global _db
    with _lock:
        for last in (False, True):
            try:
                _db = _db or _connect()
                _db.execute(f"PRAGMA synchronous={'FULL' if surely else 'NORMAL'}")
                with _db:
                    return work(_db)
            except sqlite3.DatabaseError as exc:
                if last or type(exc) is not sqlite3.DatabaseError:  # its own kind: the file itself is damaged
                    raise
                _set_aside()


def _try(work, default=None):
    """For what mustn't stop the task when it can't be saved."""
    try:
        return _do(work)
    except (OSError, sqlite3.Error):
        log.warning("couldn't use the journal", exc_info=True)
        return default


# ---- nothing secret ------------------------------------------------------------------------------

_NAMED = re.compile(r"\b((?:password|passcode|passphrase|pwd|pin|otp|cvv|cvc|(?:api|secret|recovery) key|(?:security|login|sign-in|"
                    r"verification|recovery) code)s?)(\s*(?:is|are|=|:)\s*\S+|\s+\S*\d\S*)"
                    r"|\b(code)\s*(?:is|=|:)\s*\d{4,8}\b", re.I)
_LONG_NUMBER = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")


def clean(text: str) -> str:
    """The text without what looks like a secret. A guess, like clips.looks_secret."""
    from . import clips

    text = _NAMED.sub(lambda m: f"{m[1] or m[3]} {HIDE}", text)
    text = _LONG_NUMBER.sub(lambda m: HIDE if clips._is_card(m[0]) else m[0], text)
    # a short number alone can be a year or an amount: only next to "code" or "PIN" is it a secret (above)
    return re.sub(r"\S+", lambda m: HIDE if not re.fullmatch(r"\W*[\d-]{1,8}\W*", m[0]) and clips.looks_secret(m[0].strip("\"'“”.,;()"))
                  else m[0], text)


# ---- tasks ---------------------------------------------------------------------------------------

def begin(task) -> None:
    """The task starts, or goes on after a crash (it then has the key it had)."""
    from . import chat

    if task.secret or task.text == chat.HIDDEN or chat.off_record():
        return
    text = clean(task.text)
    task.saved = _try(lambda db: db.execute(
        "INSERT INTO task (key, run, text, whole, rule, status, at) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (key) DO UPDATE SET run = excluded.run, status = excluded.status, tries = tries + 1",
        (task.key, RUN, text, text == task.text, bool(task.work), "cancelled" if task.cancelled.is_set() else "running", time.time())) and True, False)
    if task.changes:  # you were quicker
        changed(task)


def status(task, now: str) -> None:
    """You paused it, it goes on, or you stopped it."""
    if task.saved:
        _try(lambda db: db.execute("UPDATE task SET status = ? WHERE key = ?", (now, task.key)))


def changed(task) -> None:
    """You changed what it should do."""
    if task.saved:
        notes = json.dumps([{"kind": c["kind"], "note": clean(c["note"])} for c in task.changes], ensure_ascii=False)
        _try(lambda db: db.execute("UPDATE task SET changes = ? WHERE key = ?", (notes, task.key)))


def closing() -> None:
    """You close Toby: what is going then isn't a crash, so he won't go on with it by himself."""
    _try(lambda db: db.execute("UPDATE task SET status = 'closed' WHERE run = ? AND status != 'cancelled'", (RUN,)))


def finish(task) -> None:
    if task.saved:
        task.saved = False
        forget(task.key)


def forget(key: str) -> None:
    """The task is over: its lines go, except a step that may have reached the outside."""
    def drop(db):
        db.execute("DELETE FROM step WHERE task = ? AND NOT (out AND state = 'unsure')", (key,))
        db.execute("DELETE FROM task WHERE key = ?", (key,))

    _try(drop)


# ---- steps ---------------------------------------------------------------------------------------

_WHO = ("to", "chat", "window")
_HOW = {"app", "box", "draft", "size", "alone", "search", "send", "press_enter", "others", *_WHO}  # not what is sent


def _about(args: dict) -> tuple[str, str]:
    """(who it's for, a fingerprint of what it's about), so the same step is known again without keeping its text."""
    who = next((str(args[k]) for k in _WHO if args.get(k)), "")
    rest = {k: " ".join(v.split()).casefold() if isinstance(v, str) else v for k, v in args.items()
            if k not in _HOW and v and isinstance(v, (str, int, float, list))}
    return " ".join(who.split()).casefold(), hashlib.sha256(json.dumps(rest, sort_keys=True, default=str).encode()).hexdigest()


def wants(task, tool: str, args: dict, what: str, out: bool) -> int:
    """This step is about to be asked about, or to run. Returns its number: 0 when nothing is kept, -1 when it couldn't be.
    out: it may reach something outside this PC, or can't be taken back (limits.reaches_out)."""
    if not task or not task.saved:
        return 0
    who, content = _about(args)
    text = clean(task.text)  # it can be clearer by now: "do that again" became the job itself

    def add(db):
        db.execute("UPDATE task SET text = ?, whole = ? WHERE key = ?", (text, text == task.text, task.key))
        return db.execute("INSERT INTO step (task, run, tool, what, state, out, target, content, at) VALUES (?, ?, ?, ?, 'asked', ?, ?, ?, ?)",
                          (task.key, RUN, tool, clean(what), out, clean(who), content, time.time())).lastrowid

    return _try(add, -1)


def doing(step: int, seen: dict, out: bool) -> None:
    """Right before it runs. seen: how things are now, to tell after a crash whether it happened (survive.before).
    Raises Unsaved when a step that reaches the outside couldn't be saved: then it mustn't run."""
    if not step:
        return
    try:
        if step > 0:
            return _do(lambda db: db.execute("UPDATE step SET state = 'doing', seen = ? WHERE id = ?", (json.dumps(seen), step)) and None, surely=out)
    except (OSError, sqlite3.Error):
        log.warning("couldn't save a step", exc_info=True)
    if out:
        raise Unsaved(CANT_SAVE)


def over(step: int, state: str) -> None:
    """state: done, failed, or unsure (only for a step that reaches the outside)."""
    def note(db):
        db.execute("UPDATE step SET state = CASE WHEN ? = 'unsure' AND NOT out THEN 'failed' ELSE ? END WHERE id = ?", (state, state, step))
        if state == "done":  # you said yes to doing it anyway, so the doubt about the one before is over
            db.execute("DELETE FROM step WHERE state = 'unsure' AND out AND id < ? AND (content, target) IN "
                       "(SELECT content, target FROM step WHERE id = ? AND out)", (step, step))

    if step > 0:
        _try(note)


def _same(a: str, b: str) -> bool:
    """"Sam" and "Sam Smith" can be the same one. So can one he couldn't name."""
    a, b = set(re.findall(r"\w+", a)), set(re.findall(r"\w+", b))
    return a <= b or b <= a


def twin(task, tool: str, args: dict) -> tuple[str, bool] | None:
    """A step like this one that was done, or may have been. (what it was, True): this very task did exactly this before the
    restart. (a sentence for the question, False): you decide. Only for a step that reaches the outside."""
    who, content = _about(args)
    key = task.key if task else ""

    def find(db):
        # "doing" from an earlier start: nobody has looked yet
        same = db.execute("SELECT what, target, task = ? AND run != ? FROM step WHERE out AND content = ? AND at > ? AND "
                          "(state = 'unsure' OR run != ? AND (state = 'doing' OR state = 'done' AND task = ?)) ORDER BY id DESC",
                          (key, RUN, content, time.time() - UNSURE_DAYS * 86400, RUN, key)).fetchall()
        for what, target, mine in same:
            if _same(clean(who), target):
                return (what, True) if mine else (f"I may have done this already: {what}.", False)
        # the AI may say it in other words this time: then you decide
        like = db.execute("SELECT what FROM step WHERE out AND tool = ? AND task = ? AND run != ? AND state IN ('done', 'unsure', 'doing') "
                          "ORDER BY id DESC", (tool, key, RUN)).fetchone()
        return (f"Before the restart I did this: {like[0]}.", False) if like else None

    return _try(find)


# ---- after a restart -----------------------------------------------------------------------------

def left() -> list[dict]:
    """The tasks of an earlier start that never ended, oldest first, each with its steps."""
    def find(db):
        db.row_factory = sqlite3.Row
        try:
            tasks = [dict(t) for t in db.execute("SELECT * FROM task WHERE run != ? ORDER BY at", (RUN,))]
            for t in tasks:
                t["changes"] = json.loads(t["changes"])
                t["steps"] = [{**dict(s), "seen": json.loads(s["seen"])}
                              for s in db.execute("SELECT * FROM step WHERE task = ? ORDER BY id", (t["key"],))]
            return tasks
        finally:
            db.row_factory = None

    return _try(find, [])
