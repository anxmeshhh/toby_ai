"""The phones you let in: their names, what each may do, when it was last here and what it did. Their keys are in
Windows Credential Manager (vault.py), never in a file.

    phones.json     {id: {"name", "may", "added", "last"}}
    phone_log.json  [{"when", "phone", "what"}]: that something was asked, not what

A phone counts only while it's in phones.json, so removing it there is enough, whatever happens to its key.
"""

from __future__ import annotations

import copy
import json
import logging
import secrets
import threading
import time

from . import config, lock

log = logging.getLogger("toby.phone")
FILE = config.HOME / "phones.json"
LOG_FILE = config.HOME / "phone_log.json"
KEEP = 500  # lines of the log
# a new phone only gets the first, and the last two only here in /settings, never while it connects
MAY = {"jobs": "see jobs", "ask": "ask for things", "files": "send and get files", "private": "see log and memory", "push": "get notifications"}
HIDDEN = "This phone may not see that; you can allow it at the PC, in the settings under Phone, with \"see log and memory\"."
_lock = threading.RLock()
_phones: dict[str, dict] | None = None  # what's in the file, read once: the screen asks every second


def reset() -> None:
    global _phones
    _phones = None


def _load() -> dict[str, dict]:
    """OSError when the file can't be read now: then nothing may be saved over it."""
    global _phones
    if _phones is None:
        try:
            _phones = config._saved(FILE, dict)
        except FileNotFoundError:
            _phones = {}
    return copy.deepcopy(_phones)


def _save(phones: dict) -> None:
    global _phones
    config.write_file(FILE, json.dumps(phones, ensure_ascii=False))
    _phones = phones


def known() -> dict[str, dict]:
    """{id: phone}. None at all when the file can't be read: then nobody gets in."""
    with _lock:
        try:
            return _load()
        except OSError:
            log.warning("can't read the list of phones", exc_info=True)
            return {}


def may(phone: str, what: str) -> bool:
    return what in known().get(phone, {}).get("may", [])


def key(phone: str) -> bytes | None:
    from .connectors import vault

    if phone not in known():
        return None
    try:
        return lock.from_text(vault.get(f"phone:{phone}"))
    except lock.Broken:
        return None


def clean(name: object) -> str:
    """A phone says its own name, so it's only a short line of plain characters."""
    return " ".join("".join(c if c.isprintable() and c not in '“”"' else " " for c in str(name)[:200]).split())[:40] or "Phone"


def add(name: str, allowed: list[str]) -> tuple[str, bytes]:
    """(id, key) of a new one."""
    from .connectors import vault

    phone, secret = secrets.token_urlsafe(12), secrets.token_bytes(lock.SIZE)
    vault.put(f"phone:{phone}", lock.to_text(secret))
    with _lock:
        _save({**_load(), phone: {"name": name, "may": [m for m in MAY if m in allowed], "added": time.time(), "last": 0.0}})
    return phone, secret


def remove(phone: str) -> None:
    from .connectors import vault

    with _lock:
        phones = _load()
        if phones.pop(phone, None):
            _save(phones)
    vault.delete(f"phone:{phone}")
    vault.delete(f"push:{phone}")


def change(phone: str, **new) -> None:
    with _lock:
        phones = _load()
        if phone in phones:
            phones[phone].update(new)
            _save(phones)


def allow(phone: str, what: str, on: bool) -> None:
    """Only you, at the PC."""
    with _lock:
        had = known().get(phone, {}).get("may", [])
        change(phone, may=[m for m in MAY if (on if m == what else m in had)])


def note(name: str, what: str) -> None:
    """For you to look up. Never what was in it."""
    with _lock:
        try:
            config.write_file(LOG_FILE, json.dumps([*did(), {"when": time.time(), "phone": name, "what": what}][-KEEP:], ensure_ascii=False))
        except OSError:
            log.warning("couldn't write the phone log", exc_info=True)


def did() -> list[dict]:
    return config._read_json(LOG_FILE, [])
