"""The tabs of your own browser: go to a site that's open already, instead of opening it again.

The tabs are the browser's own, so this also works when the page in it is asleep (see uia.shares_page).
"""

from __future__ import annotations

import contextlib
import logging
import re
from urllib.parse import urlsplit

from . import driving, timing, uia, winapi

log = logging.getLogger("toby.browser")


def _names(link: str) -> set[str]:
    """What the titles of this site call it. Empty for a page inside a site: any other tab would be the wrong one."""
    from . import tools

    names = {name for name, site in tools.SITES.items() if site.rstrip("/") == link.rstrip("/")}
    at = urlsplit(link)
    host = at.netloc.lower().removeprefix("www.").split(".")
    if not names and at.path in ("", "/") and not at.query and len(host) == 2:  # "mail.example.com" isn't called "mail"
        names = {host[0]}
    return names | {f"{maker} {name}" for name in names for maker in ("google", "microsoft")}  # "Google Docs"


def go_to_tab(link: str) -> str:
    """If this site is open in a tab, go there. Returns the tab's title; "" when there is none, or it didn't work."""
    from . import focus, setups

    names = _names(link)
    if not names:
        return ""
    for win in winapi.app_windows():
        if win.exe.lower() not in setups.BROWSERS:
            continue
        for tab in uia.tabs(win.hwnd):
            if not names & set(focus.title_parts(tab.name)):
                continue
            driving.check("didn't go to the tab", hold=False)
            try:
                uia.press(tab)
            except Exception:  # COMError: it was just closed
                log.info("couldn't go to a tab", exc_info=True)
                return ""
            for _ in timing.looks(1, 0.1):  # the window's title follows the tab
                if names & set(focus.title_parts(winapi.title(win.hwnd))):
                    return tab.name if winapi.focus(win.hwnd) else ""
            return ""
    return ""


def find_tab(name: str, windows: list[winapi.Window]) -> tuple[winapi.Window, uia.Control] | None:
    """The tab with these words in its title, in these browser windows. Several that fit: a ToolError asks which.
    shortcut: a tab that is scrolled out of the row, or in a minimized window, isn't seen."""
    from . import tools

    words = re.findall(r"\w+", name.lower())
    found = [(win, tab) for win in windows for tab in uia.tabs(win.hwnd)
             if words and set(words) <= set(re.findall(r"\w+", tab.name.lower()))]
    if len(found) > 1:
        titles = "; ".join(f"“{tab.name[:60]}”" for _, tab in found[:8])
        raise tools.ToolError(f"{tools.ON_A_PAGE}{len(found)} tabs fit “{name}”: {titles}. Ask the user which one")
    return found[0] if found else None


def _row(hwnd: int, tab_id: tuple) -> tuple[uia.Control | None, uia.Control | None]:
    """(this tab, the tab that's showing now)"""
    row = uia.tabs(hwnd)
    return next((t for t in row if t.id == tab_id), None), uia.chosen(row)


@contextlib.contextmanager
def on_tab(win: winapi.Window, tab_id: tuple, done: str):
    """Show this tab inside the block, from your next pause on, and the one you had there after it. Gives the window with
    the title it has then."""
    from .tools import ToolError

    with driving.hands("looking at another tab"):
        tab, before = _row(win.hwnd, tab_id)
        if tab and before and before.id == tab_id:
            yield winapi.window(win.hwnd) or win
            return
        driving.wait_for_pause(done)
        driving.check(done)
        if not tab:
            raise ToolError(f"that tab was just closed, so I {done}")
        try:
            uia.press(tab)
        except Exception as exc:  # COMError: it was just closed
            raise ToolError(f"I couldn't go to that tab, so I {done}") from exc
        try:
            for _ in timing.looks(2, 0.1):
                if (now := _row(win.hwnd, tab_id)[1]) and now.id == tab_id:
                    break
            else:
                raise ToolError(f"the browser didn't go to that tab, so I {done}")
            yield winapi.window(win.hwnd) or win
        finally:
            old, now = _row(win.hwnd, before.id if before else ())
            if old and now and now.id == tab_id:  # not when you went to another one yourself
                with contextlib.suppress(Exception):
                    uia.press(old)
