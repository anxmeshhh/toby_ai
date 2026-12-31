"""Private mode: "Toby, go private". The microphone is off, nothing leaves this PC and nothing is kept, until you end it.

    private.on()                is he private? Whatever listens or looks asks this
    private.quiet()             the same, and also for a request you made while he was: whatever keeps something asks this
    with private.out("…"):      every way out of the PC goes through here; the words say what goes where
    private.browse(url)         a page in your browser is a way out too
    private.refuses(name, args) why a skill may not run now, or ""
    private.go(), leave()       the switch. Only the bar calls leave(), for a click or your own typed words at this PC

It stays on after a restart: `private` in Toby's folder is there as long as he is private. If that can't be read, he is
private. Behind the gates is a second lock: while he is private, Python itself refuses this program every connection
that isn't to this PC, also one that somebody forgot to put behind out(). tests/test_private.py keeps the list of ways out.

What it can't do: other programs, like your browser or Claude Code, go on as they were.
"""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import re
import socket
import sys
import threading
import time
import webbrowser

from . import config

log = logging.getLogger("toby.private")
FILE = config.HOME / "private"

_MODE = r"(?:the )?priva(?:te|cy) mode"
GO = re.compile(rf"(?:go|be|get|stay|become|let'?s go) (?:fully |completely )?private(?: now)?"
                rf"|(?:(?:go|switch) (?:in)?to|turn on|start|enable|enter|activate) {_MODE}(?: now)?|(?:turn )?{_MODE}(?: on)?")
END = re.compile(rf"(?:end|stop|leave|exit|turn off|disable|quit|switch off) (?:being private|{_MODE})(?: now)?"
                 rf"|(?:turn )?{_MODE} (?:off|over)|(?:stop being|don'?t be|you'?re not|no longer) private(?: any ?more)?")

SORRY = "Not while I'm private"  # how every refusal starts: core.py says it as it is
NO = f"{SORRY}: that would leave this PC, or I'd have to keep it. End private mode first."
NO_AI = (f"{SORRY}: I'd have to ask the AI on the internet. What this PC can do by itself still works, like opening an app, "
         "the volume or a timer.")
NO_MIC = f"{SORRY}: the microphone stays off. You can type."

# The skills that stay on this PC and keep nothing, and which of their actions (None: all). Everything else is refused, so a
# new skill is too, until somebody has thought about it.
HERE: dict[str, set[str] | None] = {
    "open_app": None, "close_app": None, "window_control": None, "read_window": None, "open_path": None, "find_files": None,
    "clipboard": None, "system_status": None, "media_keys": None, "power": None, "set_timer": None, "pc_setting": None,
    "focus": None, "plan": None, "desktop_doc": None, "convert_file": None, "tidy_folder": None, "ask_file": None, "hold_part": None,
    "search_knowledge": None, "window_setup": {"restore", "list"}, "memory": {"list", "forget"}, "notes": {"read", "find"},
    "clips": {"find", "copy", "clear", "copy_snippet", "list_snippets", "delete_snippet"}, "watch": {"list", "stop"},
    "automation": {"list", "pause", "delete"}, "living_doc": {"list", "pause", "stop"}}


class Private(OSError):
    """He is private, so this didn't go out. An OSError, so that what copes with "no internet" copes with this too."""

    def __init__(self, why: str = NO):
        super().__init__(why)


_lock = threading.RLock()
_on: bool | None = None  # None: not read yet
_going: list[tuple[str, object]] = []  # what is on its way out now: (the words, what stops it)
_lines: set[int] = set()  # Windows' numbers of the connections that were made to somewhere else


def reset() -> None:
    """For the tests: as if Toby just started."""
    global _on
    with _lock:
        _on = None
        _going.clear()
        _lines.clear()


def on() -> bool:
    global _on
    if _on is None:
        try:
            FILE.stat()
            _on = True
        except FileNotFoundError:
            _on = False
        except OSError:  # he can't tell, so he is
            log.warning("can't see whether I'm private, so I am", exc_info=True)
            return True
    return _on


def asked(t: str) -> bool | None:
    """Your words (normalized): True to go private, False to end it, None for something else."""
    t = t.replace("’", "'")
    return True if GO.fullmatch(t) else False if END.fullmatch(t) else None


def quiet() -> bool:
    """Nothing may be kept or sent for this thread: he is private, or he was when you asked for what it's doing."""
    from . import tasks

    task = tasks.current()
    return on() or bool(task and task.private)


def refuses(name: str, args: dict) -> str:
    """Why this skill may not run now; "" if it may."""
    if not quiet():
        return ""
    allowed = HERE.get(name, set())
    return "" if allowed is None or args.get("action") in allowed else NO


@contextlib.contextmanager
def out(what: str, stop=None):
    """Around everything that sends something away from this PC, or gets something from outside. Raises Private.
    what: for you, when you go private meanwhile: "a request to Groq". stop: ends it, if closing the connection doesn't."""
    here = (what, stop)
    with _lock:
        if quiet():
            raise Private
        _going.append(here)
    try:
        yield
    finally:
        with _lock:
            if here in _going:
                _going.remove(here)


def browse(url: str):
    with out("a page for your browser"):
        return webbrowser.open(url)


def go() -> tuple[list[str], bool]:
    """Private from this moment. Returns what was on its way out, and whether it's saved for after a restart."""
    global _on
    with _lock:
        _on = True
        try:
            config.write_file(FILE, "on")
            saved = True
        except OSError:
            log.exception("couldn't save that I'm private")
            saved = False
        going, lines = list(_going), set(_lines)
        _lines.clear()
    from . import details

    details.end_all()  # whoever is at the PC now may not be the one who said yes
    for what, stop in going:
        if stop:
            try:
                stop()
            except Exception:
                log.warning("couldn't stop %s", what, exc_info=True)
    left = {line for line in lines if not _cut(line)}
    if left:
        threading.Thread(target=_cut_soon, args=(left,), daemon=True, name="toby-private").start()
    return list(dict.fromkeys(what for what, _ in going)), saved


def leave() -> None:
    """Back to normal. OSError when that can't be saved: then he stays private."""
    global _on
    with _lock:
        config._patiently(lambda: FILE.unlink(missing_ok=True))
        _on = False


class Quiet(logging.Filter):
    """For toby.log: in private mode only that something happened, never what."""

    def filter(self, record: logging.LogRecord) -> bool:
        if quiet():
            what = record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else "no more than that while private"
            record.msg, record.args, record.exc_info, record.exc_text = f"{record.name}: {what}", (), None, None
        return True


# ---- the second lock ----------------------------------------------------------------------

def _cut(line: int) -> bool:
    """End this connection, whoever has it. False: it isn't made yet, so it has to be tried again."""
    try:
        theirs = socket.socket(fileno=line)  # Windows' own number, so it also works for an encrypted one
    except OSError as exc:
        return exc.winerror == 10038  # closed already; else it isn't bound yet
    try:
        if not _here(theirs.getpeername()):  # the number may belong to another connection by now
            theirs.shutdown(socket.SHUT_RDWR)
        return True
    except OSError as exc:
        return exc.winerror != 10057  # not connected
    finally:
        theirs.detach()  # it's theirs to close


def _cut_soon(lines: set[int]) -> None:
    end = time.monotonic() + 10  # longer than a connection takes
    while lines and time.monotonic() < end:
        time.sleep(0.01)
        with _lock:  # so go() and leave() come before or after this, never in between
            if not _on:  # Windows may give the number to a new connection now. The next go() looks at them again
                _lines.update(lines)
                return
            lines = {line for line in lines if not _cut(line)}


def _here(address) -> bool:
    """Whether this address is this PC itself."""
    host = address[0] if isinstance(address, tuple) else address
    host = host.decode("ascii", "replace") if isinstance(host, bytes) else host
    if not host or host == "localhost" or not isinstance(host, str):
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:  # a name
        return False


def _watch(event: str, args: tuple) -> None:
    """Python calls this before it does any of these. An error here stops it."""
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        line, address = args
        if not _here(address):
            with _lock:
                if on():
                    raise Private
                _lines.add(line.fileno())
    elif event in ("socket.getaddrinfo", "socket.gethostbyname"):  # looking up a name also tells somebody
        if not _here(args[0]) and on():
            raise Private
    elif event in ("webbrowser.open", "os.startfile"):
        if re.match(r"(?:https?|ftp|mailto):", str(args[0]), re.I) and on():
            raise Private


sys.addaudithook(_watch)
