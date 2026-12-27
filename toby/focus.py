"""Focus guardian: "focus 45 minutes, block Discord and YouTube".

    blocked apps and sites   minimized whenever they come up; never closed, and no system files are touched
    Toby's own messages      held until the break, unless urgent (buddy.focus_until)
    the HUD                  counts down on its top line, with a STOP button; "stop focus" works too

It only looks at windows during a focus you started, and only blocks what you said yes to. A site is
recognized by its tab's title, so only the tab you can see counts.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field

from . import automations, buddy, config, tools, winapi
from .tools import ToolError

log = logging.getLogger("toby.focus")
USUAL_FILE = config.HOME / "focus.json"  # what you blocked last time
EVERY = 2  # seconds between two looks
LONGEST = 240  # minutes
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "zen"}


@dataclass
class Session:
    minutes: float
    block: list[str]
    ends: float
    told: set[str] = field(default_factory=set)  # names already explained: once each is enough


_session: Session | None = None


def current() -> Session | None:
    return _session


def usual() -> list[str]:
    try:
        found = json.loads(USUAL_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return found if isinstance(found, list) else []


def save_usual(names: list[str]) -> None:
    config.ensure_home()
    USUAL_FILE.write_text(json.dumps(names), "utf-8")


def _site(name: str) -> str:
    """"https://www.youtube.com/feed" → "youtube"."""
    return re.sub(r"^(https?://)?(www\.)?|\.(com|org|net|tv|in|co\.\w+|io)\b.*$", "", name.lower().strip())


def title_parts(title: str) -> list[str]:
    """"(2) Some video - YouTube - Google Chrome" → ["some video", "youtube", "google chrome"]."""
    return [re.sub(r"^\(\d+\+?\) | and \d+ more pages?$", "", p) for p in re.split(r" [-–—|/•·] ", title.lower())]


def _shows(title: str, site: str) -> bool:
    """Whether a browser's title is that site's: "(2) Some video - YouTube - Google Chrome".
    A page that only mentions the site, like a search for it, doesn't count.
    shortcut: a page whose title leaves out its site (a Reddit post) isn't seen; that needs the address bar."""
    return any(p == site or (n and p.startswith(site + " ")) for n, p in enumerate(title_parts(title)))


def blocked(win: winapi.Window, names: list[str]) -> str | None:
    """The name on your list this window belongs to, if any."""
    app = automations._stem(win.exe)
    return next((n for n in names if automations._is_open(n, {app}) or (app in BROWSERS and _shows(win.title, _site(n)))),
                None)


def left(session: Session) -> float:
    return max(0.0, session.ends - time.time())


def put_away(names: list[str], going) -> list[str]:
    """Minimize the open windows that belong to these names, as long as going(). Returns the names it did that for."""
    done = []
    for win in winapi.windows() if names else []:
        name = blocked(win, names)
        if not name or winapi.minimized(win.hwnd) or not going():
            continue
        with contextlib.suppress(OSError):  # a window running as admin doesn't listen to Toby
            winapi.show(win.hwnd, "minimize")
            done.append(name)
    return done


def tick(session: Session) -> None:
    """One look: put blocked windows away, or end the session when its time is up."""
    if not left(session):
        if stop(session):
            buddy.notify(f"That's {session.minutes:g} minutes of focus done. Time for a break.", "focus", asked=True)
        return
    for name in put_away(session.block, lambda: session is _session):
        if name not in session.told:
            session.told.add(name)
            buddy.notify(f"I put {name} away until your break. Say \"stop focus\" if you need it.", "focus",
                         asked=True, urgent=True)


def _loop(session: Session) -> None:
    while session is _session:
        try:
            tick(session)
        except Exception:
            log.exception("focus check failed")
        time.sleep(EVERY)


def stop(session: Session | None = None) -> bool:
    """End this session, or whichever is running. False if it had already ended."""
    global _session
    if not _session or session not in (None, _session):
        return False
    _session, buddy.focus_until = None, 0.0
    return True


def _prepare(a: dict) -> dict:
    if a["action"] != "start":
        return a
    if _session:
        raise ToolError(f"already focusing, {tools._dur(left(_session))} left; stop that first")
    minutes = float(a.get("minutes") or 25)
    if not 1 <= minutes <= LONGEST:
        raise ToolError(f"focus can last 1 to {LONGEST} minutes")
    names = usual() if a.get("block") is None else a["block"]
    names = list(dict.fromkeys(" ".join(n.split()) for n in names if _site(n)))
    if len("; ".join(names)) > tools.SHOWN_IN_FULL // 2:
        raise ToolError("that list is too long to show you completely; block fewer things")
    return {**a, "minutes": minutes, "block": names}


def _line(a: dict) -> str:
    if a.get("action") != "start":
        return "ending your focus" if a.get("action") == "stop" else "checking your focus"
    names = a.get("block") or []
    return (f"focus for {float(a.get('minutes') or 25):g} minutes"
            + (f", minimize {', '.join(names)} whenever they come up," if names else "") + " and hold my messages until then")


@tools.tool("Focus time: 'focus 45 minutes, block discord and youtube'. Puts distracting apps and sites away and holds "
            "Toby's messages.",
            {"action": {"type": "string", "enum": ["start", "stop", "status"]}, "minutes": {"type": "number"},
             "block": {"type": "array", "items": {"type": "string"},
                       "description": "Apps and sites the user named; leave out for their usual ones"}},
            ["action"], risk="read", prepare=_prepare, describe=_line,
            confirm=lambda a: a.get("action") == "start" and bool(usual() if a.get("block") is None else a["block"]))
def focus(action: str, minutes: float = 25, block: list[str] | None = None) -> str:
    global _session
    if action == "stop":
        return "focus ended" if stop() else "no focus is running"
    if action == "status":
        return f"focusing, {tools._dur(left(_session))} left, blocking {', '.join(_session.block) or 'nothing'}" \
            if _session else "no focus is running"
    session = Session(minutes, block or [], time.time() + minutes * 60)
    if block:
        save_usual(block)
    _session, buddy.focus_until = session, session.ends
    threading.Thread(target=_loop, args=(session,), daemon=True, name="toby-focus").start()
    buddy.can_undo(lambda: stop(session))
    return f"focusing for {minutes:g} minutes" + ("" if block else "; nothing is blocked, the user can name apps or sites")
