"""Read what a window shows, through Windows UI Automation (what screen readers use).

Text only: no screenshot. It runs when you ask about a window, never in the background,
and password boxes are skipped.
"""

from __future__ import annotations

import logging
import time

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
