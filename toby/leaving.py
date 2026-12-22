"""Before you go: what you'd want to know before the PC shuts down. Only looks, changes nothing."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path

from . import tasks, tools, watching, winapi

WAIT = 3.0  # seconds for all the checks together; a slow one is skipped
ENDS_WORK = {"shutdown": "Still shut down?", "restart": "Still restart?", "sign_out": "Still sign out?"}
NOT_DOCUMENTS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "windowsterminal.exe"}
# "*notes.txt - Notepad", "● app.py - toby - Visual Studio Code", "photo.psd @ 100% *"
UNSAVED = re.compile(r"[*●]\s*(?P<a>.+?)(?: - .*)?|(?P<b>.+?)\s*[*●](?: - .*)?")


def _unsaved() -> str:
    """shortcut: only apps that mark unsaved work in their title; Word and Excel don't, and ask on their own."""
    names = []
    for w in winapi.windows():
        m = UNSAVED.fullmatch(w.title.strip())
        if m and w.exe.lower() not in NOT_DOCUMENTS:
            names.append(re.sub(r" @ [\d.]+%.*", "", m["a"] or m["b"]).rsplit("\\", 1)[-1][:40])
    names = list(dict.fromkeys(names))
    if not names:
        return ""
    more = f" and {len(names) - 2} more" if len(names) > 2 else ""
    return f"{', '.join(names[:2])}{more} look{'s' if len(names) == 1 else ''} unsaved"


def _folder() -> Path:
    return tools.known_folder("downloads") or Path.home() / "Downloads"


def _downloads() -> str:
    n = len(watching.running_downloads(_folder()))
    return "" if not n else "a download is still running" if n == 1 else f"{n} downloads are still running"


def _drafts() -> str:
    from .connectors import gmail

    found = gmail.look("in:draft newer_than:1d", 5)
    return "" if not found else "a mail you started today isn't sent" if len(found) == 1 else \
        f"{len(found)} mails you started today aren't sent"


def before_you_go(runner=None) -> str:
    """"Before you go: notes.txt looks unsaved, and a download is still running." or ''."""
    found: dict = {}
    me = tasks.current()  # the task that asked for the shutdown isn't unfinished work
    going = [t.text for t in (runner.active() if runner else []) if t is not me]

    def look(check):
        try:
            found[check] = check()
        except Exception:  # never in the way of going: e.g. Gmail isn't connected, or offline
            pass

    checks = (_unsaved, _downloads, _drafts)
    threads = [threading.Thread(target=look, args=(c,), daemon=True) for c in checks]
    for t in threads:
        t.start()
    deadline = time.monotonic() + WAIT
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))
    news = [found[c] for c in checks if found.get(c)]
    if going:
        news.append(f"I'm still working on \"{going[0][:50]}\"" + (f" and {len(going) - 1} more" if going[1:] else ""))
    if not news:
        return ""
    text = news[0] if len(news) == 1 else f"{', '.join(news[:-1])}, and {news[-1]}"
    return f"Before you go: {text}."
