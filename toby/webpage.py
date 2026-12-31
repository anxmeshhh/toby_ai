"""A job with several steps on a web page, in your own browser, where you're signed in.

    web_page(action="open", target="shop.example")      a new tab, and the later steps go on in that one

Every step: go to the job's tab in your next pause, look whether the page needs you (a login, a code, a CAPTCHA, a card
number), do one thing by the page's own names, look again, and put your window back. The AI gets what the page shows
then: that is text from others (trust.py), never an instruction. Nothing is clicked by guess: a name that isn't there, or
is there twice, is an answer to the AI, not a click somewhere.
"""

from __future__ import annotations

import re
import time
from typing import NamedTuple
from urllib.parse import urlsplit

from . import browser, claims, driving, private, reading, tasks, timing, tools, uia, winapi
from .tools import ToolError

OPENS, LOADS = 15, 10  # seconds for a new tab to show up, and for a page to stand still
STILL = 6  # looks without any change: then the step changed nothing
START, NAMES = 1200, 25  # of the page, for the AI after each step


class Page(NamedTuple):
    """Where a step works, and on what. Only _prepare() makes one: the AI can't pass it."""
    win: winapi.Window
    tab: tuple
    ours: bool = False  # Toby opened this tab, so he may go somewhere else in it


_at: dict[int, tuple[Page, tasks.Task | None]] = {}  # number of the task (0: none) → its page


def reset() -> None:
    """For the tests: as if Toby just started."""
    _at.clear()


def _remember(page: Page) -> None:
    task = tasks.current()
    number = task.id if task else 0
    _at.pop(number, None)
    _at[number] = page, task
    while len(_at) > 20:
        del _at[next(iter(_at))]


def held() -> Page | None:
    """The page this job works on, if it's still open."""
    task = tasks.current()
    page = _at.get(task.id if task else 0, (None,))[0]
    win = winapi.window(page.win.hwnd) if page else None
    if win and reading.is_browser(win) and any(t.id == page.tab for t in uia.tabs(win.hwnd)):
        return page._replace(win=win)
    return None


def claim() -> set[str]:
    """For claims.py: the browser window this job works in, or the turn to open a new tab."""
    page = held()
    return {f"window {page.win.hwnd}"} if page else {claims.NEW_TAB}


# ---- one step ------------------------------------------------------------------------------------

def _state(hwnd: int) -> tuple[str, str, str]:
    return uia.address(hwnd), winapi.title(hwnd), uia.whole(hwnd) or uia.read(hwnd)


def _settle(hwnd: int, before: tuple | None, loads: bool = False) -> bool:
    """Wait until the page stands still. Returns whether it's another one than before. loads: another page must come."""
    last, still = None, 0
    for _ in timing.looks(LOADS, 0.3):
        now = _state(hwnd)
        still = still + 1 if now == last else 0
        if still and now != before and uia.shares_page(hwnd) or still >= STILL and not loads:
            break
        last = now
    return last != before


def _yours_first(page: Page, done: str) -> winapi.Window:
    """The page in front, after you did what only you should do. That may have led to another page, so its title counts anew."""
    asked: set[str] = set()
    while True:
        win = winapi.window(page.win.hwnd)
        if not win:
            raise ToolError(f"that browser window was closed, so I {done}")
        if reading.closed(win):
            raise ToolError(reading.CLOSED)
        tools.bring_to_front(win, done)
        why = uia.needs_you(win.hwnd)
        if not why or why in asked:  # you said "go on" and it's still there: then it's no reason to ask again
            return win
        asked.add(why)
        driving.your_turn(f"{tools._app_name(win)}: {why}", done)


def _look(page: Page, before: tuple | None, known: set[tuple], did: str, loads: bool = True) -> str:
    """After a step: the page as it is now, for the AI. A new tab that came with it is where the job goes on."""
    changed = _settle(page.win.hwnd, before, loads)
    tab = uia.chosen(uia.tabs(page.win.hwnd))
    if tab and known and tab.id not in known:
        page = page._replace(tab=tab.id, ours=True)
    _remember(page)
    win = _yours_first(page, f"stopped there. {did}")
    text = " ".join((uia.whole(win.hwnd) or uia.read(win.hwnd)).split()) if uia.shares_page(win.hwnd) else ""
    lines = [f"{did} {tools.ON_A_PAGE}{reading.title(win)[:100]}, {_site(win.hwnd) or 'no address'}"]
    for what, boxes in (("Boxes", True), ("Buttons and links", False)):
        names = list(dict.fromkeys(c.name[:50] for c in uia.on_page(win.hwnd, boxes=boxes)))
        if names:
            lines.append(f"{what}: {'; '.join(names[:NAMES])}{f' (and {len(names) - NAMES} more)' * (len(names) > NAMES)}")
    lines.append(f"It starts: {text[:START]}{'…' * (len(text) > START)}" if text else "The browser doesn't show me what's on it")
    if not changed:
        lines.append("(nothing changed that I can see)")
    return "\n".join(lines)


def _step(page: Page, what: str, done: str, act, loads: bool = False) -> str:
    """One step in the job's tab. act(win) does it and says what it did."""
    with driving.hands(what):
        with browser.on_tab(page.win, page.tab, done):
            win = _yours_first(page, done)
            before, known = _state(win.hwnd), {t.id for t in uia.tabs(win.hwnd)}
            did = act(win)
            said = _look(page, before, known, did, loads)
        driving.go_back(page.win)
    return said


def _site(hwnd: int) -> str:
    return urlsplit(uia.address(hwnd)).netloc


# ---- open ----------------------------------------------------------------------------------------

def _link(target: str) -> str:
    """The address of a site or link; "" for other words: those may be the title of an open tab."""
    target = target.strip()
    link = tools._site(target) or (target if re.match(r"https?://", target, re.I) else "")
    if not link and re.fullmatch(r"(?:[\w-]+\.)+[a-z]{2,}(?:[/:?#]\S*)?", target, re.I):
        link = f"https://{target}"
    if not link and re.match(r"[\w-]+:", target):
        raise ToolError("I only open web pages: addresses with http or https")
    return link


def _open(target: str) -> str:
    link, page, done = _link(target), held(), "opened nothing"
    if not link:
        hit = browser.find_tab(target, reading.browsers())
        if not hit:
            raise ToolError(f"“{target}” is no address and no open tab. Use open_web to search for it, or give the address")
        page = Page(hit[0], hit[1].id)
        with driving.hands("going to a tab"):
            driving.wait_for_pause(done)
            driving.check(done)
            uia.press(hit[1])
            said = _look(page, None, set(), "I went to its tab.")
            driving.go_back(page.win)
        return said
    if page and page.ours:
        return _step(page, "opening a web page", done, lambda win: _go_to(win, link), loads=True)
    with driving.hands("opening a web page"):
        driving.wait_for_pause(done)
        driving.check(done)
        page = _new_tab(link)
        said = _look(page, None, set(), "Opened it.")
        driving.go_back(page.win)
    return said


def _new_tab(link: str) -> Page:
    """Open it like open_web does, and find out which tab it is."""
    def windows() -> list[winapi.Window]:  # a closed one too: _yours_first() says so
        return [w for w in winapi.app_windows() if reading.is_browser(w)]

    known = {w.hwnd: {t.id for t in uia.tabs(w.hwnd)} for w in windows()}
    there = tools._browse(link) != tools.OPENED.format(link)
    for _ in timing.looks(OPENS, 0.3):
        for win in windows():
            tab = uia.chosen(uia.tabs(win.hwnd))
            new = win.hwnd not in known or known[win.hwnd] and tab and tab.id not in known[win.hwnd]
            if tab and (new or there and win.hwnd == winapi.front()):
                return Page(win, tab.id, ours=not there)
        driving.check("opened it, and did nothing on it")
    raise ToolError(f"I opened {link}, but I can't see which tab it's in, so I can't go on there. The user can")


def _go_to(win: winapi.Window, link: str) -> str:
    """Another address in the same tab, the way you'd do it: Ctrl+L, paste, look, Enter."""
    done = "opened nothing"

    def bar() -> str:
        """What's in the address bar, when that's where the cursor is."""
        box = uia.cursor()
        if not box or box.password or box.locked or uia.in_page(win.hwnd, box.rect):
            raise ToolError(f"I couldn't get to the address bar of {tools._app_name(win)}, so I {done}")
        return box.text or ""

    with tools._borrowed_clipboard("opening a web page"):
        tools._in_front_again(win, done)
        if winapi.modifier_held():
            raise ToolError(f"a Ctrl, Shift, Alt or Windows key is being held down, so I {done}")
        winapi.press("ctrl", "l")
        time.sleep(0.2)
        bar()
        winapi.set_clipboard(link)
        tools._in_front_again(win, done)
        winapi.press("ctrl", "v")
        for _ in timing.looks(1.5, 0.1):
            if _bare(bar()) == _bare(link):
                break
        else:  # the browser added or left out something: Enter could go somewhere else
            raise ToolError(f"the address didn't arrive the way it should, so I {done}")
        driving.check(done)
        tools._still_in_front(win, done)
        with private.out("a page for your browser"):
            winapi.press("enter")
    return "Opened it in the same tab."


def _bare(link: str) -> str:
    return re.sub(r"^https?://", "", link.strip(), flags=re.I).rstrip("/")


# ---- the skill -----------------------------------------------------------------------------------

def _risk(a: dict) -> str:
    return "read"


def _describe(a: dict) -> str:
    return f"opening {a.get('target') or 'a web page'}"


@tools.tool("Work on a web page in the user's own browser, in one tab, step by step. Each step returns what the page shows then. "
            "Only to do something on it; to look something up use web_answer.",
            {"action": tools._str("What to do", enum=["open"]),
             "target": tools._str("open: address, site or open tab")},
            ["action"], confirm=_risk, describe=_describe, risk="read")
def web_page(action: str, target: str = "") -> str:
    if not target.strip():
        raise ToolError("which page?")
    return _open(target)
