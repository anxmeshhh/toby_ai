"""Web pages in your own browser.

Brave, Chrome, Edge and Vivaldi show Toby their tabs and buttons, but not the page, unless they were started with SWITCH.
Asking a running one like a screen reader does changes nothing (measured with Brave 159), so without the switch Toby
says that it can't see the page, and never reads out the browser's own buttons as if they were the page.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import winreg
from pathlib import Path

from . import config, winapi

log = logging.getLogger("toby.browser")

SWITCH = "--force-renderer-accessibility"
KEPT = config.HOME / "shortcuts.json"  # your shortcuts as they were before Toby added SWITCH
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


# ---- "Read web pages" in /settings: your own shortcuts start the browser with SWITCH ----------

def _shortcuts() -> list[Path]:
    """Your own: on the desktop, in the Start menu and on the taskbar. Not the ones for everyone on this PC."""
    from . import tools

    roaming = Path(os.environ["APPDATA"]) / "Microsoft"
    desktop = tools.known_folder("desktop")
    return [*(desktop.glob("*.lnk") if desktop else []), *(roaming / "Windows/Start Menu/Programs").rglob("*.lnk"),
            *(roaming / "Internet Explorer/Quick Launch").rglob("*.lnk")]


def _link(path: Path):
    """(the shortcut, the part of it that loads and saves)."""
    import comtypes
    from comtypes.client import CreateObject
    from comtypes.persist import IPersistFile
    from comtypes.shelllink import IShellLinkW, ShellLink

    comtypes.CoInitialize()
    link = CreateObject(ShellLink, interface=IShellLinkW)
    file = link.QueryInterface(IPersistFile)
    file.Load(str(path), 2)  # 2 = to read and write
    return link, file


def _set_switch(path: Path, on: bool) -> None:
    link, file = _link(path)
    words = [w for w in link.GetArguments(8192).split(" ") if w != SWITCH]
    link.SetArguments(" ".join([SWITCH, *words] if on else words).strip())
    file.Save(str(path), True)


def _kept() -> dict[str, dict]:
    try:
        return json.loads(KEPT.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _keep(kept: dict[str, dict]) -> None:
    config.ensure_home()
    KEPT.write_text(json.dumps(kept), "utf-8")


def _print(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def turn_on() -> str:
    """Your own shortcuts of the browser that opens your links start it with SWITCH from now on. Returns what to say."""
    exe = default()
    if not exe:
        return "I can only do this for Brave, Chrome, Edge or Vivaldi, and your links open in something else."
    name, kept, ready = CHROMIUM[exe.name.lower()], _kept(), 0
    for path in _shortcuts():
        try:
            link, _ = _link(path)
            if os.path.normcase(os.path.expandvars(link.GetPath(0))) != os.path.normcase(exe):
                continue
            if SWITCH not in link.GetArguments(8192).split(" "):  # else it's done, or you put it there yourself
                kept[str(path)] = {"before": base64.b64encode(path.read_bytes()).decode(), "after": ""}
                _keep(kept)  # first the copy, then the change
                _set_switch(path, True)
                kept[str(path)]["after"] = _print(path)
                _keep(kept)
            ready += 1
        except Exception:  # COMError isn't an OSError: a broken or locked shortcut
            log.warning("couldn't change the shortcut %s", path.name, exc_info=True)
    if not ready:
        return f"I found no {name} shortcut of your own to change, so it only works when I start {name} myself."
    return f"Done. Close all {name} windows once and open it from your own shortcut; I won't close it for you."


def turn_off() -> str:
    """Put your shortcuts back as they were. Returns what to say."""
    kept, stuck = _kept(), {}
    for where, was in kept.items():
        path = Path(where)
        try:
            if not path.exists():
                continue  # you removed it
            if _print(path) == was["after"]:
                path.write_bytes(base64.b64decode(was["before"]))
            else:  # you changed it since: only the switch goes
                _set_switch(path, False)
        except Exception:
            log.warning("couldn't put the shortcut %s back", path.name, exc_info=True)
            stuck[where] = was
    _keep(stuck)
    if stuck:
        return f"I couldn't put {len(stuck)} of your shortcuts back: {', '.join(Path(p).stem for p in stuck)}. Turn it on and off to try again."
    return "Your shortcuts are as they were. It counts from the next time the browser starts."
