"""Read what a window shows and find its message box, through Windows UI Automation (what screen readers use).

Text only: no screenshot. It runs when you ask about a window, never in the background,
and password boxes are skipped.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, NamedTuple

log = logging.getLogger("toby.uia")

ENOUGH = 40  # characters; with less than this, also collect the window's plain labels
MAX_CHARS = 20_000
WAIT_MS = 3000  # per question to the app, so a frozen app can't freeze Toby


def _automation():
    """(the UI Automation names, the object to ask). Made per call: COM objects belong to one thread."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    names = comtypes.client.GetModule("UIAutomationCore.dll")
    auto = comtypes.client.CreateObject(names.CUIAutomation8, interface=names.IUIAutomation2)
    auto.AutoSetFocus = False  # reading must not move your cursor
    auto.ConnectionTimeout = auto.TransactionTimeout = WAIT_MS
    return names, auto


def _find(names, auto, hwnd: int, prop: int, value) -> list:
    """Elements on screen in the window whose property `prop` is `value`."""
    on_screen = auto.CreatePropertyCondition(names.UIA_IsOffscreenPropertyId, False)
    found = auto.ElementFromHandle(hwnd).FindAll(
        names.TreeScope_Subtree, auto.CreateAndCondition(on_screen, auto.CreatePropertyCondition(prop, value)))
    return [found.GetElement(i) for i in range(min(found.Length, 300))]


def _visible_text(names, element) -> str:
    pattern = element.GetCurrentPattern(names.UIA_TextPatternId)
    if not pattern or element.CurrentIsPassword:
        return ""
    ranges = pattern.QueryInterface(names.IUIAutomationTextPattern).GetVisibleRanges()
    return "\n".join(ranges.GetElement(i).GetText(MAX_CHARS) for i in range(ranges.Length)).strip()


def _read(names, auto, hwnd: int) -> str:
    parts: list[str] = []

    def add(get) -> None:
        try:
            text = (get() or "").strip()
        except Exception:  # that part of the window just disappeared
            return
        if text and not any(text in p for p in parts):  # a page also contains its own paragraphs
            parts.append(text)

    for element in _find(names, auto, hwnd, names.UIA_IsTextPatternAvailablePropertyId, True):
        add(lambda e=element: _visible_text(names, e))
        if sum(map(len, parts)) > MAX_CHARS:
            break
    if sum(map(len, parts)) < ENOUGH:  # pop-ups are made of labels
        for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_TextControlTypeId):
            add(lambda e=element: e.CurrentName)
    return "\n".join(parts)[:MAX_CHARS]


def read(hwnd: int) -> str:
    """The text visible in a window, or "" if the app doesn't share it."""
    try:
        names, auto = _automation()
        text = _read(names, auto, hwnd)
        if not text:  # browsers only start sharing after the first question
            time.sleep(0.6)
            text = _read(names, auto, hwnd)
        return text
    except Exception:  # COMError isn't an OSError, and any failure means the same: nothing to read
        log.warning("couldn't read window %s", hwnd, exc_info=True)
        return ""


# ---- message boxes ------------------------------------------------------------------

# What WhatsApp, Teams, Gmail and Outlook call the box you write in ("Type a message to Mom").
MESSAGE_BOX = re.compile(r"(type|write)\b.*\b(message|reply|to)\b|type a message|message( body)?\b|reply\b", re.I)


class Box(NamedTuple):
    name: str
    text: str  # what's already in it
    element: Any  # only usable on the thread that found it


def message_boxes(hwnd: int) -> list[Box]:
    """The boxes for writing a message that are visible in a window."""
    try:
        names, auto = _automation()
        found = []
        for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_EditControlTypeId):
            name = (element.CurrentName or "").strip()
            if MESSAGE_BOX.match(name) and not element.CurrentIsPassword:
                value = element.GetCurrentPattern(names.UIA_ValuePatternId)
                text = value.QueryInterface(names.IUIAutomationValuePattern).CurrentValue if value else ""
                text = (text or "").strip()
                found.append(Box(name, "" if text == name else text, element))  # an empty box may show its name
        return found
    except Exception:
        log.warning("couldn't look for a message box in window %s", hwnd, exc_info=True)
        return []


class Field(NamedTuple):
    """Where the cursor is."""
    name: str
    text: str | None  # what's in it; None when the app doesn't share that
    password: bool
    locked: bool  # it can't be typed in, like a web page itself: there, letters are shortcuts


def _field(names, element) -> Field:
    name = (element.CurrentName or "").strip()
    if element.CurrentIsPassword:
        return Field(name, None, True, False)
    value = element.GetCurrentPattern(names.UIA_ValuePatternId)
    if value:
        value = value.QueryInterface(names.IUIAutomationValuePattern)
        return Field(name, value.CurrentValue or "", False, bool(value.CurrentIsReadOnly))
    pattern = element.GetCurrentPattern(names.UIA_TextPatternId)
    text = pattern.QueryInterface(names.IUIAutomationTextPattern).DocumentRange.GetText(MAX_CHARS) if pattern else None
    return Field(name, text, False, False)


def cursor() -> Field | None:
    """The box that gets what's typed right now, or None if the app doesn't say."""
    try:
        names, auto = _automation()
        field = _field(names, auto.GetFocusedElement())
        if field.locked:  # a browser that only just started sharing may name the page instead of the box in it
            time.sleep(0.6)
            field = _field(names, auto.GetFocusedElement())
        return field
    except Exception:
        log.info("couldn't see where the cursor is", exc_info=True)
        return None


def focus(box: Box) -> bool:
    """Put the cursor in a box. True only when it's really there."""
    try:
        box.element.SetFocus()
        for _ in range(10):
            if box.element.CurrentHasKeyboardFocus:
                return True
            time.sleep(0.05)
    except Exception:
        log.warning("couldn't put the cursor in %r", box.name, exc_info=True)
    return False
