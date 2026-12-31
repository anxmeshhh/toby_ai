"""The tabs of your own browser: go to a site that's open already, instead of opening it again.

The tabs are the browser's own, so this also works when the page in it is asleep (see uia.shares_page).
"""

from __future__ import annotations

import logging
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
