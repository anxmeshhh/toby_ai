"""Hands on a messenger: find someone's chat by name.

One small file per app says what its search box is called; the way there is the same for all.
Read through UI Automation (names on screen), never with screenshots.
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, NamedTuple

from .. import driving, filework, setups, timing, tools, uia, verify, winapi
from ..tools import ToolError

log = logging.getLogger("toby.apps")


class Messenger(NamedTuple):
    name: str  # as in tools.MESSENGERS, and in the Start menu
    search: re.Pattern  # what it calls its search box
    keys: tuple[str, ...] = ()  # what opens the search box, if it isn't always there


class Row(NamedTuple):
    name: str  # who the chat is with
    element: Any  # only usable on the thread that found it
    title: Any  # the part showing the name
    rect: tuple[int, int, int, int] | None = None  # on the screen


def search_box(hwnd: int, called: re.Pattern) -> uia.Box | None:
    """The app's search box, or None (still starting, or asking you to log in)."""
    try:
        names, auto = uia._automation()
        for element in uia._find(names, auto, hwnd, names.UIA_ControlTypePropertyId, names.UIA_EditControlTypeId):
            name = (element.CurrentName or "").strip()
            if called.match(name) and not element.CurrentIsPassword:
                text = _value(names, element)
                return uia.Box(name, "" if text.strip() == name else text, element)  # an empty box may show its name
    except Exception:  # COMError isn't an OSError; the window may be gone or still loading
        log.warning("couldn't look for the search box in window %s", hwnd, exc_info=True)
    return None


# WhatsApp's app has no part with the name alone, only "Robin 1 Yesterday" or "2 unread messages Dinner 10:32 pm".
# shortcut: English words and these date forms only; elsewhere the name keeps its time and Toby asks instead
_WHEN = re.compile(r"\s+(yesterday|today|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
                   r"|\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}:\d{2}(\s?[ap]m)?)$", re.I)
_UNREAD = re.compile(r"^\d+ unread messages?\s+", re.I)


def _name_only(name: str) -> str:
    return _UNREAD.sub("", _WHEN.sub("", name.strip())).strip() or name.strip()


def _value(names, element) -> str:
    """What's typed in a box; "" if the app doesn't say."""
    try:
        value = element.GetCurrentPattern(names.UIA_ValuePatternId)
        return (value.QueryInterface(names.IUIAutomationValuePattern).CurrentValue if value else "") or ""
    except Exception:  # COMError: then Toby types over nothing, and a leftover makes the search find no one
        return ""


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
        # shortcut: only the English headings; elsewhere a found message can look like a second chat, and Toby asks.
        # "Groups in common": groups you share with the person you searched, each "<name> is also in this group" (#180)
        end = min((top(e) for e in labels if e.CurrentName.strip().lower() in ("messages", "groups in common")
                    and _across(e, over.left, over.right)), default=float("inf"))
        found: list[Row] = []
        bottom = float("-inf")
        items = sorted(kind(names.UIA_ListItemControlTypeId) + kind(names.UIA_DataItemControlTypeId), key=top)
        for item in items:
            box = item.CurrentBoundingRectangle
            if not _across(item, middle, middle) or box.top < over.bottom:
                continue
            if box.top < bottom or box.top >= end:  # a cell inside the row before it, or a message
                continue
            inside = [e for e in labels if _within(e.CurrentBoundingRectangle, box)]
            if (item.CurrentName or "").strip() in {e.CurrentName.strip() for e in inside}:
                continue  # a heading, like "Chats", that the app lists as a row (#180)
            title = min(inside, key=lambda e: (top(e), e.CurrentBoundingRectangle.left), default=item)
            name = (title.CurrentName or "").strip()
            if title is item:  # no text inside: the name, with its time, is a part of the row's own name (#180)
                whole = name
                parts = [e for e in items if e is not item and _within(e.CurrentBoundingRectangle, box)
                         and (e.CurrentName or "").strip() and whole.startswith(e.CurrentName.strip())
                         and e.CurrentName.strip() != whole]
                name = _name_only(min(parts, key=lambda e: len(e.CurrentName)).CurrentName) if parts else name
            if name:
                found.append(Row(name, item, title, uia.rect_of(item)))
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


def presses(row: Row):
    """Ways to open a row without the mouse, one at a time: an app can accept a press and still do
    nothing, so look whether the chat opened before trying the next."""
    names, _ = uia._automation()
    invoke = names.UIA_InvokePatternId, names.IUIAutomationInvokePattern, "Invoke"
    # the name first: on a web page a press travels outwards from it, never inwards from the row
    for element, (pattern, kind, act) in (
            (row.title, invoke), (row.element, invoke),
            (row.title, (names.UIA_LegacyIAccessiblePatternId, names.IUIAutomationLegacyIAccessiblePattern,
                         "DoDefaultAction")),
            (row.element, (names.UIA_SelectionItemPatternId, names.IUIAutomationSelectionItemPattern, "Select"))):
        try:
            can = element.GetCurrentPattern(pattern)
            if not can:
                continue
            getattr(can.QueryInterface(kind), act)()
        except Exception:  # this part can't do it, or it just moved
            log.info("couldn't %s a chat", act, exc_info=True)
            continue
        yield act


# ---- the way to a chat ---------------------------------------------------------------

STEP = 0.1  # seconds between looks
SETTLE = 0.25  # between two looks at the list, which must be the same: names may still be coming in


def _until(look, seconds: float, step: float = STEP):
    """Keep looking until there is something, for this long."""
    with timing.part("looking"):
        for _ in timing.looks(seconds, step):
            driving.check("sent nothing")
            found = look()
            if found:
                return found
    return None


def open_window(app: Messenger) -> winapi.Window | None:
    """The app's window if one is open: its own rather than the page inside it or a browser tab."""
    mine = [w for w in winapi.windows() if tools._messenger(w) == app.name]
    return min(mine, key=lambda w: w.exe.lower() in {tools.PAGE, *setups.BROWSERS}, default=None)


def _window(app: Messenger) -> winapi.Window:
    """The app's open window, else start it, or its website (tools.way_to)."""
    win = open_window(app)
    if win:
        return win
    way = tools.way_to(app.name, min_score=85)
    if not way:
        raise ToolError(f"{app.name} isn't installed")
    tools.start(way)
    win = _until(lambda: open_window(app), 20)
    if not win:
        raise ToolError(f"{app.name} didn't open")
    return win


def _same(a: str, b: str) -> bool:
    """The same name, though one place may show it without its emoji."""
    def plain_text(name: str) -> str:  # \w would drop the vowel signs of Hindi and make other names equal
        return "".join(c for c in name.casefold() if unicodedata.category(c)[0] in "LMN" and c != "\ufe0f")

    plain = [plain_text(a), plain_text(b)]
    return plain[0] == plain[1] if all(plain) else a.strip() == b.strip()


def _with_words(person: str, found: list[Row]) -> list[Row]:
    words = [re.compile(rf"(?<!\w){re.escape(w)}", re.I) for w in person.split()]
    return [r for r in found if _same(r.name, person) or all(w.search(r.name) for w in words)]


def _called(person: str, name: str) -> bool:
    """You call this chat that: its name, or how it starts. "Sam" is Sam Smith, not Sampath, Sam's trip or Friends of Sam."""
    return _same(name, person) or bool(re.match(rf"{re.escape(person)}(?![\w'’])", name, re.I))


ME = re.compile(r"me|my ?self|you|yourself", re.I)
_MINE = re.compile(r".*\(you\)", re.I)  # WhatsApp lists your own chat as "Sam (You)". shortcut: English WhatsApp only


def _mine(app: Messenger, found: list[Row]) -> Row:
    """The chat with yourself."""
    mine = [r for r in found if _MINE.fullmatch(r.name)]
    if len(mine) != 1:
        raise ToolError(f"I can't find the user's own chat in {app.name}. Ask what it's called there (often their own name), "
                        "then call this again with that name")
    return mine[0]


def _is_open(now: str, name: str) -> bool:
    """now: who the open chat says it's with. Your own chat can also just say "You"."""
    return _same(now, name) or bool(_MINE.fullmatch(name) and ME.fullmatch(now))


def pick(app: Messenger, person: str, found: list[Row]) -> Row:
    """The one chat meant by `person`: exactly that name, else the only one with those words in it."""
    hits = [r for r in found if _same(r.name, person)] or _with_words(person, found)
    if not hits:
        raise ToolError(f"I can't find a chat called “{person}” in {app.name}")
    if len(hits) > 1:
        several = list(dict.fromkeys(r.name for r in hits))
        if len(several) == 1:
            raise ToolError(f"{app.name} lists “{several[0]}” {len(hits)} times and I can't tell them apart. "
                            "Ask the user to open the right chat and say \"reply …\"")
        raise ToolError(f"several chats match “{person}”: {', '.join(several[:8])}. Ask the user which one, "
                        "then call this again with that full name")
    return hits[0]


def _chat_open(app: Messenger, win: winapi.Window) -> str:
    """Who the open chat is with. "" when that isn't clear."""
    boxes = uia.message_boxes(tools.read_through(win))
    return tools._open_chat(app.name, win._replace(title=winapi.title(win.hwnd)), boxes[0]) if len(boxes) == 1 else ""


def _search(app: Messenger, win: winapi.Window) -> uia.Box:
    def look() -> uia.Box | None:
        return search_box(tools.read_through(win), app.search)

    box = look() if app.keys else _until(look, 15)
    for _ in range(5 if app.keys else 0):  # an app that's still starting misses the first press
        if box:
            break
        tools.type_text(win, "", app.keys)
        box = _until(look, 3)
    if not box:  # an app that was still starting may show its login only now
        tools.your_window_first(win, "wrote nothing")
        box = _until(look, 3)
    if not box:
        raise ToolError(f"I can't find the search box in {app.name}. If it's asking you to log in, do that first, "
                        "then ask again")
    return box


def open_chat(app: Messenger, person: str) -> tuple[winapi.Window, str, bool]:
    """Search `person` in the app and open that chat: (its window, the name it's listed under, it's surely the one you mean).
    Presses no Enter anywhere, so nothing can be sent on the way."""
    person = " ".join(tools._typable(person).split())
    if not re.search(r"\w", person):
        raise ToolError("who is it for?")
    me = bool(ME.fullmatch(person))
    person = "You" if me else person
    with driving.hands(f"finding {person} in {app.name}"):
        win = _window(app)
        tools.your_window_first(win, "wrote nothing")
        box = _search(app, win)
        tools.bring_to_front(win)
        if not tools.put_cursor(win, box, lambda hwnd: search_box(hwnd, app.search)):
            raise ToolError(f"I couldn't put the cursor in {app.name}'s search box, so I typed nothing")
        if box.text:  # what was searched before. Not Ctrl+A: WhatsApp took that for a plain "a" (#180)
            tools.type_text(win, "", ("end",))
            for _ in box.text:
                driving.check("typed nothing")
                winapi.press("backspace")
        tools.type_text(win, person)
        with timing.part("looking"):
            time.sleep(0.7)  # until then the list still shows every chat
        last: list[str] = []

        def settled() -> list[Row]:
            nonlocal last
            now = rows(tools.read_through(win), box)
            before, last = last, [r.name for r in now]
            return now if last == before else []

        found = _until(settled, 5, SETTLE) or []
        row = _mine(app, found) if me else pick(app, person, found)
        driving.point(row.rect, f"opening the chat with “{row.name[:40]}”")
        tools._still_in_front(win, "opened no chat")

        def opened() -> bool:
            return _is_open(_chat_open(app, win), row.name)

        # each press is asked for only when the one before opened nothing; the last one gets longer
        if any(_until(opened, 1.5) for _ in presses(row)) or _until(opened, 2.5):
            alone = me or len(_with_words(person, found)) == 1 and _called(person, row.name)
            return win._replace(title=winapi.title(win.hwnd)), row.name, alone  # it can show the chat's name now
        raise ToolError(f"I couldn't make sure that “{row.name}” is the open chat in {app.name}, so I wrote nothing. "
                        "Ask the user to open it and say \"reply …\"")


from . import discord, signal, spotify, teams, telegram, whatsapp  # noqa: E402, F401  (last: they use the above)

APPS = {m.name: m for m in (whatsapp.APP, telegram.APP, teams.APP, discord.APP, signal.APP)}


# ---- "send at once" for one person in one app ------------------------------------------

_APP = rf"(?P<app>{'|'.join(APPS)})"
AT_ONCE = re.compile(rf"(?:always )?send (?:my )?messages to (?P<to>.+?) (?:on|in) {_APP} (?:at once|right away|without asking)(?: from now on)?", re.I)
ASK_AGAIN = re.compile(rf"(?:always )?ask (?:me )?before (?:you send )?(?:my )?messages to (?P<to>.+?)(?: (?:on|in) {_APP})?(?: again)?", re.I)
# What a group's name for its box, or the line under its name, says. shortcut: English, or a list of people; so you also say
# yourself that it's one person when you switch this on
_GROUP = re.compile(r"\bgroup\b|\b\d+ (?:members|participants|subscribers)\b|\S, .+, \S|\S, you$", re.I)


def asks_at_once(text: str) -> tuple[bool, str, str] | None:
    """(on, who, app) when you switch "send at once" on or off for someone. app "" = in every app."""
    on, off = AT_ONCE.fullmatch(text), ASK_AGAIN.fullmatch(text)
    m = on or off
    app = next((a for a in APPS if a.lower() == (m["app"] or "").lower()), "") if m else ""
    return (bool(on), m["to"].strip(" \"“”"), app) if m else None


def without(cfg: dict, to: str, app: str = "") -> list[dict]:
    """The people who get your messages at once, but not this one any more."""
    return [p for p in tools.at_once(cfg) if not (_same(p["to"], to) and app in ("", p["app"]))]


def _is_group(win: winapi.Window) -> bool:
    boxes = uia.message_boxes(tools.read_through(win))
    return len(boxes) != 1 or any(_GROUP.search(said) for said in (boxes[0].name, *uia.above(tools.read_through(win), boxes[0])))


def on_the_list(cfg: dict, a: dict) -> bool:
    return tools.may_send_yours(cfg) and any(p["app"] == a["app"] and _same(p["to"], a["to"]) for p in tools.at_once(cfg))


def goes_at_once(cfg: dict, a: dict) -> bool:
    """Whether you switched "send at once" on for exactly this chat. a: prepared, so "to" is the name the app shows.
    Not when it looks like a group, or something is in its box already."""
    return bool(a["alone"] and a["to"] and not a["draft"] and on_the_list(cfg, a) and not _is_group(a["win"]))


# ---- the skill -----------------------------------------------------------------------

def _prepare(a: dict) -> dict:
    """Finds the chat before asking, so you approve the real name and not just what was heard."""
    text = tools.sendable(a["text"])
    win, name, alone = open_chat(APPS[a.get("app") or "WhatsApp"], a["to"])
    return {**tools.prepare_reply({"text": text, "chat": name}, win), "alone": alone}


@tools.tool("Message a person or group by name in a messenger ('open WhatsApp, go to Mom and type I'll be late'). "
            "Opens the app and finds the chat itself, and asks the user.",
            {"to": {"type": "string", "description": "Name of the person or group; 'me' for the user's own chat"},
             "text": {"type": "string", "description": "Exact message"},
             "app": {"type": "string", "enum": list(APPS)}}, ["to", "text"],
            describe=tools.reply_line, risk="sensitive", prepare=_prepare)
def message_contact(to: str, text: str, app: str = "WhatsApp", chat: str = "", win: winapi.Window | None = None,
                    draft: str = "", alone: bool = False) -> str:
    """alone: this is the name you said, and no other chat matched it (core.py: then your own words are the OK)."""
    return tools.reply_here(text, chat, True, win, app, to, draft)


# ---- files -----------------------------------------------------------------------------

BIGGEST = 2_000_000_000  # bytes; WhatsApp takes no bigger document
# These show in the chat as a picture or a video, without their name
_NAMELESS = {*filework.PICTURES, ".mp4", ".mov", ".3gp", ".mkv", ".avi", ".webm"}


def _size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


def _stamp(path: Path) -> tuple[int, int]:
    """Changes when the file does."""
    now = path.stat()
    return now.st_size, now.st_mtime_ns


def _prepare_file(a: dict) -> dict:
    """Finds the file and the chat before asking, so you approve the real ones."""
    path = filework.find(a["file"])
    size = path.stat().st_size
    if not size or size > BIGGEST:
        raise ToolError(f"{path.name} is {'empty' if not size else 'over 2 GB, too big for WhatsApp'}")
    win, name, _ = open_chat(APPS["WhatsApp"], a["to"])
    return {"to": name, "file": str(path), "size": _size(size), "win": win, "stamp": _stamp(path)}


def _send_buttons(win: winapi.Window) -> list[uia.Control]:
    # shortcut: English WhatsApp only; elsewhere the file waits in WhatsApp and you press send
    return [c for c in uia.controls([tools.read_through(win)], "send") if c.kind == "Button" and uia.same_name(c.name) == "send"]


@tools.tool("Send a file from this PC to a person or group on WhatsApp ('send report.pdf to Sam', 'send it to me'). "
            "Finds the file and the chat itself, and asks the user.",
            {"to": {"type": "string", "description": "Name of the person or group; 'me' for the user's own chat"},
             "file": {"type": "string", "description": "File name or full path"}}, ["to", "file"],
            describe=lambda a: f"sending the file {Path(a.get('file', '')).name}{' (' + a['size'] + ')' if a.get('size') else ''} "
                               f"to “{a.get('to', '')}” in WhatsApp",
            risk="sensitive", prepare=_prepare_file)
def send_file(to: str, file: str, size: str = "", win: winapi.Window | None = None, stamp: tuple[int, int] | None = None) -> str:
    path, app, nothing = Path(file), APPS["WhatsApp"], "sent nothing"
    with driving.hands(f"sending {path.name} in {app.name}"):
        tools.bring_to_front(win, nothing)
        box = tools._message_box(win)
        if not _is_open(_chat_open(app, win), to):
            raise ToolError(f"another chat is open now, so I {nothing}")
        if box.text:
            raise ToolError(f"there is unsent text in that chat's message box, so I {nothing}. Ask the user to send or delete it")
        if _send_buttons(win):  # the one that shows up next must be this file's own
            raise ToolError(f"{app.name} is already about to send something else, so I {nothing}. Ask the user to look")
        if not path.is_file():
            raise ToolError(f"{path.name} isn't there any more, so I {nothing}")
        if stamp and _stamp(path) != stamp:
            raise ToolError(f"{path.name} was changed after the user said yes to it, so I {nothing}. Call this again to ask about the new one")
        if not tools._cursor_in_message_box(win, box):
            raise ToolError(f"I couldn't put the cursor in the message box, so I {nothing}")
        with tools._borrowed_clipboard():
            winapi.copy_file(str(path))
            tools._still_in_front(win, nothing)
            if winapi.modifier_held():
                raise ToolError(f"a Ctrl, Shift, Alt or Windows key is being held down, so I {nothing}")
            winapi.press("ctrl", "v")
            send = _until(lambda: _send_buttons(win), 10)
        if not send or len(send) > 1:
            raise ToolError(f"I handed {path.name} to {app.name}, but can't find its Send button, so I didn't send it. The user can "
                            "look there and press Send, or Esc")
        driving.check("put the file there but didn't send it")
        tools.press_button(win, send[0])
        # from here on it may be sent, so no more "I sent nothing"
        if not any(uia.message_boxes(tools.read_through(win)) and not _send_buttons(win) for _ in timing.looks(10, STEP)):
            raise ToolError("I pressed Send, but the file is still waiting there, so it probably wasn't sent. "
                            "Ask the user to look; don't send it again")
        seen = path.suffix.lower() in _NAMELESS or any(
            path.name in uia.read(tools.read_through(win)) for _ in timing.looks(5, SETTLE))
        verify.later(lambda: seen or None)
        driving.go_back(win)
    return f"Sent {path.name} to {to} in {app.name}."
