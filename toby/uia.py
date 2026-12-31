"""Read what a window shows, find its message box and press its buttons, through Windows UI Automation
(what screen readers use).

No screenshot, and no mouse: a button is asked to press itself. It runs when you ask about a window,
not in the background, and password boxes are skipped. The one exception: after you sent Claude Code a message,
coding.py looks at that terminal every few seconds until Claude is finished.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, NamedTuple

log = logging.getLogger("toby.uia")

ENOUGH = 40  # characters; with less than this, also collect the window's plain labels
MAX_CHARS = 20_000
LONGEST = 200_000  # of a whole page or document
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


def whole(hwnd: int) -> str:
    """Everything in the page, document or text box of a window, also what's scrolled out of view. "" when the app doesn't
    share that: then there is only read(). At most LONGEST letters."""
    parts: list[str] = []
    try:
        names, auto = _automation()
        for kind in (names.UIA_DocumentControlTypeId, names.UIA_EditControlTypeId):
            for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, kind):
                pattern = None if element.CurrentIsPassword else element.GetCurrentPattern(names.UIA_TextPatternId)
                if pattern and (room := LONGEST - sum(map(len, parts))) > 0:
                    found = pattern.QueryInterface(names.IUIAutomationTextPattern).DocumentRange
                    text = (found.GetText(room) or "").replace("\r\n", "\n").replace("\r", "\n").strip()
                    if text and not any(text in p for p in parts):  # a page also contains its own boxes
                        parts.append(text)
    except Exception:  # part of it just disappeared, or the app doesn't answer
        log.info("couldn't read all of window %s", hwnd, exc_info=True)
        return ""
    return "\n".join(parts)


ROWS, COLUMNS, SECONDS = 200, 30, 5  # of one table, and for all tables together
MOST_LINKS = 300


class Table(NamedTuple):
    name: str
    rows: list[list[str]]
    all_rows: int  # more than len(rows) when it was too long


def _inside(names, auto, hwnd: int, wanted) -> list:
    """What fits `wanted` in the page or document of a window, also what's scrolled out of view, and not in the app's own bars."""
    roots = _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId)
    found = [root.FindAll(names.TreeScope_Subtree, wanted) for root in roots or [auto.ElementFromHandle(hwnd)]]
    return [some.GetElement(i) for some in found for i in range(min(some.Length, MOST_LINKS))]


def _cell(names, auto, cell) -> str:
    if not cell or cell.CurrentIsPassword:
        return ""
    value = cell.GetCurrentPattern(names.UIA_ValuePatternId)  # Excel calls a cell "A1", and keeps what's in it here
    text = value.QueryInterface(names.IUIAutomationValuePattern).CurrentValue if value else ""
    if not (text or cell.CurrentName):
        labels = cell.FindAll(names.TreeScope_Subtree, auto.CreatePropertyCondition(
            names.UIA_ControlTypePropertyId, names.UIA_TextControlTypeId))
        text = " ".join(labels.GetElement(i).CurrentName or "" for i in range(min(labels.Length, 20)))
    return " ".join((text or cell.CurrentName or "").split())


def tables(hwnd: int) -> list[Table]:
    """The tables in the page or document of a window, without empty rows. [] when the app doesn't share them as tables."""
    found: list[Table] = []
    try:
        names, auto = _automation()
        end, seen = time.monotonic() + SECONDS, set()
        for element in _inside(names, auto, hwnd, auto.CreatePropertyCondition(names.UIA_IsGridPatternAvailablePropertyId, True)):
            if (known := tuple(element.GetRuntimeId() or ())) in seen:  # a frame is a page inside a page
                continue
            seen.add(known)
            grid = element.GetCurrentPattern(names.UIA_GridPatternId).QueryInterface(names.IUIAutomationGridPattern)
            rows, empty = [], 0
            for r in range(min(grid.CurrentRowCount, ROWS)):
                row = [_cell(names, auto, grid.GetItem(r, c)) for c in range(min(grid.CurrentColumnCount, COLUMNS))]
                empty = 0 if any(row) else empty + 1
                if any(row):
                    rows.append(row)
                if empty > 20 or time.monotonic() > end:  # an empty sheet goes on for a million rows
                    break
            wide = max((c + 1 for row in rows for c, cell in enumerate(row) if cell), default=0)
            if len(rows) > 1 and wide > 1:  # else it only puts things in place
                more = grid.CurrentRowCount if len(rows) + empty < grid.CurrentRowCount and empty <= 20 else len(rows)
                found.append(Table(" ".join((element.CurrentName or "").split()), [row[:wide] for row in rows], more))
            if time.monotonic() > end:
                break
    except Exception:
        log.info("couldn't read the tables of window %s", hwnd, exc_info=True)
    return found


def links(hwnd: int) -> list[tuple[str, str]]:
    """The links in the page of a window: (what it says, its address)."""
    found: list[tuple[str, str]] = []
    try:
        names, auto = _automation()
        for element in _inside(names, auto, hwnd, auto.CreatePropertyCondition(
                names.UIA_ControlTypePropertyId, names.UIA_HyperlinkControlTypeId)):
            value = element.GetCurrentPattern(names.UIA_ValuePatternId)
            url = (value.QueryInterface(names.IUIAutomationValuePattern).CurrentValue or "").strip() if value else ""
            link = " ".join((element.CurrentName or "").split()), url
            if link[0] and re.match(r"https?://", url, re.I) and link not in found:
                found.append(link)
    except Exception:
        log.info("couldn't read the links of window %s", hwnd, exc_info=True)
    return found


def on_page(hwnd: int, name: str = "", boxes: bool = False) -> list[Control]:
    """What can be pressed in the page of a browser window, or with boxes what can be filled in; also what's scrolled out of
    view, and never the browser's own buttons. name: only with this in the name."""
    try:
        names, auto = _automation()
        kinds = {getattr(names, f"UIA_{kind}ControlTypeId"): kind for kind in (("Edit", "ComboBox") if boxes else KINDS)}
        wanted = auto.CreatePropertyConditionEx(names.UIA_NamePropertyId, name, names.PropertyConditionFlags_IgnoreCase
                                                | names.PropertyConditionFlags_MatchSubstring) if name else auto.CreateTrueCondition()
        found: dict[tuple, Control] = {}  # a frame is a page inside a page: each thing once
        for root in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId):
            elements = root.FindAll(names.TreeScope_Subtree, wanted)
            for i in range(min(elements.Length, 2000)):
                e = elements.GetElement(i)
                kind, called = kinds.get(e.CurrentControlType), " ".join((e.CurrentName or "").split())
                if not (kind and called and e.CurrentIsEnabled) or e.CurrentIsPassword:
                    continue
                value = e.GetCurrentPattern(names.UIA_ValuePatternId) if boxes else None
                if boxes and (not value or value.QueryInterface(names.IUIAutomationValuePattern).CurrentIsReadOnly):
                    continue  # a list to choose from is pressed, not filled in
                key = tuple(e.GetRuntimeId() or ())
                found[key] = Control(called, kind, rect_of(e), e, key, getattr(e, "CurrentAutomationId", "") or "")
        return list(found.values())
    except Exception:
        log.warning("couldn't look for buttons in the page of window %s", hwnd, exc_info=True)
        return []


def value_of(control: Control) -> str:
    """Where a link goes, or what's in a box."""
    try:
        names, _ = _automation()
        value = _way(names, control, "Value")
        return (value.CurrentValue or "").strip() if value else ""
    except Exception:
        log.info("couldn't see the value of %r", control.name, exc_info=True)
        return ""


def bring_up(control: Control) -> None:
    """Scroll a page until this is in view, if the app can."""
    try:
        names, _ = _automation()
        if way := _way(names, control, "ScrollItem"):
            way.ScrollIntoView()
    except Exception:
        log.info("couldn't scroll to %r", control.name, exc_info=True)


def scroll(hwnd: int, to: str) -> bool:
    """Scroll the page of a browser window "down" or "up" by about a screen, or to the "top" or "bottom". False: it can't."""
    try:
        names, auto = _automation()
        for page in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId):
            pattern = page.GetCurrentPattern(names.UIA_ScrollPatternId)
            way = pattern.QueryInterface(names.IUIAutomationScrollPattern) if pattern else None
            if way and way.CurrentVerticallyScrollable:
                if to in ("top", "bottom"):
                    way.SetScrollPercent(-1, 0 if to == "top" else 100)
                else:
                    way.Scroll(names.ScrollAmount_NoAmount, names.ScrollAmount_LargeDecrement if to == "up" else names.ScrollAmount_LargeIncrement)
                return True
    except Exception:
        log.info("couldn't scroll window %s", hwnd, exc_info=True)
    return False


def in_page(hwnd: int, rect: tuple | None) -> bool:
    """Whether this place is in the page, and not in the browser's own bars. True when I can't tell."""
    try:
        names, auto = _automation()
        return not rect or _in_a_page(rect, [rect_of(e) for e in _find(
            names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId)])
    except Exception:
        return True


def shares_page(hwnd: int) -> bool:
    """Whether this browser window shows its page now, and not only its own tabs and buttons. A covered or minimized
    page is asleep and doesn't (measured with Brave 159: awake, it's there on the second look).
    Also True when that can't be told: then reading it says what there is."""
    try:
        names, auto = _automation()
        for again in (True, False):
            for page in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId):
                if page.FindFirst(names.TreeScope_Descendants, auto.CreateTrueCondition()):  # else an empty shell
                    return True
            if again:
                time.sleep(0.6)  # the first question wakes it up
        return False
    except Exception:
        log.warning("couldn't look for the page in window %s", hwnd, exc_info=True)
        return True


# ---- pages that are for you, not for Toby ----------------------------------------------

# shortcut: English pages only; a login in any language is found by its password box
CAPTCHA = re.compile(r"i(?:'|’)?m not a robot|\bcaptcha\b|(?:verify|confirm|check\w*|make sure)\b.{0,30}\b(?:you(?:'|’)?re|you are|if you are)"
                     r" (?:a |not a )?(?:human|robot|bot)", re.I)
CODE = re.compile(r"\benter\b.{0,40}\bcode\b|\bcode\b.{0,30}\b(?:we sent|sent to)\b|\b(?:two|2)[- ](?:factor|step) (?:auth|verif)|"
                  r"open your authenticator|approve (?:the )?sign[- ]?in", re.I)
# a sign-in that asks who you are first, and for the password on the next page. Not just a "Log in" link somewhere
SIGN_IN = re.compile(r"\b(?:sign|log) ?in\s+(?:to|with|using)\b|\buse your \w+ account\b|\bforgot (?:your )?(?:email|username)\b", re.I)
WHO = re.compile(r"(?:e-?mail|phone|mobile|user ?name)\b", re.I)
SHORT_PAGE = 1500  # characters; a longer page is a mail or a chat that only talks about codes


# shortcut: the names of the boxes in English; a page in another language that asks for a card isn't recognized
CARD = re.compile(r"\b(?:(?:credit|debit) card|card ?(?:number|no\b|holder)|name on (?:the )?card|cvv|cvc|security code|expiry|expiration date"
                  r"|iban|account number|routing number|sort code|ifsc|upi (?:id|pin))\b", re.I)


def needs_you(hwnd: int) -> str:
    """Why this window waits for something only you should do, or ""."""
    try:
        names, auto = _automation()
        if _find(names, auto, hwnd, names.UIA_IsPasswordPropertyId, True):
            return "it asks for your password"
        boxes = [(e.CurrentName or "").strip() for e in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_EditControlTypeId)]
        if any(map(CARD.search, boxes)):
            return "it asks for your card or bank details"
        text = _read(names, auto, hwnd)
        asks_who = bool(SIGN_IN.search(text)) and any(map(WHO.match, boxes))
    except Exception:
        log.info("couldn't look for a login in window %s", hwnd, exc_info=True)
        return ""
    if len(text) > SHORT_PAGE:
        return ""
    return "it wants to know that you're human" if CAPTCHA.search(text) else \
        "it asks for a code that only you have" if CODE.search(text) else "it asks you to sign in" if asks_who else ""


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
    id: tuple = ()  # to find it again on another thread
    inner: str = ""  # what the app's maker calls it: the same in every language, but often empty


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
                    found.append(Control(called, kind, rect_of(element), element,
                                         tuple(element.GetRuntimeId() or ()), getattr(element, "CurrentAutomationId", "") or ""))
                    if not name and len(found) >= MOST_NAMES:
                        return found
        except Exception:  # that window just closed, or it doesn't answer
            log.info("couldn't list the buttons of window %s", hwnd, exc_info=True)
    return found


# What a browser calls its private window: in the name it tells screen readers, or on a button next to the address.
# shortcut: from memory, for browsers in English, not measured; in another language only Firefox is recognized (reading.py)
PRIVATE = {"chrome.exe": "incognito", "msedge.exe": "inprivate", "brave.exe": "private", "opera.exe": "private", "vivaldi.exe": "private",
           "arc.exe": "incognito"}


def private(hwnd: int, exe: str) -> bool:
    """Whether this browser window is a private one. Its title doesn't say so in every browser. True when I can't tell."""
    word = PRIVATE.get(exe.lower())
    if not word:
        return False
    try:
        names, auto = _automation()
        window = auto.ElementFromHandle(hwnd)
        if re.search(rf"\b{word}\b\W*$", window.CurrentName or "", re.I):
            return True
        pages = [rect_of(e) for e in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId)]
        found = window.FindAll(names.TreeScope_Subtree, auto.CreatePropertyConditionEx(
            names.UIA_NamePropertyId, word, names.PropertyConditionFlags_IgnoreCase | names.PropertyConditionFlags_MatchSubstring))
        for i in range(min(found.Length, 300)):
            e = found.GetElement(i)
            if (e.CurrentControlType in (names.UIA_ButtonControlTypeId, names.UIA_MenuItemControlTypeId)
                    and re.match(rf"{word}\b", (e.CurrentName or "").strip(), re.I) and not _in_a_page(rect_of(e), pages)):
                return True
        return False
    except Exception:
        log.warning("couldn't tell whether window %s is private", hwnd, exc_info=True)
        return True


def address(hwnd: int) -> str:
    """The address of the page that's showing in a browser window, or ""."""
    try:
        names, auto = _automation()
        for page in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId):
            value = page.GetCurrentPattern(names.UIA_ValuePatternId)
            url = (value.QueryInterface(names.IUIAutomationValuePattern).CurrentValue or "").strip() if value else ""
            if re.match(r"[\w-]+:", url):
                return url
    except Exception:
        log.info("couldn't see the address in window %s", hwnd, exc_info=True)
    return ""


def _in_a_page(r: tuple, pages: list[tuple]) -> bool:
    return any(p[0] <= r[0] and p[1] <= r[1] and r[2] <= p[2] and r[3] <= p[3] for p in pages)


def tabs(hwnd: int) -> list[Control]:
    """The browser's own tabs, not the ones a web page draws."""
    try:
        names, auto = _automation()
        pages = [rect_of(e) for e in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_DocumentControlTypeId)]
        found = []
        for e in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_TabItemControlTypeId):
            r = rect_of(e)
            if e.CurrentName and not _in_a_page(r, pages):
                found.append(Control(e.CurrentName, "TabItem", r, e, tuple(e.GetRuntimeId() or ())))
        return found
    except Exception:
        log.warning("couldn't list the tabs of window %s", hwnd, exc_info=True)
        return []


def chosen(row: list[Control]) -> Control | None:
    """The one of these tabs that's showing now. Only on the thread that found them."""
    try:
        names, _ = _automation()
        return next((c for c in row if (way := _way(names, c, "SelectionItem")) and way.CurrentIsSelected), None)
    except Exception:  # one was just closed
        log.info("couldn't see which tab is showing", exc_info=True)
        return None


def matching(name: str, found: list[Control]) -> list[Control]:
    """The controls called `name`, else those with it in their name. A link inside a list row of the same name counts
    once: pressing either does the same."""
    exact = [c for c in found if same_name(c.name) == same_name(name)]
    left: list[Control] = []
    for c in exact or found:
        inside = c.rect[2] > c.rect[0] and any(o.rect[0] <= c.rect[0] and o.rect[1] <= c.rect[1] and o.rect[2] >= c.rect[2] and o.rect[3] >= c.rect[3]
                     and same_name(o.name) == same_name(c.name) for o in left)
        if not inside:
            left.append(c)
    return left


def _way(names, control: Control, kind: str):
    """What the app lets you do with it ("Toggle", "Invoke"...), or None."""
    pattern = control.element.GetCurrentPattern(getattr(names, f"UIA_{kind}PatternId"))
    return pattern.QueryInterface(getattr(names, f"IUIAutomation{kind}Pattern")) if pattern else None


def state(control: Control, did: str, hwnds: list[int]) -> tuple[Control, int] | None:
    """For undo, right before or after a press(): the tick box or menu and how it is now, or the tab that's chosen
    now. did: what press() says it does. None when there's no way to tell."""
    try:
        names, _ = _automation()
        if did == "switched":
            return control, _way(names, control, "Toggle").CurrentToggleState
        if did == "opened":
            return control, _way(names, control, "ExpandCollapse").CurrentExpandCollapseState
        if did == "chose" and control.kind in ("TabItem", "RadioButton"):
            row = [c for c in controls(hwnds) if c.kind == control.kind]
            chosen = [c for c in row if (way := _way(names, c, "SelectionItem")) and way.CurrentIsSelected]
            return (chosen[0], 1) if len(chosen) == 1 and any(c.id == control.id for c in row) else None
    except Exception:
        log.info("couldn't see how %r is set", control.name, exc_info=True)
    return None


def press_back(hwnds: list[int], did: str, before: tuple[Control, int], after: tuple[Control, int]) -> str:
    """Undo a press(), only if everything is still as it was right after it. "" when that worked, else why not."""
    try:
        names, _ = _automation()
        found = {c.id: c for wanted in (before[0], after[0]) for c in controls(hwnds, same_name(wanted.name))}
        old, new = found.get(before[0].id), found.get(after[0].id)
        if not old or not new:
            return "it isn't on screen any more"
        now = state(new, did, hwnds)
        if not now or (now[0].id, now[1]) != (after[0].id, after[1]):
            return "it was changed again since, so I left it alone"
        if did == "chose":
            _way(names, old, "SelectionItem").Select()
        elif did == "opened":
            _way(names, old, "ExpandCollapse").Collapse()
        else:
            for _ in range(2):  # a tick box can have three states
                _way(names, old, "Toggle").Toggle()
                if state(old, did, hwnds)[1] == before[1]:
                    break
        now = state(old, did, hwnds)
        return "" if now and (now[0].id, now[1]) == (before[0].id, before[1]) else "the app didn't change it back; look at it"
    except Exception:
        log.warning("couldn't press it back", exc_info=True)
        return "the app didn't answer; look at it"


def kind_of_press(control: Control) -> str:
    """What press() is going to say, without pressing."""
    return _press(control, really=False)


def press(control: Control) -> str:
    """Ask the app to press it: "opened" a menu, "switched" a tick box, "chose" a tab or option, or "pressed".
    "" when the app has no such way: then nothing happened. Any error comes after the app was asked."""
    return _press(control, really=True)


def _press(control: Control, really: bool) -> str:
    names, _ = _automation()
    menu = _way(names, control, "ExpandCollapse") if control.kind in ("MenuItem", "ComboBox", "TreeItem") else None
    if menu and menu.CurrentExpandCollapseState != names.ExpandCollapseState_LeafNode:
        if really:
            menu.Expand()
        return "opened"
    for kind, act, did in (("Invoke", "Invoke", "pressed"), ("Toggle", "Toggle", "switched"),
                           ("SelectionItem", "Select", "chose"), ("ExpandCollapse", "Expand", "opened"),
                           ("LegacyIAccessible", "DoDefaultAction", "pressed")):
        found = _way(names, control, kind)
        if found and (kind != "LegacyIAccessible" or found.CurrentDefaultAction):
            if really:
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
    id: tuple = ()  # to find it again with put_text(); () when the app wouldn't let its text be replaced
    rect: tuple[int, int, int, int] | None = None  # left, top, right, bottom on the screen


def rect_of(element) -> tuple[int, int, int, int]:
    r = element.CurrentBoundingRectangle
    return r.left, r.top, r.right, r.bottom


def _field(names, element) -> Field:
    name, rect = (element.CurrentName or "").strip(), rect_of(element)
    if element.CurrentIsPassword:
        return Field(name, None, True, False, (), rect)
    value = element.GetCurrentPattern(names.UIA_ValuePatternId)
    if value:
        value = value.QueryInterface(names.IUIAutomationValuePattern)
        locked = bool(value.CurrentIsReadOnly)
        # a plain box only: replacing the text of a whole document would lose its layout
        plain = not locked and element.CurrentControlType == names.UIA_EditControlTypeId
        return Field(name, value.CurrentValue or "", False, locked, tuple(element.GetRuntimeId()) if plain else (), rect)
    pattern = element.GetCurrentPattern(names.UIA_TextPatternId)
    text = pattern.QueryInterface(names.IUIAutomationTextPattern).DocumentRange.GetText(MAX_CHARS) if pattern else None
    return Field(name, text, False, False, (), rect)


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


def put_text(hwnd: int, box_id: tuple, expected: str, text: str) -> str:
    """Replace the text of a box from cursor(), only if it's still `expected`. "" when that worked, else why not."""
    try:
        names, auto = _automation()
        for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_EditControlTypeId):
            if tuple(element.GetRuntimeId()) == box_id:
                value = element.GetCurrentPattern(names.UIA_ValuePatternId).QueryInterface(names.IUIAutomationValuePattern)
                if value.CurrentValue != expected:
                    return "the text there has changed since, so I left it alone"
                value.SetValue(text)
                time.sleep(0.1)
                return "" if (value.CurrentValue or "") == text else "the app didn't take the old text back; look at that box"
    except Exception:
        log.warning("couldn't put text back in window %s", hwnd, exc_info=True)
        return "the app didn't answer; look at that box"
    return "that box isn't on screen any more"


def heading(hwnd: int, box: Box) -> str:
    """The name at the top of the chat that `box` belongs to. "" when there is none."""
    return next(iter(above(hwnd, box)), "")


def above(hwnd: int, box: Box) -> list[str]:
    """The labels at the top of the chat that `box` belongs to: straight above it, in the top fifth of the window."""
    try:
        names, auto = _automation()
        window, below = auto.ElementFromHandle(hwnd).CurrentBoundingRectangle, box.element.CurrentBoundingRectangle
        limit = window.top + (window.bottom - window.top) / 5
        labels = []
        for element in _find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_TextControlTypeId):
            at, name = element.CurrentBoundingRectangle, (element.CurrentName or "").strip()
            if name and at.top < limit and at.bottom <= below.top and at.right > below.left and at.left < below.right:
                labels.append((at.top, at.left, name))
        return [name for *_, name in sorted(labels)]
    except Exception:
        log.warning("couldn't read whose chat is open in window %s", hwnd, exc_info=True)
        return []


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
