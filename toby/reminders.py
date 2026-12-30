"""Reminders for a later day. Unlike timers they are saved, so they survive a restart; one that came
due while Toby was off is said when it's back."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
import uuid

from . import buddy, config

log = logging.getLogger("toby.reminders")
FILE = config.HOME / "reminders.json"
OLD_COPY = config.HOME / "reminders.before-ids.json"  # as it was before each one had its own number
_lock = threading.RLock()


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
    return _load()


def put(item: dict):
    """Keep it, in place of the one with its id if there is one. Returns the function that takes it back."""
    item = {"id": uuid.uuid4().hex, **item}
    with _lock:
        _save([*(i for i in _load() if i["id"] != item["id"]), item])
    return lambda: drop(item["id"])


def drop(item_id: str) -> None:
    with _lock:
        _save([i for i in _load() if i["id"] != item_id])


def add(at: dt.datetime, text: str) -> None:
    back = put({"at": at.timestamp(), "text": text})
    buddy.record(f"set a reminder for {at:%a} {at.day} {at:%b %H:%M}: {text}", back, allowed="you")


def tick() -> None:
    """Say the ones that are due."""
    with _lock:
        items = _load()
        due = [i for i in items if i["at"] <= time.time()]
        if due:
            _save([i for i in items if i not in due])
    for i in due:
        buddy.notify(f"Reminder: {i['text']}", "reminder", asked=True)
