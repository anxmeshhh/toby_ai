"""Show me once (opt-in): you do a job, and Toby notes which buttons you clicked, to repeat it later.

It notes the app and the name of each button, menu, tab and tick box you click. Never what you type,
never window titles, no pictures. A click on anything else (a file, a chat, a web link) is only
counted, so you can see that the steps aren't the whole job. It runs only between "Show me" and Stop,
ends by itself after a few minutes, and keeps the steps in memory until you save them.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import NamedTuple

import psutil

from . import uia, winapi

log = logging.getLogger("toby.showme")

LOOK = 0.02  # seconds between looks at the mouse button
MOST = 30  # steps
MINUTES = 5


class Step(NamedTuple):
    app: str  # its program, like "excel.exe"
    kind: str  # "button", "menu", "tab", "tick box"
    name: str


class Recording:
    def __init__(self):
        self.steps: list[Step] = []
        self.missed = 0  # clicks on things that can't be repeated by name
        self.over = threading.Event()


_now: Recording | None = None


def recording() -> Recording | None:
    """What's being recorded right now."""
    return _now if _now and not _now.over.is_set() else None


def start(cfg: dict) -> Recording:
    global _now
    if not cfg.get("show_me"):
        raise PermissionError("Show me is off; you can turn it on in Settings")
    if not recording():
        _now = Recording()
        threading.Thread(target=_watch, args=(_now,), daemon=True, name="toby-showme").start()
    return _now


def stop() -> Recording | None:
    """End it. Returns what was recorded."""
    if _now:
        _now.over.set()
    return _now


def progress(rec: Recording) -> str:
    return f"{len(rec.steps)} noted" + (f", {rec.missed} can't be" if rec.missed else "")


def summary(rec: Recording) -> str:
    """What was noted, for you to check."""
    if not rec.steps:
        return "I noted no steps. I can only note named buttons, menus, tabs and tick boxes."
    said = "I noted: " + ", then ".join(f"“{s.name}” in {s.app.removesuffix('.exe')}" for s in rec.steps) + "."
    if rec.missed:
        said += f" {rec.missed} other click{'s' * (rec.missed > 1)}, like on a file or a link, can't be repeated."
    return said


def _watch(rec: Recording) -> None:
    end, was_down = time.monotonic() + MINUTES * 60, True  # the click on "Show me" itself doesn't count
    while time.monotonic() < end and len(rec.steps) < MOST and not rec.over.wait(LOOK):
        at = winapi.mouse_down()
        if at and not was_down:  # look at once: the click may close the menu it's in
            _note(rec, at)
        was_down = bool(at)
    rec.over.set()


def _note(rec: Recording, at: tuple[int, int]) -> None:
    try:
        step = pressed(*at)
    except Exception:  # an app that doesn't answer; COMError isn't an OSError
        log.info("couldn't see what was clicked", exc_info=True)
        step = None
    if rec.over.is_set() or step == OWN:
        return
    if step:
        rec.steps.append(step)
    else:
        rec.missed += 1


OWN = Step("", "", "")  # a click on Toby itself


def pressed(x: int, y: int) -> Step | None:
    """The button, menu, tab or tick box at this spot, None for anything else."""
    from ctypes import wintypes

    names, auto = uia._automation()
    kinds = {names.UIA_ButtonControlTypeId: "button", names.UIA_SplitButtonControlTypeId: "button",
             names.UIA_MenuItemControlTypeId: "menu", names.UIA_TabItemControlTypeId: "tab",
             names.UIA_CheckBoxControlTypeId: "tick box", names.UIA_RadioButtonControlTypeId: "tick box"}
    element = auto.ElementFromPoint(wintypes.POINT(x, y))
    pid = element.CurrentProcessId
    if pid == os.getpid():
        return OWN
    for _ in range(4):  # the click may land on the icon or the text inside the button
        if not element:
            break
        kind, name = kinds.get(element.CurrentControlType), (element.CurrentName or "").strip()
        if kind and name:
            return Step(psutil.Process(pid).name().lower(), kind, name[:80])
        element = auto.ControlViewWalker.GetParentElement(element)
    return None
