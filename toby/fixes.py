"""He sees that this PC is short of something and offers to fix it: "Chrome uses 4.2 GB, shall I close it?"

Off until you turn it on in /settings. Everything is measured on this PC and nothing goes to the AI. One offer at a time,
each kind of trouble once a day, and "no" ends them all for today. Nothing happens before your yes.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from functools import partial

import psutil

from . import buddy, tools, winapi

log = logging.getLogger("toby.fixes")

KIND = "fix"
FULL_MEMORY, LOW_BATTERY = 90, 20  # percent. The HUD's cards use the same numbers (hud.alerts)
LITTLE_SPACE = 5e9  # bytes left on Windows' own disk
BIG = 1.5 * 2**30  # an app or a recycle bin with less doesn't help enough
DIM = 40  # percent of the screen's brightness
AGAIN = 10 * 60  # seconds until he looks closer at the same trouble again: that takes a second or more
WAIT = 10  # seconds an app gets to close before he says that it's still open
_closer: dict[str, float] = {}  # trouble: when he looked closer at it
_done = lambda: None  # noqa: E731  what the tests wait for


def look(cfg: dict) -> None:
    if buddy.is_busy() or buddy.current() or buddy.question_open() or not buddy.may_offer(KIND):
        return
    for name, (is_so, offer) in TROUBLES.items():
        if buddy.did_today(f"fix {name}") or time.monotonic() - _closer.get(name, -AGAIN) < AGAIN or not is_so():
            continue
        _closer[name] = time.monotonic()
        found = offer(cfg)
        if found:
            text, button = found
            if buddy.notify(text, KIND, button=button and (button[0], partial(_start, button[1])),
                            by_word=bool(button) and button[1].func is not _empty):
                buddy.once_today(f"fix {name}")
            return


def _start(fix) -> str:
    """Your yes. It runs next to the screen's thread, and says how it went."""
    def run() -> None:
        try:
            said = fix()
        except (tools.ToolError, OSError) as exc:
            log.warning("a fix didn't work: %s", exc)
            said = f"That didn't work: {exc}"
        buddy.notify(said, "fixed", asked=True)
        _done()

    threading.Thread(target=run, daemon=True, name="toby-fix").start()
    return "Okay, I'm on it."


# ---- an app that uses a lot of memory ----------------------------------------------------

def _memory(cfg: dict) -> tuple | None:
    """What to say, and the button with what it does. None: there's nothing that helps."""
    if tools.permission("close_app", cfg) == "off":
        return None
    front = winapi.front_window()
    yours = {w.exe.lower() for w in winapi.windows()} - tools.NEVER_CLOSE - {front.exe.lower() if front else ""}
    exe, used = max(((n, b) for n, b in tools.memory_by_app().items() if n.lower() in yours), key=lambda app: app[1], default=("", 0))
    if used < BIG:
        return None
    name = next((n for n, e in tools.PROCESS_NAMES.items() if e.lower() == exe.lower()), exe.lower().removesuffix(".exe")).capitalize()
    return (f"Memory is almost full, and {name} uses {used / 2**30:.1f} GB. Shall I close it? It can still ask you to save.",
            (f"Close {name}", partial(_close, exe, name)))


def _close(exe: str, name: str) -> str:
    tools.ask_to_close(exe)
    end = time.monotonic() + WAIT
    while still := any(w.exe.lower() == exe.lower() for w in winapi.windows()):
        if time.monotonic() > end:
            break
        time.sleep(0.5)
    buddy.record(f"asked {name} to close" if still else f"closed {name}", tool="close_app", allowed="you")
    if still:
        return f"I asked {name} to close, but it's still open. Maybe it asks you something, like saving."
    return f"{name} is closed. Memory is at {psutil.virtual_memory().percent:.0f}% now."


# ---- a full disk -------------------------------------------------------------------------

def _drive() -> str:
    return os.environ.get("SystemDrive", "C:") + "\\"


def _disk(cfg: dict) -> tuple:
    drive = _drive()
    left = f"Only {psutil.disk_usage(drive).free / 1e9:.1f} GB is left on {drive[:2]}"
    size, files = was = winapi.recycle_bin(drive)
    if size >= BIG:
        return (f"{left}, and the recycle bin holds {size / 1e9:.1f} GB ({files} things). Shall I empty it? They're gone for good then.",
                ("Empty it", partial(_empty, drive, was)))
    return f"{left}. Shall I open Windows' page that shows what you can clear?", ("Open it", partial(_open_storage))


def _empty(drive: str, was: tuple[int, int]) -> str:
    if winapi.recycle_bin(drive) != was:
        return "The recycle bin has changed since I asked, so I left it alone."
    winapi.empty_recycle_bin(drive)
    buddy.record("emptied the recycle bin", allowed="you")
    return f"The recycle bin is empty. {psutil.disk_usage(drive).free / 1e9:.1f} GB is free now."


def _open_storage() -> str:
    tools.launch("uri", "ms-settings:storagesense")
    return "I opened it. Nothing is deleted yet: you choose there."


# ---- a battery that runs low -------------------------------------------------------------

def _battery_low() -> bool:
    battery = psutil.sensors_battery()
    return bool(battery) and not battery.power_plugged and battery.percent <= LOW_BATTERY


def _battery(cfg: dict) -> tuple:
    says = f"The battery is at {psutil.sensors_battery().percent:.0f}%."
    now = brightness()
    if now is None or now <= DIM:
        return f"{says} Plug in soon.", None
    return f"{says} Shall I dim the screen, so it lasts longer?", ("Dim it", partial(_dim, now))


def _dim(before: int) -> str:
    set_brightness(DIM)
    if brightness() != DIM:
        raise tools.ToolError("the screen didn't get darker")
    buddy.record("dimmed the screen", partial(_brighten, before), allowed="you")
    return "The screen is darker now. \"Undo that\" makes it bright again. Plug in when you can."


def _brighten(before: int) -> None:
    if brightness() != DIM:
        raise tools.ToolError("the brightness was changed again since, so I left it")
    set_brightness(before)


def brightness() -> int | None:
    """Of a laptop's own screen, in percent. None: Windows can't tell, as for most screens on a desk."""
    said = _powershell("(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness).CurrentBrightness")
    return int(said) if said.isdecimal() else None


def set_brightness(percent: int) -> None:
    _powershell("Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods | "
                f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=[uint32]0; Brightness=[byte]{percent}}}")


def _powershell(command: str) -> str:
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=20, creationflags=tools.NO_WINDOW)
    except subprocess.TimeoutExpired:
        return ""
    return done.stdout.decode("utf-8", "replace").strip()


# name: (is it so now? cheap, looked at every minute; what to offer)
TROUBLES = {"battery": (_battery_low, _battery),
            "memory": (lambda: psutil.virtual_memory().percent >= FULL_MEMORY, _memory),
            "disk": (lambda: psutil.disk_usage(_drive()).free < LITTLE_SPACE, _disk)}
