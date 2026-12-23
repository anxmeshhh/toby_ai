"""Reminders for a later day. Unlike timers they are saved, so they survive a restart; one that came
due while Toby was off is said when it's back."""

from __future__ import annotations

import datetime as dt
import json
import threading
import time

from . import buddy, config

FILE = config.HOME / "reminders.json"
_lock = threading.Lock()


def _load() -> list[dict]:
    return config._read_json(FILE, [])


def _save(items: list[dict]) -> None:
    config.ensure_home()
    FILE.write_text(json.dumps(items, ensure_ascii=False), "utf-8")


def add(at: dt.datetime, text: str) -> None:
    item = {"at": at.timestamp(), "text": text}
    with _lock:
        _save([*_load(), item])

    def back():
        with _lock:
            _save([i for i in _load() if i != item])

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
