"""Reminders for a later day. They are saved, so they survive a restart; one that came due while Toby was
off is said when it's back. A reminder is only gone once you have seen it."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
import uuid

from . import buddy, config, winapi

log = logging.getLogger("toby.reminders")
FILE = config.HOME / "reminders.json"
OLD_COPY = config.HOME / "reminders.before-ids.json"  # as it was before each one had its own number
ON_SCREEN = 40  # seconds a message stays on the bar (overlay.COLLAPSE_AFTER)
GLANCE = 3  # seconds it must have been there before it counts as seen
HERE = 60  # no key or mouse for this long: nobody may be there
_lock = threading.RLock()  # never call buddy while holding it: buddy calls _showing with its own lock
_out: dict[str, buddy.Message] = {}  # given to the bar: waiting for a good moment, or on the screen
_seen: set[str] = set()  # by you, but not yet taken out of the file


def reset() -> None:
    """As if Toby just started."""
    with _lock:
        _out.clear()
        _seen.clear()


def _load() -> list[dict]:
    """All of them. OSError when the file can't be read now: then nothing may be saved over it."""
    with _lock:
        try:
            items = config._saved(FILE, list)
        except FileNotFoundError:
            return []
        if any("id" not in i for i in items):
            # worked out, not random: the same numbers next time if this can't be saved now
            fresh = [{"id": uuid.uuid5(uuid.NAMESPACE_OID, f"{n} {i}").hex, **i} for n, i in enumerate(items)]
            try:
                if not OLD_COPY.exists():
                    config.write_file(OLD_COPY, FILE.read_bytes())
                _save(fresh)
            except OSError:
                log.warning("couldn't save the reminders with their numbers", exc_info=True)
            return fresh
        return items


def _save(items: list[dict]) -> None:
    config.write_file(FILE, json.dumps(items, ensure_ascii=False))


def saved() -> list[dict]:
    """{"id", "at", "text"} of each one still to come."""
    return [i for i in _load() if "shown" not in i]


def _changed(item_id: str) -> None:
    """What was on its way to the screen isn't wanted any more."""
    _out.pop(item_id, None)
    _seen.discard(item_id)


def put(item: dict):
    """Keep it, in place of the one with its id if there is one. Returns the function that takes it back."""
    item = {"id": uuid.uuid4().hex, **item}
    with _lock:
        _save([*(i for i in _load() if i["id"] != item["id"]), item])
        _changed(item["id"])
    return lambda: drop(item["id"])


def drop(item_id: str) -> None:
    with _lock:
        _save([i for i in _load() if i["id"] != item_id])
        _changed(item_id)


def add(at: dt.datetime, text: str) -> None:
    back = put({"at": at.timestamp(), "text": text})
    buddy.record(f"set a reminder for {at:%a} {at.day} {at:%b %H:%M}: {text}", back, allowed="you")


# ---- saying them -------------------------------------------------------------------------
# In the file until you have seen it. "shown" is written right BEFORE it goes on the screen, so after a crash
# nobody can say whether you saw it: then it's said once more, and says so.

def _here() -> bool:
    """Whether somebody is at the PC.
    shortcut: a key or the mouse in the last minute; it can't tell that you read the message."""
    try:
        return not winapi.locked() and winapi.idle_seconds() < HERE
    except OSError:
        return False


def settle() -> list[dict]:
    """Take out the ones you have seen. Returns what's left; one that nobody saw is due again."""
    with _lock:
        for item_id, m in list(_out.items()):
            age = time.monotonic() - m.drawn if m.drawn else time.time() - m.shown if m.shown else 0
            if m.drawn and GLANCE <= age <= ON_SCREEN and _here():
                _seen.add(item_id)
            if item_id in _seen or age > ON_SCREEN:
                del _out[item_id]
        items = _load()
        left = [i for i in items if i["id"] not in _seen]
        if len(left) < len(items):
            try:
                _save(left)
            except OSError:  # _seen remembers them until it works
                log.warning("couldn't take out the reminders you saw", exc_info=True)
                return left
        _seen.clear()
        return left


def _showing(item: dict, message: buddy.Message) -> bool:
    """Right before it goes on the screen. False: you cancelled or changed it while it waited."""
    with _lock:
        if _out.get(item["id"]) is not message:
            return False
        try:
            _save([{**i, "shown": time.time()} if i["id"] == item["id"] else i for i in _load()])
        except OSError:  # rather said twice than not at all
            log.warning("couldn't save that a reminder was shown", exc_info=True)
    look = threading.Timer(GLANCE + 0.5, settle)
    look.daemon = True
    look.start()
    return True


def _message(item: dict) -> buddy.Message:
    text = f"Reminder: {item['text']}"
    if "shown" in item:
        text = f"{text.rstrip('.')}. I'm not sure you saw this one, so here it is again."
    message = buddy.Message(text, "reminder", asked=True)
    message.ready = lambda: _showing(item, message)
    return message


def tick() -> None:
    """Say the ones that are due. One that may have been seen waits until somebody is there."""
    with _lock:
        due = [i for i in settle() if i["at"] <= time.time() and i["id"] not in _out and ("shown" not in i or _here())]
        messages = [_message(i) for i in due]
        _out.update((i["id"], m) for i, m in zip(due, messages))
    for message in messages:
        buddy.send(message)
