"""Save my setup: remember which windows are open and where, and bring them back.

    "save this as study mode"          → saved
    "study mode"                       → opens what's missing, puts every window back
    "what setups do I have"            → listed (also on the Skills page)
    "rename study mode to exam mode", "delete the study setup"

Kept in setups.json on this PC only. For each window: its app, title, size, place, and
the folder an Explorer window shows. What an app has open inside it (browser tabs, a
Word document) isn't saved: Toby can't read that, and says so.
"""

from __future__ import annotations

import json
import re
import time
from functools import partial
from pathlib import Path

from . import buddy, config, tasks, tools, winapi

SETUPS_FILE = config.HOME / "setups.json"
WAIT = 20  # seconds for the apps Toby opened to show their window
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}
STORE_FRAME = "applicationframehost.exe"  # shows the windows of apps like Calculator and Settings
HOSTS = {"python.exe", "pythonw.exe", "java.exe", "javaw.exe"}  # they run a program I can't name

_NAME = r"(?P<name>.+?)"
SAVE = re.compile(rf"(?:save|remember) (?:this|these|my|the)(?: current)? (?:setup|set-up|layout|windows|window layout) as {_NAME}"
                  rf"|(?:save|remember) (?:this|it) as (?P<mode>.+? (?:mode|setup))")
LIST = re.compile(r"(?:what|which) setups (?:do i have|are there|have i saved)|(?:show |list )?(?:me )?(?:my )?(?:saved )?setups")
RENAME = re.compile(rf"rename (?:the |my )?{_NAME} to (?P<new>.+)")
DELETE = re.compile(rf"(?:delete|remove) (?:the |my )?{_NAME}")
RESTORE = re.compile(rf"(?:open|start|load|restore|bring back|switch to|go to|use) (?:the |my )?{_NAME}")


# ---- the saved setups --------------------------------------------------------------------

def saved() -> dict[str, dict]:
    """{key: {"name", "windows": [{exe, path, title, folder, state, rect}]}}"""
    return {k: v for k, v in config.cached_json(SETUPS_FILE).items()
            if isinstance(v, dict) and isinstance(v.get("windows"), list)}


def _key(name: str) -> str:
    """"My Study Mode" and "the study setup" are the same one."""
    name = re.sub(r"^(?:my|the) ", "", " ".join(name.lower().split()).strip(" .!?\"'"))
    return re.sub(r" (?:mode|setup)$", "", name)


def put(values: dict[str, dict | None]) -> None:
    now = {**saved(), **values}
    config.write_file(SETUPS_FILE, json.dumps({k: v for k, v in now.items() if v}, indent=1, ensure_ascii=False))


def _change(new: dict[str, dict | None]) -> None:
    """Save (or with None, remove) these setups, and leave a way back."""
    data = saved()
    old = {key: data.get(key) for key in new}
    put(new)
    buddy.can_undo(partial(put, old))


def _find(name: str) -> tuple[str, dict]:
    data = saved()
    if _key(name) not in data:
        have = ", ".join(s["name"] for s in data.values())
        raise tools.ToolError(f"there is no setup called '{name}'" + (f"; there is {have}" if have else " yet"))
    return _key(name), data[_key(name)]


def rename(name: str, new: str) -> str:
    key, setup = _find(name)
    if not _key(new):
        raise tools.ToolError("the setup needs a name")
    if _key(new) != key and _key(new) in saved():
        raise tools.ToolError(f"there already is a setup called '{new}'")
    _change({key: None, _key(new): {**setup, "name": new.strip()}})
    return f"{setup['name']} is now called {new.strip()}"


def delete(name: str) -> str:
    key, setup = _find(name)
    _change({key: None})
    return f"deleted the setup {setup['name']}"


# ---- save and restore --------------------------------------------------------------------

def app_name(exe: str) -> str:
    """"Code.exe" as "Vs Code"."""
    known = next((name for name, process in tools.PROCESS_NAMES.items() if process.lower() == exe.lower()), "")
    return known.title() or exe.removesuffix(".exe")


def _label(window: dict) -> str:
    """What you'd call that app."""
    if window["folder"]:
        return Path(window["folder"]).name or window["title"]
    exe = window["exe"].lower()
    if exe == STORE_FRAME:
        return window["title"].split(" - ")[-1].strip()
    return app_name(window["exe"])


def _look() -> list[dict]:
    """The windows open now, front to back."""
    folders = winapi.explorer_folders()
    return [{"hwnd": w.hwnd, "exe": w.exe, "path": w.path, "title": w.title,
             "folder": _folder(folders.get(w.hwnd, []), w.title) if w.exe.lower() == "explorer.exe" else ""}
            for w in winapi.app_windows()]


def _folder(tabs: list[str], title: str) -> str:
    """The folder an Explorer window shows: of its tabs, the one named in the title."""
    return next((f for f in tabs if Path(f).name and title.startswith(Path(f).name)), tabs[0] if tabs else "")


def save(name: str) -> str:
    if not _key(name):
        raise tools.ToolError("the setup needs a name")
    windows, skipped = [], []
    for w in _look():
        try:
            state, rect = winapi.layout(w.pop("hwnd"))
        except OSError:
            skipped.append(_label(w))
            continue
        if w["exe"].lower() in BROWSERS:
            w["title"] = ""  # a page's title is private, and no help in finding the window again
        windows.append({**w, "state": state, "rect": rect})
    if not windows:
        raise tools.ToolError("there are no open windows to save")
    _change({_key(name): {"name": name.strip(), "windows": windows}})
    out = f"saved {name.strip()}: {_count(windows)} ({_names(windows)})"
    if skipped:
        out += f". Windows wouldn't let me read {', '.join(skipped)}"
    if any(w["exe"].lower() in BROWSERS for w in windows):
        out += ". I can't read browser tabs, so those aren't saved"
    return out


def _count(windows: list) -> str:
    return f"{len(windows)} window{'s' * (len(windows) != 1)}"


def _names(windows: list[dict]) -> str:
    return ", ".join(dict.fromkeys(_label(w) for w in windows))


def _pair(wanted: list[dict], found: list[dict], fresh: bool = False) -> list[tuple[dict, dict | None]]:
    """Each wanted window with the open one it is, if any: same title first, then just the same app. Not when it shows a file
    (leftoff.py): another file in the same app isn't it, unless the window is fresh."""
    pairs, left = {}, list(found)
    for same_title in (True, False):
        for i, want in enumerate(wanted):
            for have in left if i not in pairs else []:
                app = want["exe"].lower() == have["exe"].lower() and want["folder"].lower() == have["folder"].lower()
                loose = want["exe"].lower() != STORE_FRAME or _label(want) == _label(have)
                loose = loose and (fresh or not want.get("file"))
                if app and (want["title"] == have["title"] if same_title else loose):
                    pairs[i] = have
                    left.remove(have)
                    break
    return [(want, pairs.get(i)) for i, want in enumerate(wanted)]


def _open(window: dict) -> bool:
    exe, path = window["exe"].lower(), Path(window["path"] or "?")
    try:
        if window["folder"]:
            special = window["folder"].startswith("::")  # This PC, Home
            if not special and not Path(window["folder"]).is_dir():
                return False
            tools.os.startfile(("shell:" if special else "") + window["folder"])
        elif window.get("file"):
            tools.os.startfile(window["file"])
        elif exe in HOSTS or exe == "explorer.exe":
            return False
        elif path.suffix.lower() == ".exe" and path.is_file() and exe != STORE_FRAME \
                and "windowsapps" not in str(path).lower():  # Store apps only start by name
            if window.get("tabs") and exe != "firefox.exe":  # it brings its own tabs back; Firefox knows this only as a setting
                tools.os.startfile(str(path), "open", "--restore-last-session")
            else:
                tools.os.startfile(str(path))
        else:
            app = tools.find_app(_label(window), min_score=85)
            if not app:
                return False
            tools.launch(app[1], app[2])
    except OSError:
        return False
    return True


def _move_back(moves: list) -> None:
    lost = 0
    for hwnd, where in moves:
        try:
            winapi.put_back(hwnd, where)
        except OSError:  # closed since
            lost += 1
    if lost:
        raise tools.ToolError(f"{lost} of the {len(moves)} windows couldn't be moved back")


def restore(name: str) -> str:
    return bring_back(_find(name)[1])


def bring_back(setup: dict) -> str:
    found = _look()
    known = {w["hwnd"] for w in found}
    placed, stuck, moves = [], [], []

    def place(want: dict, hwnd: int, undo: bool) -> None:
        try:
            before = winapi.placement(hwnd)
            winapi.arrange(hwnd, want["state"], want["rect"])
        except OSError:  # it runs as admin, isn't responding, or just closed
            stuck.append(want)
            return
        placed.append(want)
        if undo:
            moves.append((hwnd, before))

    missing = []
    for want, have in _pair(setup["windows"], found):
        if have:
            place(want, have["hwnd"], True)
        else:
            missing.append(want)
    failed = [w for w in missing if not _open(w)]
    opened = [w for w in missing if w not in failed]

    # shortcut: an app that shows a splash screen first gets that placed instead of its real window;
    # wait for the window to settle if that turns out to matter
    waiting, task, end = list(opened), tasks.current(), time.time() + WAIT
    while waiting and time.time() < end and not (task and task.cancelled.is_set()):
        time.sleep(0.5)
        fresh = [w for w in _look() if w["hwnd"] not in known]
        still = []
        for want, have in _pair(waiting, fresh, True):
            if have:
                known.add(have["hwnd"])
                place(want, have["hwnd"], False)
            else:
                still.append(want)
        waiting = still

    if moves:
        buddy.can_undo(lambda: _move_back(moves))
    out = f"{setup['name']}: {_count(placed)} in place"
    if opened:
        out += f", opened {_names(opened)}"
    for windows, why in ((failed, "I couldn't open"), (stuck, "Windows wouldn't let me move"),
                         (waiting, "I couldn't find a new window to place for")):
        if windows:
            out += f". {why} {_names(windows)}"
    return out


def describe(setup: dict) -> str:
    return _names(setup["windows"])


def names() -> str:
    return "; ".join(f"{s['name']} ({describe(s)})" for s in saved().values()) or "no setups saved yet"


def run(action: str, name: str = "", new_name: str = "") -> str:
    if action == "list":
        return names()
    if action == "continue":
        from . import leftoff

        return leftoff.restore()
    if action == "rename":
        return rename(name, new_name)
    return {"save": save, "restore": restore, "delete": delete}[action](name)


# ---- "study mode", without the AI -----------------------------------------------------------

def understand(t: str) -> dict | None:
    """The window_setup arguments for a request (normalized text), or None if it's about something else."""
    if LIST.fullmatch(t):
        return {"action": "list"}
    m = SAVE.fullmatch(t)
    if m:
        return {"action": "save", "name": m["name"] or m["mode"]}
    have = saved()
    if _key(t) in have:
        return {"action": "restore", "name": t}
    for pattern, action in ((RENAME, "rename"), (DELETE, "delete"), (RESTORE, "restore")):
        m = pattern.fullmatch(t)
        # "open spotify" is the app, even with a setup of that name: that needs "open spotify mode"
        if m and _key(m["name"]) in have and (action == "rename" or re.search(r" (?:mode|setup)$", m["name"])):
            return {"action": action, "name": m["name"], **({"new_name": m["new"]} if action == "rename" else {})}
    return None
