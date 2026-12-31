"""Reminders for a later day, and timers. They are saved, so they survive a restart; one that came due while
Toby was off is said when it's back. Each is only gone once you have seen it.

A timer is an item with a "total", its whole length in seconds. While Toby runs it goes by the steady clock,
which counts sleep too and which nobody can change; the saved end follows it. Only after a restart the saved
end decides."""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
import time
import uuid

from . import buddy, config, private, winapi

log = logging.getLogger("toby.reminders")
FILE = config.HOME / "reminders.json"
OLD_COPY = config.HOME / "reminders.before-ids.json"  # as it was before each one had its own number
ON_SCREEN = 40  # seconds a message stays on the bar (overlay.COLLAPSE_AFTER)
GLANCE = 3  # seconds it must have been there before it counts as seen
HERE = 60  # no key or mouse for this long: nobody may be there
LATE = 60  # seconds after its end: then a timer says when that was
_lock = threading.RLock()  # never call buddy while holding it: buddy calls _showing with its own lock
_out: dict[str, buddy.Message] = {}  # given to the bar: waiting for a good moment, or on the screen
_shown: set[str] = set()  # also those the file couldn't be told about
_seen: set[str] = set()  # by you, but not yet taken out of the file
_names: dict[str, str] = {}  # of the timers set in private mode: never in the file, so gone after a restart
_rang: list[tuple[float, dict]] = []  # (when, item) of what went off, newest last: "snooze" is about these


def reset() -> None:
    """As if Toby just started."""
    with _lock:
        for item_id in list(_running):
            _stop(item_id)
        for known in (_out, _shown, _seen, _rang, _names):
            known.clear()


class Timer(threading.Timer):
    """A timer that is running. The bell only wakes tick(), which decides."""

    def __init__(self, item: dict):
        left = min(item["at"] - time.time(), item["total"])  # never longer than it was, whatever the clock says now
        super().__init__(max(0.0, left), tick)
        self.daemon = True
        self.item, self.id, self.label, self.total = item, item["id"], item["text"], item["total"]
        self.ends, self.until = time.time() + left, time.monotonic() + left

    def cancel(self) -> None:
        drop(self.id)


_running: dict[str, Timer] = {}


def timers() -> list[Timer]:
    """Those still counting down. Reads no file: the screen asks every second."""
    return [t for t in list(_running.values()) if t.until > time.monotonic()]


def secret(item_id: str) -> bool:
    """Set in private mode: its name stays on this PC's screen."""
    return item_id in _names


def _start(item: dict) -> None:
    _stop(item["id"])
    _running[item["id"]] = t = Timer(item)
    t.start()


def _stop(item_id: str) -> None:
    t = _running.pop(item_id, None)
    if t:
        super(Timer, t).cancel()


def clock(at: float) -> str:
    return f"{dt.datetime.fromtimestamp(at):%I:%M %p}".lstrip("0")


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
        return [{**i, "text": _names[i["id"]]} if i["id"] in _names else i for i in items]


def _save(items: list[dict]) -> None:
    items = [{**i, "text": "a timer from private mode"} if i.get("id") in _names else i for i in items]
    config.write_file(FILE, json.dumps(items, ensure_ascii=False))


def saved() -> list[dict]:
    """{"id", "at", "text"} of each reminder still to come, without the timers."""
    return [i for i in _load() if "shown" not in i and "total" not in i]


def _changed(item_id: str) -> None:
    """What was on its way to the screen isn't wanted any more."""
    _stop(item_id)
    _out.pop(item_id, None)
    _shown.discard(item_id)
    _seen.discard(item_id)
    _rang[:] = [(at, i) for at, i in _rang if i["id"] != item_id]


def put(item: dict):
    """Keep it, in place of the one with its id if there is one. Returns the function that takes it back (for undo)."""
    item = {"id": uuid.uuid4().hex, **item}
    item.pop("shown", None)  # it's still to come now
    with _lock:
        if private.quiet():
            if "total" not in item:
                from .tools import ToolError

                raise ToolError(f"{private.SORRY}: a reminder has to be saved, and I keep nothing now. A timer works.")
            _names[item["id"]] = item["text"]
        _save([*(i for i in _load() if i["id"] != item["id"]), item])
        _changed(item["id"])
        if "total" in item:
            _start(item)

    def back() -> None:
        with _lock:
            _coming(item["id"])
            drop(item["id"])
    return back


def _coming(item_id: str) -> dict:
    """The one with this id, if it didn't go off yet."""
    from .tools import ToolError

    for i in settle():
        if i["id"] == item_id and "shown" not in i:
            return i
    raise ToolError("it has already gone off, or it's cancelled")


def change(item: dict):
    """Put this in place of the one with its id. Returns the function that puts the old one back (for undo)."""
    with _lock:
        before = _coming(item["id"])
        put(item)
    return lambda: change(before)


def rang() -> list[tuple[float, dict]]:
    """(when, item) of what went off in the last hour."""
    with _lock:
        return [(at, i) for at, i in _rang if time.monotonic() - at < 3600]


def drop(item_id: str) -> None:
    with _lock:
        _save([i for i in _load() if i["id"] != item_id])
        _changed(item_id)


def timer(label: str, seconds: float):
    """A new one. Returns the function that takes it back."""
    return put({"at": time.time() + seconds, "text": label, "total": seconds})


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
        left = [{**i, "shown": time.time()} if i["id"] in _shown and "shown" not in i else i
                for i in items if i["id"] not in _seen]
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
        _shown.add(item["id"])
        _rang[:] = [(at, i) for at, i in _rang if i["id"] != item["id"]][-20:] + [(time.monotonic(), item)]
        try:
            _save([{**i, "shown": time.time()} if i["id"] == item["id"] else i for i in _load()])
        except OSError:  # rather said twice than not at all
            log.warning("couldn't save that a reminder was shown", exc_info=True)
    look = threading.Timer(GLANCE + 0.5, settle)
    look.daemon = True
    look.start()
    return True


def _message(item: dict) -> buddy.Message:
    timer = "total" in item
    text = ("Time's up: " if timer else "Reminder: ") + item["text"]
    more = []
    if timer and time.time() - item["at"] > LATE:
        ended = dt.datetime.fromtimestamp(item["at"])
        day = "" if ended.date() == dt.datetime.fromtimestamp(time.time()).date() else f"on {ended:%A} "
        more.append(f"It ended {day}at {clock(item['at'])}.")
    if "shown" in item:
        more.append("I'm not sure you saw this one, so here it is again.")
    if more:
        text = " ".join([f"{text.rstrip('.')}.", *more])
    message = buddy.Message(text, "timer" if timer else "reminder", asked=True)
    message.ready = lambda: _showing(item, message)
    return message


def _keep_time(items: list[dict]) -> None:
    """Every timer runs, and its saved end is right again after somebody changed the clock."""
    moved = False
    for i in items:
        if "total" not in i or "shown" in i or i["id"] in _out:
            continue
        if i["id"] not in _running:
            _start(i)
        t = _running[i["id"]]
        ends = time.time() + t.until - time.monotonic()
        if abs(ends - i["at"]) > 2:
            i["at"] = t.ends = ends
            t.item, moved = i, True
    if moved:
        try:
            _save(items)
        except OSError:
            log.warning("couldn't save when the timers end", exc_info=True)


def _due(item: dict) -> bool:
    """One that may have been seen waits until somebody is there."""
    if item["id"] in _out:
        return False
    if "shown" in item:
        return _here()
    t = _running.get(item["id"])
    return t.until <= time.monotonic() + 0.05 if t else item["at"] <= time.time()  # a bell can be a moment early


def tick() -> None:
    """Say the ones that are due. In private mode only the timers."""
    with _lock:
        items = settle()
        _keep_time(items)
        due = [i for i in items if _due(i) and ("total" in i or not private.on())]
        messages = [_message(i) for i in due]
        _out.update((i["id"], m) for i, m in zip(due, messages))
        for i in due:
            _stop(i["id"])
    for message in messages:
        buddy.send(message, urgent=message.kind == "timer")
