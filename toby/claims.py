"""Two tasks never use the same thing at once: a window, a file, a folder or an account.

    with claims.hold(name, args, task, steered) as stop:     core does this around every step, question included
        ...

First come, first served. Steps that need different things go on side by side. A step takes all it needs at once and
gives it back when it's over, also when it breaks, so tasks can't lock each other out. The keyboard itself has its own
turns, inside this (driving.hands).

A task that types or clicks in a window keeps other typing out of it until it's done: a menu it opened, or a text it's
in the middle of, spans several steps. Not while it waits for you, is paused, or waits for something itself.
"""

from __future__ import annotations

import contextlib
import re
import threading
import time
from pathlib import Path

from . import tasks, tools

LOOK = 0.1  # seconds between looks whether you stopped or changed the task that waits

_changed = threading.Condition()
_line: list[tuple[object, set[str]]] = []  # who waits for what, in order
_held: dict[str, object] = {}  # what is in use now: by whom
_kept: dict[str, object] = {}  # windows a running task types in, also between its steps

_MESSAGES = {"message_contact", "send_file"}
_TYPES = {"put_file", "type_into", "click_button", "rewrite_selection", "reply_here", "web_page"}
NEW_TAB = "a new tab"  # one at a time, but only for that step: a tab is known by not having been there before (webpage.py)
_WINDOWS = {"window_control", "close_app", "read_window", "look_at_window"}
_ACCOUNT = re.compile(r"(gmail|calendar|drive|github|notion|slack|outlook|onedrive|teams|zoom)_")


def _window(name: str) -> set[str]:
    """The window this name means, by its number too: "notepad" and "notes.txt" can be the same one."""
    found = {f"app {tools._normal(name)}"} if name else set()
    with contextlib.suppress(Exception):  # it isn't open yet, or Windows didn't say: then its name must do
        found.add(f"window {(tools.find_window(name) if name else tools.current_window()).hwnd}")
    return found


def _browsers() -> set[str]:
    """Every browser window: one of them has the tab."""
    from . import reading

    with contextlib.suppress(Exception):
        return {f"window {w.hwnd}" for w in reading.browsers()}
    return set()


def of(name: str, args: dict) -> set[str]:
    """What this step needs for itself."""
    if name in _MESSAGES:
        return _window(str(args.get("app") or "WhatsApp")) | (_file(args["file"]) if args.get("file") else set())
    if name == "web_page":
        from . import webpage

        return webpage.claim(str(args.get("action")))
    if name in _TYPES or name in _WINDOWS:
        wants = _window(str(args.get("window") or args.get("name") or "")) | (_file(args["file"]) if args.get("file") else set())
        return wants | _browsers() if name == "read_window" and len(wants) == 1 else wants  # no such window: it's a tab
    if name == "play_song":
        return {"app spotify"}
    if name == "desktop_doc" or name == "living_doc" and args.get("name"):
        return _file(str(args.get("name", ""))) | {"folder desktop"}
    if name == "tidy_folder":
        return {f"folder {Path(args.get('folder') or ('pictures' if args.get('by') == 'photo date' else 'downloads')).name.lower()}"}
    if name == "notes":
        return {"file notes"}
    account = _ACCOUNT.match(name)
    return {f"account {account[1]}"} if account and tools.risk_of(name, args) != "read" else set()


def _file(name: str) -> set[str]:
    # shortcut: by name only, so two files with one name in different folders wait for each other
    return {f"file {Path(name).stem.lower()}"}


def _busy(owner) -> bool:
    """This task is at work, so nobody else types in its window."""
    return owner.status == "running" and not owner.cancelled.is_set() and all(who is not owner for who, _ in _line)


def _take(me, wants: set[str], types: bool):
    """Take all of it, or say who has it or comes first. Only while you have _changed."""
    for who, theirs in _line:
        if who is me:
            break
        # one that only waits for a window a task keeps doesn't hold up a step that may use it now
        if any(_kept.get(t) is not me and (types or t in _held or t not in _kept or not _busy(_kept[t])) for t in theirs & wants):
            return who
    for thing in wants:
        if _held.get(thing, me) is not me:
            return _held[thing]
        if types and _kept.get(thing, me) is not me and _busy(_kept[thing]):
            return _kept[thing]
    _line[:] = [(who, theirs) for who, theirs in _line if who is not me]
    _held.update(dict.fromkeys(wants, me))
    if types and isinstance(me, tasks.Task):
        for thing in [t for t, who in _kept.items() if not who.active]:
            del _kept[thing]
        _kept.update(dict.fromkeys(wants, me))
    return None


@contextlib.contextmanager
def hold(name: str, args: dict, task, steered):
    """Wait for your turn, then have it until the end of the block. Gives what steered() says when you stopped or changed the
    task meanwhile: then nothing is held, and the step mustn't run."""
    wants = of(name, args)
    if not wants:
        yield None
        return
    me, types, stop = task or threading.current_thread(), name in _TYPES and NEW_TAB not in wants, None
    try:
        with _changed:
            _line.append((me, wants))
            other = _take(me, wants, types)
        if other:
            stop = _wait(me, wants, types, other, task, steered)
        yield stop
    finally:
        with _changed:
            _line[:] = [(who, theirs) for who, theirs in _line if who is not me]
            for thing in [t for t in wants if _held.get(t) is me]:
                del _held[thing]
            _changed.notify_all()


def _wait(me, wants: set[str], types: bool, other, task, steered) -> str | None:
    since, before = time.time(), task.waited if task else 0.0
    try:
        while other:
            if task:
                task.behind = getattr(other, "id", 0)
            with _changed:
                _changed.wait(LOOK)
            stop = steered()  # it also waits here while you paused it
            if stop:
                return stop
            with _changed:
                other = _take(me, wants, types)
    finally:
        if task:
            task.behind, task.waited = 0, before + time.time() - since  # that's not Toby's time (limits.py)
    return None
