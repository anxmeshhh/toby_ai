"""A job with several steps on a web page, in your own browser, where you're signed in.

    web_page(action="open", target="shop.example")      a new tab, and the later steps go on in that one

Every step: go to the job's tab in your next pause, look whether the page needs you (a login, a code, a CAPTCHA, a card
number), do one thing by the page's own names, look again, and put your window back. The AI gets what the page shows
then: that is text from others (trust.py), never an instruction. Nothing is clicked by guess: a name that isn't there, or
is there twice, is an answer to the AI, not a click somewhere.
"""

from __future__ import annotations

import contextlib
import re
import time
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from . import browser, buttons, carry, claims, driving, filework, private, reading, tasks, timing, tools, uia, winapi
from .tools import ToolError

OPENS, LOADS = 15, 10  # seconds for a new tab to show up, and for a page to stand still
STILL = 6  # looks without any change: then the step changed nothing
START, NAMES = 1200, 25  # of the page, for the AI after each step


class Page(NamedTuple):
    """Where a step works, and on what. Only _prepare() makes one: the AI can't pass it."""
    win: winapi.Window
    tab: tuple
    ours: bool = False  # Toby opened this tab, so he may go somewhere else in it
    site: str = ""
    name: str = ""  # of the button, link or box, as the page calls it
    about: tuple = ("", "")  # what the page's maker calls it inside, and one of uia.KINDS
    has: str = ""  # where the link goes, or what's in the box now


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


def _page() -> Page:
    """Where this job goes on: its own page, else the one you're looking at, else the one the last job left open."""
    if page := held():
        return page
    with contextlib.suppress(ToolError):
        win = tools.current_window()
        if reading.is_browser(win) and (tab := uia.chosen(uia.tabs(win.hwnd))):
            return Page(win, tab.id)
    for page, owner in reversed(_at.values()):
        win = winapi.window(page.win.hwnd)
        if win and not (owner and owner.active) and any(t.id == page.tab for t in uia.tabs(win.hwnd)):
            return page._replace(win=win)
    raise ToolError("no page is open in this job. Open one first")


def claim(action: str) -> set[str]:
    """For claims.py: the browser window this job works in, or the turn to open a new tab."""
    with contextlib.suppress(Exception):
        page = held() if action == "open" else _page()
        if page:
            return {f"window {page.win.hwnd}"}
    return {claims.NEW_TAB}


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
        tab = uia.chosen(uia.tabs(page.win.hwnd))
        if tab and tab.id != page.tab:
            raise ToolError(f"another tab is showing now, so I {done}")


def _look(page: Page, before: tuple | None, known: set[tuple], did: str, loads: bool = True) -> str:
    """After a step: the page as it is now, for the AI. A new tab that came with it is where the job goes on."""
    changed = _settle(page.win.hwnd, before, loads)
    tab = uia.chosen(uia.tabs(page.win.hwnd))
    if tab and known and tab.id not in known:
        page = page._replace(tab=tab.id, ours=True)
    elif tab and tab.id != page.tab:  # it closed, or you went to another one: what's on yours is none of the AI's business
        raise ToolError(f"{did} But then another tab was showing, so I can't say what came of it. Don't do it again; ask the user to look")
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


# ---- something on the page -----------------------------------------------------------------------

def _find(hwnd: int, name: str, boxes: bool) -> uia.Control:
    """The one thing on the page with this name."""
    what = "box" if boxes else "button or link"
    found = uia.matching(name, uia.on_page(hwnd, uia.same_name(name), boxes)) if uia.same_name(name) else []
    if len({c.kind == "Hyperlink" and uia.value_of(c) or c.id for c in found}) > 1:  # two links to one place are the same
        names = "; ".join(dict.fromkeys(c.name[:60] for c in found[:10]))
        raise ToolError(f"{tools.ON_A_PAGE}{len(found)} fit “{name}”: {names}. Give the whole name, or ask the user which one")
    if not found:
        names = "; ".join(list(dict.fromkeys(c.name[:50] for c in uia.on_page(hwnd, boxes=boxes)))[:NAMES])
        raise ToolError(f"{tools.ON_A_PAGE}I see no {what} “{name}”. There is: {names or 'none that I can see'}")
    return found[0]


def _again(win: winapi.Window, page: Page, boxes: bool, done: str) -> uia.Control:
    """The same thing right before the step, scrolled into view. You said yes to that one, not to one like it."""
    control = _find(win.hwnd, page.name, boxes)
    if control.name != page.name or (control.inner, control.kind) != page.about or not boxes and uia.value_of(control) != page.has:
        raise ToolError(f"{tools.ON_A_PAGE}“{page.name[:60]}” isn't there any more, so I {done}")
    uia.bring_up(control)
    return _find(win.hwnd, page.name, boxes)  # it's at another place now


def _fill(page: Page, text: str, enter: bool) -> str:
    done = "filled in nothing"

    def act(win: winapi.Window) -> str:
        control = _again(win, page, True, done)
        driving.check(done)
        box = uia.cursor() if uia.focus(control) else None
        if not box or box.password or box.locked or uia.same_name(box.name) != uia.same_name(page.name):
            raise ToolError(f"I couldn't put the cursor in “{page.name[:60]}”, so I {done}")
        there = bool(text) and tools._words_only(box.text or "") == tools._words_only(text)
        if box.text and not there:
            if box.text.strip() != page.has:
                raise ToolError(f"what's in “{page.name[:60]}” changed meanwhile, so I {done}")
            tools._in_front_again(win, done)
            winapi.press("ctrl", "a")  # only what's in this box
            winapi.press("backspace")
        seen = True if there and not enter else tools.type_text(win, "" if there else text, ("enter",) if enter else ())
        unsure = " I can't see whether it arrived." if seen is None and not enter else ""
        return f"Filled in “{page.name[:60]}”{' and pressed Enter' if enter else ''}.{unsure}"

    return _step(page, "filling in a web page", done, act, loads=enter)


def _leads_on(page: Page) -> bool:
    return bool(re.match(r"https?://", page.has, re.I))


def _click(page: Page) -> str:
    done = "pressed nothing"

    def act(win: winapi.Window) -> str:
        control = _again(win, page, False, done)
        driving.check(done)
        if winapi.front() not in winapi.family(win.hwnd):
            raise ToolError(f"another window came to the front, so I {done}")
        tools.press_button(win, control)
        return f"Clicked “{page.name[:60]}”."

    return _step(page, "clicking on a web page", done, act, loads=_leads_on(page))


COMING = {".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload"}  # a file that isn't all there yet
BEGINS, ARRIVES = 20, 180  # seconds for a download to begin, and to be done


def _files(folder: Path) -> dict[str, tuple[int, int]]:
    found = {}
    for path in folder.iterdir():
        with contextlib.suppress(OSError):  # renamed right now
            if path.is_file():
                found[path.name] = path.stat().st_size, path.stat().st_mtime_ns
    return found


def _download(page: Page) -> str:
    """shortcut: only the usual Downloads folder. A browser that saves elsewhere, or asks where, gets an honest "I see no file"."""
    folder = tools.known_folder("downloads")
    if not folder or not folder.is_dir():
        raise ToolError("I can't find your Downloads folder, so I pressed nothing")
    before = _files(folder)
    said = _click(page)
    done, last, begun = "pressed it, and stopped waiting for the file", {}, False
    end = time.monotonic() + BEGINS
    while time.monotonic() < end:  # the keyboard is free meanwhile
        driving.check(done, hold=False)
        new = {name: was for name, was in _files(folder).items() if was != before.get(name)}
        coming = [name for name in new if Path(name).suffix.lower() in COMING]
        if new and not begun:
            begun, end = True, end - BEGINS + ARRIVES
        ready = [name for name, was in new.items() if was[0] and last.get(name) == was and name not in coming]
        if ready and not coming:
            path = folder / max(ready, key=lambda name: new[name][1])
            carry.offer("picture" if path.suffix.lower() in filework.PICTURES else "file", str(path), "", f"{tools._app_name(page.win)}: {page.site}")
            return f"Downloaded {path.name} ({max(1, new[path.name][0] // 1024)} KB). It's here: {path}\nIt was not opened."
        last = new
        time.sleep(0.5)
    if begun:
        return f"The download began, but isn't done after {ARRIVES // 60} minutes. It goes on in the browser, into {folder}"
    raise ToolError(f"I clicked “{page.name[:60]}”, but no new file came into {folder}. The browser may ask where to save it, or show it as a page. "
                    f"Don't click it again. {said}")


def _scroll(page: Page, to: str) -> str:
    to = to.lower().strip() or "down"
    if to not in ("down", "up", "top", "bottom"):
        raise ToolError("I scroll down, up, to the top or to the bottom")

    def act(win: winapi.Window) -> str:
        if not uia.scroll(win.hwnd, to):
            raise ToolError("this page doesn't let me scroll it. read_window gives all of its text anyway")
        return f"Scrolled {'to the ' * (to in ('top', 'bottom'))}{to}."

    return _step(page, "scrolling a web page", "scrolled nothing", act)


def _back(page: Page) -> str:
    done = "didn't go back"

    def act(win: winapi.Window) -> str:
        tools._in_front_again(win, done)
        if winapi.modifier_held():
            raise ToolError(f"a Ctrl, Shift, Alt or Windows key is being held down, so I {done}")
        with private.out("a page for your browser"):
            winapi.press("browser_back")
        return "Went back a page."

    return _step(page, "going back a page", done, act)


# ---- the skill -----------------------------------------------------------------------------------

def _prepare(a: dict) -> dict:
    """Find it on the page before the question, so that says exactly what and where."""
    if a["action"] == "open":
        return {**a, "page": None}
    page, name = _page(), a.get("target", "")
    if a["action"] in ("scroll", "back"):
        return {**a, "page": page}
    with reading.opened(page.win, page.tab) as win:
        if not uia.shares_page(win.hwnd):
            raise ToolError(f"I can't see the page in {tools._app_name(win)}, so I did nothing")
        page = page._replace(win=win, site=_site(win.hwnd))
        boxes = a["action"] == "fill"
        if boxes and uia.CARD.search(name):
            raise ToolError(YOURS)
        control = _find(win.hwnd, name, boxes)
        if boxes and uia.CARD.search(control.name):
            raise ToolError(YOURS)
        page = page._replace(name=control.name, about=(control.inner, control.kind), has=uia.value_of(control))
    return {**a, "page": page}


YOURS = "cards and bank details are for the user to fill in, never for me. Ask them to do that part"


def _risk(a: dict) -> str:
    """page: only from _prepare(). Before that, this is about the words of the AI."""
    page, action = a.get("page"), a.get("action")
    name = page.name if isinstance(page, Page) else a.get("target", "")
    if action in ("open", "scroll", "back"):
        return "read"
    if action != "fill":  # a link only shows another page, unless its name says that it does more
        # shortcut: a link's words are often names, so only the English ones for buying, deleting ... and other alphabets ask
        if isinstance(page, Page) and _leads_on(page):
            final = buttons.FINAL.search(name) or not re.search("[a-z]", name, re.I)
            return "sensitive" if final else "read" if action == "click" else "write"
        return buttons.risk(name, *(page.about if isinstance(page, Page) else ()))
    return "sensitive" if a.get("press_enter") and not tools.SEARCH_BOX.search(name) else "write"  # Enter in a form sends it


def _describe(a: dict) -> str:
    page, action, name = a.get("page"), a.get("action"), a.get("target", "")
    if action == "open":
        return f"opening {name or 'a web page'}"
    if action in ("scroll", "back"):
        return "scrolling the web page" if action == "scroll" else "going back a page"
    where = ""
    if isinstance(page, Page):
        name, where = page.name, f" on “{reading.title(page.win)[:80]}”" + (f" ({page.site})" if page.site else "")
    if action != "fill":
        unsure = _risk(a) == "sensitive" and not buttons.FINAL.search(name)
        return (f"{'clicking' if action == 'click' else 'downloading'} “{name}”{where}"
                + " (I can't tell for sure what that button does)" * unsure)
    text = a.get("text", "")
    old = f", instead of “{page.has[:60]}”" if isinstance(page, Page) and page.has else ""
    return (f"putting “{text if len(text) <= 200 else text[:200] + '…'}” into “{name}”{old}{where}"
            + " and pressing Enter" * bool(a.get("press_enter")))


@tools.tool("Work on a web page in the user's own browser, in one tab, step by step. Each step returns what the page shows then. "
            "Only to do something on it; to look something up use web_answer.",
            {"action": tools._str("What to do", enum=["open", "fill", "click", "download", "scroll", "back"]),
             "target": tools._str("open: address, site or open tab. fill, click, download: the box, button or link, as the page names it. "
                                  "scroll: down, up, top or bottom"),
             "text": tools._str("fill: what goes in the box"), "press_enter": {"type": "boolean"}},
            ["action"], confirm=_risk, describe=_describe, risk="read", prepare=_prepare)
def web_page(action: str, target: str = "", text: str = "", press_enter: bool = False, page: Page | None = None) -> str:
    if not target.strip() and action not in ("scroll", "back"):
        raise ToolError("which page?" if action == "open" else "which one? Give its name on the page")
    if action == "open":
        return _open(target)
    if not isinstance(page, Page):
        page = _prepare({"action": action, "target": target})["page"]
    if action == "scroll":
        return _scroll(page, target)
    if action == "back":
        return _back(page)
    if action in ("click", "download"):
        return _click(page) if action == "click" else _download(page)
    return _fill(page, tools._typable(text), press_enter)
