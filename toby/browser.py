"""Web pages in your own browser.

Brave, Chrome, Edge and Vivaldi show Toby their tabs and buttons, but not the page, unless they were started with SWITCH.
Asking a running one like a screen reader does changes nothing (measured with Brave 159), so without the switch Toby
says that it can't see the page, and never reads out the browser's own buttons as if they were the page.
"""

from __future__ import annotations

import logging
import winreg
from pathlib import Path

from . import config, winapi

log = logging.getLogger("toby.browser")

SWITCH = "--force-renderer-accessibility"
CHROMIUM = {"brave.exe": "Brave", "chrome.exe": "Chrome", "msedge.exe": "Edge", "vivaldi.exe": "Vivaldi"}


def default() -> Path | None:
    """The program that opens your links, if it's one that knows SWITCH."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                                                      r"\UrlAssociations\https\UserChoice") as key:
            kind = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{kind}\shell\open\command") as key:
            command = winreg.QueryValueEx(key, "")[0].strip()
    except OSError:
        return None
    exe = Path(command[1:].split('"')[0] if command.startswith('"') else command.split(" ")[0])
    return exe if exe.name.lower() in CHROMIUM else None


def hidden_page(win: winapi.Window) -> str:
    """What to say when this browser doesn't share its page."""
    exe, mine = win.exe.lower(), default()
    name = CHROMIUM.get(exe, "this browser")
    said = f"{name} doesn't share its pages with me, so I can't see this one. Select the part you mean and ask me again"
    if not mine or mine.name.lower() != exe:
        return said
    if config.load().get("read_pages"):
        return (f"{said}. \"Read web pages\" is on, but {name} was started without it: "
                f"close all its windows once and open it from your own shortcut")
    return f"{said}, or turn on \"Read web pages\" in /settings"
