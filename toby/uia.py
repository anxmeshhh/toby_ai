"""Read what a window shows, find its message box and press its buttons, through Windows UI Automation
(what screen readers use).

No screenshot, and no mouse: a button is asked to press itself. It runs when you ask about a window,
never in the background, and password boxes are skipped.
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


# ---- buttons, menus, tabs, tick boxes ------------------------------------------------

KINDS = ("Button", "SplitButton", "MenuItem", "Hyperlink", "TabItem", "CheckBox", "RadioButton", "ListItem", "TreeItem",
         "ComboBox")
MOST_NAMES = 40


class Control(NamedTuple):
    name: str
    kind: str  # one of KINDS
    rect: tuple[int, int, int, int]  # left, top, right, bottom on the screen
    element: Any  # only usable on the thread that found it


def same_name(name: str) -> str:
    """"Save &As…" and "save as" are the same button."""
    return " ".join(re.sub(r"\t.*|&|\.{3}|…", "", name).lower().split())


def controls(hwnds: list[int], name: str = "") -> list[Control]:
    """What can be pressed in these windows: everything with `name` in its name, or the first MOST_NAMES."""
    names, auto = _automation()
    kinds = {getattr(names, f"UIA_{kind}ControlTypeId"): kind for kind in KINDS}
    wanted = auto.CreatePropertyCondition(names.UIA_IsOffscreenPropertyId, False)
    if name:
        ignore_case_and_part = names.PropertyConditionFlags_IgnoreCase | names.PropertyConditionFlags_MatchSubstring
        wanted = auto.CreateAndCondition(wanted, auto.CreatePropertyConditionEx(
            names.UIA_NamePropertyId, name, ignore_case_and_part))
    found: list[Control] = []
    for hwnd in hwnds:
        try:
            elements = auto.ElementFromHandle(hwnd).FindAll(names.TreeScope_Subtree, wanted)
            for i in range(min(elements.Length, 1000)):
                element = elements.GetElement(i)
                kind, called = kinds.get(element.CurrentControlType), " ".join((element.CurrentName or "").split())
                if kind and called and element.CurrentIsEnabled:
                    found.append(Control(called, kind, rect_of(element), element))
                    if not name and len(found) >= MOST_NAMES:
                        return found
        except Exception:  # that window just closed, or it doesn't answer
            log.info("couldn't list the buttons of window %s", hwnd, exc_info=True)
    return found


def matching(name: str, found: list[Control]) -> list[Control]:
    """The controls called `name`, else those with it in their name. A link inside a list row of the same name counts
    once: pressing either does the same."""
    exact = [c for c in found if same_name(c.name) == same_name(name)]
    left: list[Control] = []
    for c in exact or found:
        inside = any(o.rect[0] <= c.rect[0] and o.rect[1] <= c.rect[1] and o.rect[2] >= c.rect[2] and o.rect[3] >= c.rect[3]
                     and same_name(o.name) == same_name(c.name) for o in left)
        if not inside:
            left.append(c)
    return left


def press(control: Control) -> str:
    """Ask the app to press it: "opened" a menu, "switched" a tick box, "chose" a tab or option, or "pressed".
    "" when the app has no such way: then nothing happened. Any error comes after the app was asked."""
    names, _ = _automation()

    def way(kind: str):
        pattern = control.element.GetCurrentPattern(getattr(names, f"UIA_{kind}PatternId"))
        return pattern.QueryInterface(getattr(names, f"IUIAutomation{kind}Pattern")) if pattern else None

    menu = way("ExpandCollapse") if control.kind in ("MenuItem", "ComboBox", "TreeItem") else None
    if menu and menu.CurrentExpandCollapseState != names.ExpandCollapseState_LeafNode:
        menu.Expand()
        return "opened"
    for kind, act, did in (("Invoke", "Invoke", "pressed"), ("Toggle", "Toggle", "switched"),
                           ("SelectionItem", "Select", "chose"), ("ExpandCollapse", "Expand", "opened"),
                           ("LegacyIAccessible", "DoDefaultAction", "pressed")):
        found = way(kind)
        if found and (kind != "LegacyIAccessible" or found.CurrentDefaultAction):
            getattr(found, act)()
            return did
    return ""


# ---- where the cursor is ---------------------------------------------------------------

class Field(NamedTuple):
    """Where the cursor is."""
    name: str
    text: str | None  # what's in it; None when the app doesn't share that
    password: bool
    locked: bool  # it can't be typed in, like a web page itself: there, letters are shortcuts
    rect: tuple[int, int, int, int] | None = None  # left, top, right, bottom on the screen


def rect_of(element) -> tuple[int, int, int, int]:
    r = element.CurrentBoundingRectangle
    return r.left, r.top, r.right, r.bottom


def _field(names, element) -> Field:
    name, rect = (element.CurrentName or "").strip(), rect_of(element)
    if element.CurrentIsPassword:
        return Field(name, None, True, False, rect)
    value = element.GetCurrentPattern(names.UIA_ValuePatternId)
    if value:
        value = value.QueryInterface(names.IUIAutomationValuePattern)
        return Field(name, value.CurrentValue or "", False, bool(value.CurrentIsReadOnly), rect)
    pattern = element.GetCurrentPattern(names.UIA_TextPatternId)
    text = pattern.QueryInterface(names.IUIAutomationTextPattern).DocumentRange.GetText(MAX_CHARS) if pattern else None
    return Field(name, text, False, False, rect)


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


def heading(hwnd: int, box: Box) -> str:
    """The name at the top of the chat that `box` belongs to: the first label straight above it, in the
    top fifth of the window. "" when there is none."""
    try:
        names, auto = _automation()
        window, below = auto.ElementFromHandle(hwnd).CurrentBoundingRectangle, box.element.CurrentBoundingRectangle
        limit = window.top + (window.bottom - window.top) / 5
        labels = []
        for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_TextControlTypeId):
            at, name = element.CurrentBoundingRectangle, (element.CurrentName or "").strip()
            if name and at.top < limit and at.bottom <= below.top and at.right > below.left and at.left < below.right:
                labels.append((at.top, at.left, name))
        return min(labels)[2] if labels else ""
    except Exception:
        log.warning("couldn't read whose chat is open in window %s", hwnd, exc_info=True)
        return ""


def focus(box: Box | Control) -> bool:
    """Put the cursor in a box, or on a button. True only when it's really there."""
    try:
        box.element.SetFocus()
        for _ in range(10):
            if box.element.CurrentHasKeyboardFocus:
                return True
            time.sleep(0.05)
    except Exception:
        log.warning("couldn't put the cursor in %r", box.name, exc_info=True)
    return False
