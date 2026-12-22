"""How Toby speaks up when you didn't ask it anything: quietly, rarely, at a good moment.

    buddy.is_busy()          you're typing, in a full-screen app or game, or sharing your screen
    buddy.sharing_screen()   someone else can see your screen right now
    buddy.notify(text, kind) the one way Toby speaks up unasked. Held while you're busy, and
                             shown at the next natural break: you pause, switch apps, a task
                             finishes, or you say goodbye
    buddy.finished(task)     how Toby tells you a task is done
    buddy.tip(key, text)     teach one trick: at most one a day, each only once ever

Suggestions (asked=False) also cost from a small daily budget, and each has two answers:
Not now (that kind stays quiet today) and Never (that kind is off for good, see /settings).

Safe to call from any thread. The bar calls start() once and pump() every second.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from dataclasses import dataclass

from . import config, winapi

STATE_FILE = config.HOME / "buddy.json"  # today's count and Not nows; tips given
LONG_TASK = 60  # seconds; after this you've probably moved on, so say what the answer is about
NAME_EVERY = 3600  # seconds between two uses of your name
NUDGE_SECONDS = 60  # an unanswered suggestion makes room for the next one after this long
TYPING_SECONDS = 4  # no key or mouse for this long counts as a pause
# Apps you write in. Anywhere else, moving the mouse or scrolling doesn't count as busy.
TEXT_APPS = {"winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "outlook.exe", "olk.exe", "notepad.exe",
             "notepad++.exe", "wordpad.exe", "code.exe", "cursor.exe", "devenv.exe", "sublime_text.exe", "pycharm64.exe",
             "idea64.exe", "webstorm64.exe", "obsidian.exe", "notion.exe", "slack.exe", "ms-teams.exe", "discord.exe",
             "whatsapp.exe", "whatsapp.root.exe", "telegram.exe", "windowsterminal.exe", "powershell.exe", "cmd.exe",
             "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}
# The little "you're sharing" bar each app opens, by window title (English) or class. Add a line for a new app.
# shortcut: Discord opens no such window, and sharing one window from Firefox isn't seen either; both
# need Windows' own capture list if that matters.
SHARING = [
    (re.compile(r" is sharing (your screen|a window)"), None),  # Meet and others in Chrome, Edge, Brave
    (re.compile(r"^sharing control bar", re.I), None),  # Teams
    (re.compile(r"^zoom share (toolbar|statusbar) window", re.I), "ZPToolBarParentWndClass"),  # not checked live
]


@dataclass
class Message:
    text: str
    kind: str
    asked: bool
    tip: str = ""  # the key of a tip
    shown: float = 0.0


_lock = threading.RLock()
_show = None  # the bar's function that puts a Message on screen
_held: list[Message] = []
_front = 0  # the front window at the last look, to notice you switching apps
_nudge: Message | None = None  # the suggestion on screen
_named = float("-inf")  # when Toby last used your name
_cfg: dict | None = None  # the bar's settings; None = read them from disk


def start(show, cfg: dict | None = None) -> None:
    """The bar is up: from now on show(message) puts one on screen. It must return at once."""
    global _show, _cfg, _nudge, _named
    with _lock:
        _show, _cfg, _nudge, _named = show, cfg, None, float("-inf")
        _held.clear()


def _settings() -> dict:
    return config.load() if _cfg is None else _cfg


def _state() -> dict:
    """What happened so far, with the daily parts reset on a new day."""
    try:
        state = json.loads(STATE_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        state = {}
    today = dt.date.today().isoformat()
    if state.get("date") != today:
        state.update(date=today, nudges=0, quiet=[])
    return state


def _save(state: dict) -> None:
    config.ensure_home()
    STATE_FILE.write_text(json.dumps(state), "utf-8")


# ---- is this a good moment? -----------------------------------------------------------

def sharing_screen() -> bool:
    return any(title.search(name) or (cls and cls == window_class)
               for name, window_class in winapi.window_names() for title, cls in SHARING)


def _do_not_disturb() -> bool:
    """Full screen or sharing: not even a natural break makes this a good moment."""
    front = winapi.front_window()
    return bool(front and front.full_screen) or sharing_screen()


def is_busy() -> bool:
    front = winapi.front_window()
    typing = bool(front and front.exe.lower() in TEXT_APPS and winapi.idle_seconds() < TYPING_SECONDS)
    return typing or _do_not_disturb()


# ---- the budget, Not now and Never --------------------------------------------------------

def nudges_today() -> int:
    return _state()["nudges"]


def _welcome(message: Message) -> bool:
    """Whether this suggestion may still be made today. The same words are never said twice."""
    cfg, state = _settings(), _state()
    return (state["nudges"] < cfg.get("nudge_budget", 3) and message.kind not in cfg.get("nudge_never", [])
            and message.kind not in state["quiet"] and message.text not in state.get("said", []))


def current() -> Message | None:
    """The suggestion on screen that you haven't answered yet."""
    nudge = _nudge
    return nudge if nudge and time.time() - nudge.shown < NUDGE_SECONDS else None


def answer(message: Message, never: bool) -> None:
    """You pressed Not now or Never."""
    global _nudge
    with _lock:
        if never:
            cfg = _settings()
            cfg["nudge_never"] = sorted({*cfg.get("nudge_never", []), message.kind})
            config.save(cfg)
        else:
            state = _state()
            state["quiet"].append(message.kind)
            _save(state)
        if _nudge is message:
            _nudge = None


def _deliver(message: Message) -> None:
    global _nudge
    message.shown = time.time()
    if not message.asked:
        state = _state()
        state["nudges"] += 1
        state["said"] = (state.get("said", []) + [message.text])[-200:]
        if message.tip:
            state.setdefault("tips", {})[message.tip] = state["date"]
        _save(state)
        _nudge = message
    _show(message)


# ---- speaking up ------------------------------------------------------------------------

def notify(text: str, kind: str, *, asked: bool = False, urgent: bool = False) -> bool:
    """Show a message now, or hold it until a natural break. True if it was shown now, False if
    it's held, or dropped because you said Not now or Never or today's budget is spent.
    kind: what it's about ("mail", "tip"); a newer unasked message replaces a held one of its kind.
    asked: you asked for this one (a watch you set), so it's free and can't be turned off here.
    urgent: don't wait (a timer going off)."""
    return _speak(Message(text, kind, asked), urgent)


def tip(key: str, text: str) -> bool:
    """Teach one trick, when the caller sees it would help right now. True if it was shown now."""
    with _lock:
        given = _state().get("tips", {})
        if key in given or dt.date.today().isoformat() in given.values() or any(m.tip for m in _held):
            return False
        return _speak(Message(text, "tips", False, tip=key))


def _speak(message: Message, urgent: bool = False) -> bool:
    asked, kind = message.asked, message.kind
    with _lock:
        if not asked and not _welcome(message):
            return False
        if _show and (urgent or not is_busy()) and (asked or not current()):  # one suggestion at a time
            _deliver(message)
            return True
        if not asked:
            _held[:] = [m for m in _held if m.asked or m.kind != kind]
        _held.append(message)
        return False


def pump(natural_break: bool = False) -> None:
    """Deliver held messages if this is a good moment: everything you asked for, and one suggestion.
    natural_break: something just finished, so even mid-typing is fine."""
    global _front
    with _lock:
        if not _held or not _show:
            _front = 0
            return
        front = winapi.front_window()
        now = front.hwnd if front else 0
        switched, _front = bool(_front and now != _front), now
        if _do_not_disturb() if natural_break or switched else is_busy():
            return
        _held[:] = [m for m in _held if m.asked or _welcome(m)]  # the budget may be spent by now
        suggestion = None if current() else next((m for m in _held if not m.asked), None)
        for message in [m for m in _held if m.asked] + ([suggestion] if suggestion else []):
            _held.remove(message)
            _deliver(message)


def goodbye() -> list[str]:
    """Toby is going to sleep: the held messages you asked for, so they aren't lost.
    Kept back while someone else can see your screen."""
    with _lock:
        texts = [] if sharing_screen() else [m.text for m in _held if m.asked]
        _held.clear()
        return texts


# ---- Toby's tone --------------------------------------------------------------------------

def name() -> str:
    """", Sam" to end a phrase with, or "" if Toby used your name in the last hour."""
    global _named
    who = config.user_name(_settings())
    if not who or time.monotonic() - _named < NAME_EVERY:
        return ""
    _named = time.monotonic()
    return f", {who}"


def finished(task) -> str:
    """A finished task's answer. After a long one, Toby first says that it's done."""
    if not task.ok or time.time() - task.started < LONG_TASK:
        return task.reply
    return f"That's done{name()}. {task.reply}"
