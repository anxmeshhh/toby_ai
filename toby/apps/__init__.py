"""Hands on a messenger: find someone's chat by name.

One small file per app says what its search box is called; the way there is the same for all.
Read through UI Automation (names on screen), never with screenshots.
"""

from __future__ import annotations

import logging
import re
from typing import Any, NamedTuple

from .. import uia

log = logging.getLogger("toby.apps")


class Messenger(NamedTuple):
    name: str  # as in tools.MESSENGERS, and in the Start menu
    web: str  # used when the app isn't installed
    search: re.Pattern  # what it calls its search box


class Row(NamedTuple):
    name: str  # who the chat is with
    element: Any  # only usable on the thread that found it
    title: Any  # the part showing the name


def search_box(hwnd: int, called: re.Pattern) -> uia.Box | None:
    """The app's search box, or None (still starting, or asking you to log in)."""
    try:
        names, auto = uia._automation()
        for element in uia._find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_EditControlTypeId):
            name = (element.CurrentName or "").strip()
            if called.match(name) and not element.CurrentIsPassword:
                return uia.Box(name, "", element)
    except Exception:  # COMError isn't an OSError; the window may be gone or still loading
        log.warning("couldn't look for the search box in window %s", hwnd, exc_info=True)
    return None


def rows(hwnd: int, search: uia.Box) -> list[Row]:
    """The chats listed under the search box, top to bottom, without the found messages below them.
    Only that column: the messages of the chat that's open can be list items too."""
    try:
        names, auto = uia._automation()
        over = search.element.CurrentBoundingRectangle
        middle = (over.left + over.right) / 2

        def kind(control) -> list:
            return uia._find(names, auto, hwnd, names.UIA_ControlTypePropertyId, control)

        def top(element) -> int:
            return element.CurrentBoundingRectangle.top

        labels = [e for e in kind(names.UIA_TextControlTypeId) if (e.CurrentName or "").strip()]
        # shortcut: only the English heading; elsewhere a found message can look like a second chat, and Toby asks
        end = min((top(e) for e in labels if e.CurrentName.strip().lower() == "messages"
                    and _across(e, over.left, over.right)), default=float("inf"))
        found: list[Row] = []
        bottom = float("-inf")
        for item in sorted(kind(names.UIA_ListItemControlTypeId) + kind(names.UIA_DataItemControlTypeId), key=top):
            box = item.CurrentBoundingRectangle
            if not _across(item, middle, middle) or box.top < over.bottom:
                continue
            if box.top < bottom or box.top >= end:  # a cell inside the row before it, or a message
                continue
            inside = [e for e in labels if _within(e.CurrentBoundingRectangle, box)]
            title = min(inside, key=lambda e: (top(e), e.CurrentBoundingRectangle.left), default=item)
            name = (title.CurrentName or "").strip()
            if name:
                found.append(Row(name, item, title))
                bottom = box.bottom
        return found
    except Exception:
        log.warning("couldn't read the chats in window %s", hwnd, exc_info=True)
        return []


def _across(element, left: float, right: float) -> bool:
    box = element.CurrentBoundingRectangle
    return box.left <= right and box.right >= left


def _within(inner, outer) -> bool:
    return (outer.left <= inner.left and inner.right <= outer.right
            and outer.top <= inner.top and inner.bottom <= outer.bottom)


from . import whatsapp  # noqa: E402  (last: it uses Messenger)

APPS = {m.name: m for m in (whatsapp.APP,)}
