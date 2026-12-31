"""What Toby is in the middle of, kept on disk, so a crash can't lose it or make him do it twice.

    a task starts                    its request is saved
    a step wants to do something     that is saved first, and only then does it run
    the step is over                 done, failed, or unsure: it may have reached the outside
    the task is over                 its lines go. Only an unsure step stays, for a week

What is left after a crash says where he was; survive.py looks what is really done and goes on.

One small SQLite file, journal.db. Never in it: anything off the record, what was found or answered, and words that
look like a password, a key or a card number. It also has the ways back for "undo that" (ways.py), with copies of files
from before a change, encrypted by Windows for your account and cleaned up after a while.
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

from . import config, private

log = logging.getLogger("toby.journal")
FILE = config.HOME / "journal.db"
RUN = uuid.uuid4().hex  # this start of Toby: lines with another one are from before
UNSURE_DAYS = 7
HIDE = "•••"
BIGGEST_COPY, ALL_COPIES = 25_000_000, 200_000_000  # bytes. A bigger file can only be undone until Toby stops
CANT_SAVE = "I couldn't save what I was about to do (is the disk full?), so I did nothing"

TABLES = """
CREATE TABLE IF NOT EXISTS task (key TEXT PRIMARY KEY, run TEXT, text TEXT, whole INTEGER, rule INTEGER, status TEXT,
    changes TEXT DEFAULT '[]', at REAL, tries INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS step (id INTEGER PRIMARY KEY, task TEXT, run TEXT, tool TEXT, what TEXT, state TEXT,
    out INTEGER, target TEXT, content TEXT, seen TEXT DEFAULT '{}', at REAL);
CREATE TABLE IF NOT EXISTS undo (id TEXT PRIMARY KEY, how BLOB, copy TEXT, at REAL);
CREATE TABLE IF NOT EXISTS copy (id TEXT PRIMARY KEY, data BLOB, size INTEGER, at REAL);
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
        db.execute("PRAGMA secure_delete=ON")  # what is cleaned up is really gone
        db.executescript(TABLES)
        if "afar" not in [c[1] for c in db.execute("PRAGMA table_info(task)")]:
            db.execute("ALTER TABLE task ADD COLUMN afar INTEGER DEFAULT 0")  # it came from your phone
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

    if task.secret or task.text == chat.HIDDEN or chat.off_record() or private.quiet():
        return
    text = clean(task.text)
    task.saved = _try(lambda db: db.execute(
        "INSERT INTO task (key, run, text, whole, rule, status, at, afar) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (key) DO UPDATE SET run = excluded.run, status = excluded.status, tries = tries + 1",
        (task.key, RUN, text, text == task.text, bool(task.work), "cancelled" if task.cancelled.is_set() else "running", time.time(), task.afar)) and True, False)
    if task.changes:  # you were quicker
        changed(task)


def status(task, now: str) -> None:
    """You paused it, it goes on, or you stopped it."""
    if task.saved:
        _try(lambda db: db.execute("UPDATE task SET status = ? WHERE key = ?", (now, task.key)))


def changed(task) -> None:
    """You changed what it should do."""
    if task.saved and not private.quiet():
        notes = json.dumps([{"kind": c["kind"], "note": clean(c["note"])} for c in task.changes], ensure_ascii=False)
        _try(lambda db: db.execute("UPDATE task SET changes = ?, afar = ? WHERE key = ?", (notes, task.afar, task.key)))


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
        db.execute("DELETE FROM step WHERE task = ? AND NOT (out AND state IN ('unsure', 'missed'))", (key,))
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
    if not task or not task.saved or private.quiet():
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
            return _do(lambda db: db.execute("UPDATE step SET state = 'doing', seen = ? WHERE id = ?", (json.dumps({} if private.quiet() else seen), step)) and None, surely=out)
    except (OSError, sqlite3.Error):
        log.warning("couldn't save a step", exc_info=True)
    if out:
        raise Unsaved(CANT_SAVE)


def over(step: int, state: str) -> None:
    """state: done, failed, refused (you said no, or he is private), missed (it ran, but a second look didn't find it), or
    unsure (only for a step that reaches the outside)."""
    def note(db):
        db.execute("UPDATE step SET state = CASE WHEN ? = 'unsure' AND NOT out THEN 'failed' ELSE ? END WHERE id = ?", (state, state, step))
        if state == "done":  # you said yes to doing it anyway, so the doubt about the one before is over
            db.execute("DELETE FROM step WHERE state IN ('unsure', 'missed') AND out AND id < ? AND (content, target) IN "
                       "(SELECT content, target FROM step WHERE id = ? AND out)", (step, step))

    if step > 0:
        _try(note)


def _same(a: str, b: str) -> bool:
    """"Sam" and "Sam Smith" can be the same one. So can one he couldn't name."""
    a, b = set(re.findall(r"\w+", a)), set(re.findall(r"\w+", b))
    return a <= b or b <= a


def like(tool: str, args: dict, done: tuple[str, str, str]) -> bool:
    """Whether this step is the one that was done. done: (tool, *_about(its details))."""
    who, content = _about(args)
    return tool == done[0] and content == done[2] and _same(who, done[1])


def twin(task, tool: str, args: dict) -> tuple[str, bool] | None:
    """A step like this one that was done, or may have been. (what it was, True): this very task did exactly this before the
    restart. (a sentence for the question, False): you decide. For a step that reaches the outside, and any that ran before
    the restart and then wasn't there: that one isn't repeated by itself either."""
    who, content = _about(args)
    key = task.key if task else ""

    def find(db):
        # "doing" from an earlier start: nobody has looked yet
        same = db.execute("SELECT what, target, task = ? AND run != ? FROM step WHERE content = ? AND at > ? AND "
                          "(out AND state IN ('unsure', 'missed') OR run != ? AND (out AND state = 'doing' "
                          "OR task = ? AND (state = 'missed' OR out AND state = 'done'))) ORDER BY id DESC",
                          (key, RUN, content, time.time() - UNSURE_DAYS * 86400, RUN, key)).fetchall()
        for what, target, mine in same:
            if _same(clean(who), target):
                return (what, True) if mine else (f"I may have done this already: {what}.", False)
        # the AI may say it in other words this time: then you decide
        like = db.execute("SELECT what FROM step WHERE tool = ? AND task = ? AND run != ? AND "
                          "(state = 'missed' OR out AND state IN ('done', 'unsure', 'doing')) "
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


# ---- undo that lasts (ways.py) ---------------------------------------------------------------------

def _locked(data: bytes) -> bytes:
    from . import rewind

    return rewind._dpapi(rewind._crypt32.CryptProtectData, data)


def _unlocked(data: bytes) -> bytes:
    from . import rewind

    return rewind._dpapi(rewind._crypt32.CryptUnprotectData, data)


def _days() -> float:
    return config.load().get("undo_days", 30)


def keep_copy(data: bytes) -> str | None:
    """Keep this version of a file. Returns its name, or None if it isn't kept: he is private, it's too big, there's no room, or you
    don't want that."""
    if private.quiet() or len(data) > BIGGEST_COPY or _days() <= 0:
        return None
    id = hashlib.sha256(data).hexdigest()

    def add(db):
        if not db.execute("UPDATE copy SET at = ? WHERE id = ?", (time.time(), id)).rowcount:
            db.execute("INSERT INTO copy VALUES (?, ?, ?, ?)", (id, _locked(data), len(data), time.time()))
        return id

    return _try(add)


def copy(id: str) -> bytes | None:
    found = _try(lambda db: db.execute("SELECT data FROM copy WHERE id = ?", (id,)).fetchone())
    try:
        return _unlocked(found[0]) if found else None
    except OSError:  # another Windows account, or a damaged one
        return None


def keep_undo(id: str, how: str, copies: list[str]) -> None:
    """copies: words of which one can be the name of a kept copy."""
    days = _days()

    def add(db):
        used = next((c for c in copies if db.execute("SELECT 1 FROM copy WHERE id = ?", (c,)).fetchone()), None)
        db.execute("INSERT OR REPLACE INTO undo VALUES (?, ?, ?, ?)", (id, _locked(how.encode()), used, time.time()))
        _clean(db, days)

    if days > 0:
        _try(add)


def drop_undo(id: str) -> None:
    _try(lambda db: db.execute("DELETE FROM undo WHERE id = ?", (id,)))


def undos() -> dict[str, str]:
    found = {}
    for id, how in _try(lambda db: db.execute("SELECT id, how FROM undo ORDER BY at").fetchall(), []):
        try:
            found[id] = _unlocked(how).decode()
        except OSError:
            log.warning("couldn't read a way back", exc_info=True)
    return found


def _clean(db, days: float) -> None:
    now = time.time()
    db.execute("DELETE FROM undo WHERE at < ?", (now - days * 86400,))
    db.execute("DELETE FROM step WHERE at < ? AND task NOT IN (SELECT key FROM task)", (now - UNSURE_DAYS * 86400,))
    unused = ("DELETE FROM copy WHERE at < ? AND id NOT IN (SELECT copy FROM undo WHERE copy IS NOT NULL) "
              "AND id NOT IN (SELECT json_extract(seen, '$.copy') FROM step WHERE json_extract(seen, '$.copy') IS NOT NULL)")
    db.execute(unused, (now - 86400,))  # a step that runs now may be about to use a new one
    while (db.execute("SELECT SUM(size) FROM copy").fetchone()[0] or 0) > ALL_COPIES and db.execute(
            "DELETE FROM undo WHERE copy = (SELECT copy FROM undo WHERE copy IS NOT NULL ORDER BY at LIMIT 1)").rowcount:
        db.execute(unused, (now + 1,))


def tidy() -> None:
    """Old copies go, and the file gets smaller. Not on the screen's thread."""
    days = _days()
    _try(lambda db: _clean(db, days))

    def shrink(db):
        free = db.execute("PRAGMA freelist_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0]
        if free > BIGGEST_COPY:
            db.execute("VACUUM")

    _try(shrink)
