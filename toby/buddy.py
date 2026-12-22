"""How Toby speaks up when you didn't ask it anything: quietly, rarely, at a good moment.

    buddy.is_busy()          you're typing, in a full-screen app or game, or sharing your screen
    buddy.sharing_screen()   someone else can see your screen right now
    buddy.notify(text, kind) the one way Toby speaks up unasked. Held while you're busy, and
                             shown at the next natural break: you pause, switch apps, a task
                             finishes, or you say goodbye

Safe to call from any thread. The bar calls start() once and pump() every second.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from . import winapi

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


_lock = threading.RLock()
_show = None  # the bar's function that puts a Message on screen
_held: list[Message] = []
_front = 0  # the front window at the last look, to notice you switching apps


def start(show) -> None:
    """The bar is up: from now on show(message) puts one on screen. It must return at once."""
    global _show
    with _lock:
        _show = show
        _held.clear()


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


# ---- speaking up ------------------------------------------------------------------------

def notify(text: str, kind: str, *, asked: bool = False, urgent: bool = False) -> bool:
    """Show a message now, or hold it until a natural break. True if it was shown now.
    kind: what it's about ("mail", "tip"); a newer unasked message replaces a held one of its kind.
    asked: you asked for this one (a watch you set), so it isn't an unasked suggestion.
    urgent: don't wait (a timer going off)."""
    message = Message(text, kind, asked)
    with _lock:
        if _show and (urgent or not is_busy()):
            _show(message)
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
        suggestion = next((m for m in _held if not m.asked), None)
        for message in [m for m in _held if m.asked] + ([suggestion] if suggestion else []):
            _held.remove(message)
            _show(message)


def goodbye() -> list[str]:
    """Toby is going to sleep: the held messages you asked for, so they aren't lost.
    Kept back while someone else can see your screen."""
    with _lock:
        texts = [] if sharing_screen() else [m.text for m in _held if m.asked]
        _held.clear()
        return texts
