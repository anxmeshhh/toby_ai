"""Continue where you left off: the apps, folders, files, browser tabs and music you had open, also after a restart.

    "continue where I left off"     → what's missing is opened, every window goes back to its place

Off until you ask for it the first time: from then on Toby looks every few minutes which windows are open, and keeps
that in leftoff.json on this PC. A sitting ends when you're away for an hour or Toby stops. Of its last half hour the
moment with the most windows counts, because at the end of a day you close them one by one.

Opening and placing is done by setups.py. A file only comes back in the app it was in, and only a document. A browser
brings its own tabs back. A terminal opens empty: no command ever runs again by itself.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import time
from pathlib import Path

from . import config, rewind, setups, tasks, tools, winapi

log = logging.getLogger("toby.leftoff")
FILE = config.HOME / "leftoff.json"  # {"now": [moments], "before": moment}
EVERY = 180  # seconds between two looks
KEEP = 10  # looks: half an hour
AWAY = 3600  # seconds without a key: then a new sitting starts
SHORT = 3  # looks; a shorter sitting (Toby was just restarted) doesn't count as one
SAY = re.compile(r"(?:(?:ok|okay|so|please|let'?s|let us),? )*(?:(?:continue|resume|go on|start|carry on|pick (?:it )?up) (?:from )?where (?:i|we) (?:left off|stopped)(?: yesterday| last time)?"
                 r"|(?:bring back|restore|reopen|open) (?:everything|what|all) (?:i|we) had open(?: yesterday| last time| before)?"
                 r"|(?:bring back|restore|reopen) (?:my )?(?:last|previous) session|jahan (?:chhoda|choda) tha(?: wahin se)?(?: shuru kar(?: do)?)?)")
FILES = {"winword.exe": (".docx", ".doc", ".rtf"), "excel.exe": (".xlsx", ".xls", ".csv"), "powerpnt.exe": (".pptx", ".ppt"),
         "notepad.exe": (".txt", ".md", ".log", ".csv"), "acrobat.exe": (".pdf",), "acrord32.exe": (".pdf",)}
_looked = 0.0
_fresh = True  # nothing was kept yet since Toby started


def _data() -> dict:
    data = config._read_json(FILE, {})
    return {"now": data.get("now") or [], "before": data.get("before") or {}}


def _best(moments: list[dict]) -> dict:
    return max(reversed(moments), key=lambda m: len(m["windows"]), default={})


def _close(data: dict) -> dict:
    """The sitting is over."""
    return {"now": [], "before": _best(data["now"]) if len(data["now"]) >= SHORT else data["before"]}


# ---- looking ----------------------------------------------------------------------------------

def _file(exe: str, title: str) -> str:
    """The document this window shows, from Windows' own list of recent files. "" if I can't tell."""
    kinds = FILES.get(exe.lower())
    if not kinds:
        return ""
    name = re.sub(r" (?:[-–—]|\[).*$", "", title.lstrip("*● ")).strip()
    recent = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent"
    if not name or re.search(r'[\\/:*?"<>|]', name):
        return ""
    for file in [name, *(name + k for k in kinds)]:
        link = recent / f"{file}.lnk"
        if link.is_file() and (target := winapi.link_target(link)) and Path(target).suffix.lower() in kinds:
            return target
    return ""


def moment(cfg: dict) -> dict:
    from .apps import spotify

    windows = []
    for w in setups._look():
        if rewind._keep(w["exe"], w["title"], cfg) is None:  # a private window, a password manager, or an app you left out
            continue
        try:
            w["state"], w["rect"] = winapi.layout(w.pop("hwnd"))
        except OSError:
            continue
        if w["exe"].lower() in setups.BROWSERS:
            w.update(title="", tabs=True)
        elif file := _file(w["exe"], w["title"]):
            w["file"] = file
        windows.append(w)
    player = spotify.window()
    return {"at": time.time(), "windows": windows, "music": bool(player and spotify.playing(player))}


def tick(cfg: dict) -> None:
    """Every few seconds, on the thread that looks ahead (ahead.py). Never in private mode."""
    global _looked, _fresh
    now = time.time()
    if not cfg.get("left_off") or now - _looked < EVERY or winapi.idle_seconds() > EVERY:
        return
    gone, _looked = now - _looked > AWAY, now
    data = _data()
    if _fresh or gone:
        data, _fresh = _close(data), False
    data["now"] = [*data["now"], moment(cfg)][-KEEP:]
    config.write_file(FILE, json.dumps(data, ensure_ascii=False))


def switch(cfg: dict, on: bool) -> None:
    """The caller saves the settings."""
    cfg["left_off"] = on
    if not on:
        FILE.unlink(missing_ok=True)


# ---- going on ------------------------------------------------------------------------------------

def last() -> dict:
    """What was open at the end of the last sitting."""
    data = _data()
    return (_close(data) if _fresh or time.time() - _looked > AWAY else data)["before"]


def when(at: float) -> str:
    day, today = dt.date.fromtimestamp(at), dt.date.today()
    name = "today" if day == today else "yesterday" if day == today - dt.timedelta(days=1) else f"{day:%A} {day.day} {day:%b}"
    return f"{name} at {dt.datetime.fromtimestamp(at):%H:%M}"


def restore() -> str:
    before = last()
    if not before.get("windows"):
        raise tools.ToolError("there is no earlier time I kept yet")
    gone = [Path(w["file"]).name for w in before["windows"] if w.get("file") and not Path(w["file"]).is_file()]
    windows = [w for w in before["windows"] if Path(w.get("file") or "").name not in gone or not w.get("file")]
    said = setups.bring_back({"name": f"where you left off {when(before['at'])}", "windows": windows})
    return said + (f". {', '.join(gone)} isn't there any more" if gone else "")


def run(cfg: dict, run_tool) -> str:
    """"Continue where I left off". Returns what to say."""
    from . import work

    if not cfg.get("left_off"):
        if tasks.from_afar():  # keeping what is open starts with your yes at the PC
            return "I haven't kept that so far. Say it once at the PC, and from then on I will."
        switch(cfg, True)
        config.save(cfg)
        return ("I haven't kept that so far. From now on I remember which apps, folders and files are open, only on this PC, so next time it works. "
                "\"Left off\" in the settings turns it off.")
    before = last()
    if not before.get("windows"):
        return "I have nothing from an earlier time yet. Ask me again after a break or tomorrow."
    result = run_tool("window_setup", {"action": "continue"})
    if result.startswith("error"):
        return f"I couldn't do that: {result.removeprefix('error: ')}."
    said = [result[:1].upper() + result[1:] + "."]
    if before.get("music") and work._music(run_tool):
        said.append("Your music plays.")
    project = max((s[-1] for s in work._all().values() if s), key=lambda s: s.get("started") or 0, default={})
    if project.get("next") and abs((project.get("ended") or 0) - before["at"]) < 86400:
        said.append(f"You wanted to go on with this: {project['next']}.")
    return " ".join(said)


def understand(t: str) -> bool:
    return bool(SAY.fullmatch(t.replace("’", "'")))
