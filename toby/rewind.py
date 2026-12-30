"""Rewind: "what was I working on yesterday at 4?" Off until you turn it on.

    "turn on rewind" · "turn off rewind" · "wipe rewind" (also in /settings and on the HUD)
    "what PDF did I have open yesterday at 4?" · "what was I working on this morning?"
    "don't record WhatsApp" · "record WhatsApp again"

Learned from Windows Recall, which people didn't trust:
  - It keeps the app and the title of the window you're in, and when. Never a screenshot, never
    what you type, and Toby says REWIND ON for as long as it's recording.
  - Password managers and apps you name are left out, and so are private browser windows. Chrome
    doesn't show in its title that a window is private, and for Edge that isn't certain, so for
    every browser but Firefox only the app is kept, unless you turn on page names.
  - One file per day in ~/.toby/rewind, encrypted by Windows for your account (DPAPI). A copy of
    it is useless elsewhere; a program running as you could still open it.
  - Days are forgotten after a week, also when Rewind is off. "Wipe rewind" forgets all of it now.
  - It's never sent to the AI: questions are answered here, or not at all.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import functools
import json
import logging
import re
import threading
import time
import winreg
from ctypes import wintypes
from pathlib import Path

from . import config, private, setups, tools, winapi, wrap

log = logging.getLogger("toby.rewind")
FOLDER = config.HOME / "rewind"
KEEP_DAYS = 7
LOOK_EVERY = 5  # seconds
SAVE_EVERY = 60
AWAY = 300  # seconds without a key or the mouse: you're not working on it any more
# Never recorded: password managers, and Windows' own sign-in and lock screens. Matched at the start of the app's name.
SECRET = ("1password", "bitwarden", "keepass", "lastpass", "dashlane", "protonpass", "nordpass", "roboform", "enpass",
          "keeper", "passwordsafe", "icloudpasswords", "authy", "consent", "credentialui", "lockapp", "logonui")
PRIVATE = re.compile(r"inprivate|incognito|private browsing|\(private\)", re.I)
KEPT = ("the name of the app and window you're in, and when. No screenshots, nothing you type, and it stays on this "
        "PC, encrypted, for 7 days")

_lock = threading.RLock()
_day = ""  # the day in _entries
_entries: list[list] = []  # today: [start, end, exe, title], oldest first
_open = False  # the last entry is still going on
_looked = _saved = 0.0
_changed = False


# ---- the encrypted file of a day ---------------------------------------------------------------

class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


_crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.LocalFree.argtypes = [wintypes.LPVOID]
for _fn in (_crypt32.CryptProtectData, _crypt32.CryptUnprotectData):
    _fn.restype = wintypes.BOOL
    _fn.argtypes = [ctypes.POINTER(_Blob), *[wintypes.LPVOID] * 4, wintypes.DWORD, ctypes.POINTER(_Blob)]


def _dpapi(fn, data: bytes) -> bytes:
    raw, out = ctypes.create_string_buffer(data, len(data)), _Blob()
    given = _Blob(len(data), ctypes.cast(raw, ctypes.POINTER(ctypes.c_char)))
    if not fn(ctypes.byref(given), None, None, None, None, 1, ctypes.byref(out)):  # 1 = never show a window
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        _kernel32.LocalFree(out.data)


def _read(day: str) -> list[list]:
    try:
        return json.loads(_dpapi(_crypt32.CryptUnprotectData, (FOLDER / f"{day}.bin").read_bytes()))
    except (OSError, ValueError):  # nothing that day, or it can't be read any more
        return []


def _write(day: str, entries: list[list]) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    new = FOLDER / f"{day}.new"
    new.write_bytes(_dpapi(_crypt32.CryptProtectData, json.dumps(entries).encode()))
    new.replace(FOLDER / f"{day}.bin")


def _files() -> list[Path]:
    return sorted(FOLDER.glob("*.*")) if FOLDER.is_dir() else []


# ---- recording -------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _browsers() -> set[str]:
    """Every browser on this PC, also ones Toby has never heard of: they register with Windows."""
    found = set(setups.BROWSERS)
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Clients\StartMenuInternet") as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    command = winreg.QueryValue(key, winreg.EnumKey(key, i) + r"\shell\open\command")
                    found.add(Path(command.split('"')[1] if '"' in command else command).name.lower())
        except OSError:
            continue
    return found


def _plain(name: str) -> str:
    return re.sub(r"[\W_]", "", name.lower().removesuffix(".exe"))


def _excluded(exe: str, title: str, cfg: dict) -> bool:
    names = {_plain(exe), _plain(setups.app_name(exe))}
    if exe.lower() == setups.STORE_FRAME:  # the app inside it is only named in the title
        names.add(_plain(title.split(" - ")[-1]))
    left_out = {_plain(n) for name in cfg.get("rewind_exclude", []) for n in (name, tools.PROCESS_NAMES.get(name, ""))}
    # at the start: the Store's WhatsApp is WhatsApp.Root.exe
    return any(n.startswith((*SECRET, *(left_out - {""}))) for n in names)


def _keep(exe: str, title: str, cfg: dict) -> str | None:
    """The title to keep for this window ("" = only the app), or None to keep nothing."""
    if not exe or _excluded(exe, title, cfg):  # no name: it runs as admin, so Toby can't tell what it is
        return None
    if exe.lower() in _browsers():
        if PRIVATE.search(title):
            return None
        # a private Firefox window ends in "Mozilla Firefox Private Browsing", in any language with something extra
        if not cfg.get("rewind_pages") and not (exe.lower() == "firefox.exe" and title.endswith("Mozilla Firefox")):
            return ""
    return title.replace("\u200b", "").lstrip("●* ").strip()[:200]


def tick(cfg: dict) -> None:
    """The bar calls this every second. Looks at the window you're in, if Rewind is on."""
    global _day, _entries, _open, _looked, _changed
    now = time.time()
    if 0 <= now - _looked < LOOK_EVERY:
        return
    with _lock:
        _looked, today = now, dt.date.today().isoformat()
        if today != _day:
            flush()
            _day, _entries, _open = today, _read(today), False
            _forget_old()
        front = winapi.front_window() if cfg.get("rewind") and not private.on() else None
        title = _keep(front.exe, winapi.title_of(front.hwnd), cfg) if front else None
        if title is None or winapi.idle_seconds() > AWAY:
            _open = False
        else:
            last = _entries[-1] if _open else None
            if last and last[2:] == [front.exe, title] and now - last[1] < 6 * LOOK_EVERY:  # else the PC slept
                last[1] = now
            else:
                _entries.append([now, now, front.exe, title])
            _open = _changed = True
        if now - _saved > SAVE_EVERY:
            flush()


def flush() -> None:
    """Save what's new. Also called when Toby goes to sleep."""
    global _saved, _changed
    with _lock:
        if _changed and _day:
            _write(_day, _entries)
            _changed = False
        _saved = time.time()


def _forget_old() -> None:
    oldest = (dt.date.today() - dt.timedelta(days=KEEP_DAYS - 1)).isoformat()
    for path in _files():
        if path.stem < oldest:
            path.unlink(missing_ok=True)


def wipe() -> str:
    global _entries, _open, _changed
    with _lock:
        _entries, _open, _changed = [], False, False
        for path in _files():
            path.unlink(missing_ok=True)
    return "Wiped. I've forgotten everything Rewind had."


def _drop(cfg: dict) -> None:
    """Forget what was recorded of apps that are left out now."""
    global _entries, _open, _changed
    with _lock:
        flush()
        for path in _files():
            entries = _read(path.stem)
            left = [e for e in entries if not _excluded(e[2], e[3], cfg)]
            if len(left) != len(entries):
                _write(path.stem, left)
        _entries, _open = [e for e in _entries if not _excluded(e[2], e[3], cfg)], False


def turn(on: bool, cfg: dict) -> str:
    """Rewind on or off. Saves the settings."""
    cfg["rewind"] = on
    config.save(cfg)
    if on:
        return (f"Rewind is on. I keep {KEPT}. Password managers and private windows are left out. "
                "Say \"turn off rewind\" or \"wipe rewind\" any time.")
    return "Rewind is off. What I have is forgotten after 7 days; say \"wipe rewind\" to erase it now."


# ---- "what was I working on?" --------------------------------------------------------------------

ON = re.compile(r"(?:turn on|start|enable|resume) rewind|(?:turn )?rewind on")
OFF = re.compile(r"(?:turn off|stop|disable|pause) rewind|(?:turn )?rewind off")
WIPE = re.compile(r"(?:wipe|erase|clear|delete|forget|empty) (?:all (?:of )?)?(?:the |my )?rewind(?: history| data)?")
EXCLUDE = re.compile(r"(?:don'?t|do not|never|stop) record(?:ing)? (?P<a>.+?)(?: (?:in|with|for) rewind)?"
                     r"|(?:exclude|leave|keep) (?P<b>.+?) (?:from|out of) rewind")
INCLUDE = re.compile(r"record (?P<a>.+?) again|include (?P<b>.+?) in rewind")
ASK = re.compile(r"(?:what|which)(?: (?P<kind>[a-z ]+?))? (?:did i have (?:open|up)|was i (?:working on|doing|reading"
                 r"|looking at|editing|writing|using|in)|did i (?:work on|read|edit|use|look at))(?P<when>| .+)")
OFFICE = {"winword.exe": r"\.(docx?|odt|rtf)\b", "excel.exe": r"\.(xlsx?|csv|ods)\b", "powerpnt.exe": r"\.(pptx?|odp)\b"}
KINDS = {  # what you call it → (apps, a pattern in the title)
    "pdf": ({"acrobat.exe", "acrord32.exe", "foxitpdfreader.exe", "sumatrapdf.exe"}, r"\.pdf\b"),
    "document": ({"winword.exe"}, OFFICE["winword.exe"] + r"|\.(pdf|md|txt)\b"),
    "spreadsheet": ({"excel.exe"}, OFFICE["excel.exe"]),
    "presentation": ({"powerpnt.exe"}, OFFICE["powerpnt.exe"]),
    "folder": ({"explorer.exe"}, None),
    "website": (None, None),  # any browser
    "file": (set(OFFICE), r"\.[a-z][a-z0-9]{1,4}\b"),
    "app": ((), None),  # everything
}
SAME = {"doc": "document", "word document": "document", "word file": "document", "excel file": "spreadsheet",
        "excel sheet": "spreadsheet", "sheet": "spreadsheet", "slides": "presentation", "powerpoint": "presentation",
        "site": "website", "web page": "website", "page": "website", "webpage": "website", "tab": "website",
        "program": "app", "window": "app", "pdf file": "pdf", "project": "file", "code": "file", "": "app"}
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
PARTS = {"morning": (5, 12), "afternoon": (12, 17), "evening": (17, 24), "night": (19, 24)}


def handle(t: str, cfg: dict) -> str | None:
    """The answer to anything about Rewind (normalized text), or None if it's about something else."""
    t = t.replace("’", "'")
    if ON.fullmatch(t):
        return turn(True, cfg)
    if OFF.fullmatch(t):
        return turn(False, cfg)
    if WIPE.fullmatch(t):
        return wipe()
    m = EXCLUDE.fullmatch(t)
    if m and (cfg.get("rewind") or "rewind" in t):  # else "don't record this" is about something else
        name = m["a"] or m["b"]
        cfg["rewind_exclude"] = sorted({*cfg.get("rewind_exclude", []), name})
        config.save(cfg)
        _drop(cfg)
        return f"Okay, Rewind leaves out the app {name}, and I've forgotten what it had of that."
    m = INCLUDE.fullmatch(t)
    if m and (m["a"] or m["b"]) in cfg.get("rewind_exclude", []):
        name = m["a"] or m["b"]
        cfg["rewind_exclude"] = [n for n in cfg["rewind_exclude"] if n != name]
        config.save(cfg)
        return f"Okay, Rewind includes the app {name} again."
    m = ASK.fullmatch(t)
    if not m:
        return None
    kind = (m["kind"] or "").removesuffix("s") if m["kind"] != "slides" else "slides"
    kind, when = SAME.get(kind, kind), _when(m["when"], dt.datetime.now())
    return _answer(kind, *when, cfg) if kind in KINDS and when else None


def _when(text: str, now: dt.datetime) -> tuple[str, dt.datetime | None, dt.datetime | None] | None:
    """("Yesterday around 16:00", from, to) for "yesterday at 4". No times: the last thing you did.
    None if there's something in there that isn't a time."""
    left = f" {text.strip()} "

    def take(pattern: str):
        nonlocal left
        m = re.search(rf" (?:{pattern})(?= )", left)
        if m:
            left = left[:m.start()] + left[m.end():]
        return m

    ago = take(r"(\d+|an?|half an) (minute|hour)s? ago")
    if ago:
        n = {"a": 1, "an": 1, "half an": 0.5}.get(ago[1]) or float(ago[1])
        at = now - dt.timedelta(minutes=n * (60 if ago[2] == "hour" else 1))
        return None if left.strip() else _around(at, now)
    last_night = take("last night")
    day = take(rf"yesterday|today|(\d) days ago|(?:on |last )?({'|'.join(DAYS)})")
    part = take(rf"(?:this |in the |during the )?({'|'.join(PARTS)})")
    clock = take(r"(?:at |around |about |near )+(\d{1,2}(?:[:.]\d\d)? ?(?:am|pm|a\.m|p\.m|o'?clock)?)")
    vague = take("earlier|recently|just now|lately|last|before")
    if left.strip():
        return None
    back = 0 if not day else 1 if "yesterday" in day[0] else int(day[1]) if day[1] else \
        (now.weekday() - DAYS.index(day[2])) % 7 if day[2] else 0
    midnight = dt.datetime.combine(now.date() - dt.timedelta(days=back + bool(last_night)), dt.time())
    if clock:
        half = part[1] if part else ""
        time_ = wrap.clock(clock[1], evening=0 if half == "morning" else 12 if half or last_night else 8)
        if not time_:
            return None
        at = dt.datetime.combine(midnight, dt.time.fromisoformat(time_))
        if at > now and at.hour >= 12 and not re.search("pm|p.m|:", clock[1]):  # "at 9" said at noon
            at -= dt.timedelta(hours=12)
        return _around(at, now)
    if last_night:
        return "Last night", midnight + dt.timedelta(hours=18), midnight + dt.timedelta(hours=28)
    name = _day_name(midnight, now)
    if part:
        a, b = PARTS[part[1]]
        label = f"This {part[1]}" if name == "Today" else f"{name} {part[1]}"
        return label, midnight + dt.timedelta(hours=a), midnight + dt.timedelta(hours=b)
    if day:
        return name, midnight, midnight + dt.timedelta(days=1)
    return ("Most recently", None, None) if vague or not text.strip() else None


def _day_name(at: dt.datetime, now: dt.datetime) -> str:
    back = (now.date() - at.date()).days
    return {0: "Today", 1: "Yesterday"}.get(back, f"On {at:%A}")


def _around(at: dt.datetime, now: dt.datetime) -> tuple[str, dt.datetime, dt.datetime]:
    near = dt.timedelta(minutes=20)
    return f"{_day_name(at, now)} around {at:%H:%M}", at - near, at + near


def _all() -> list[list]:
    with _lock:
        past = [e for path in _files() if path.suffix == ".bin" and path.stem != _day for e in _read(path.stem)]
        return past + [list(e) for e in _entries]


def _fits(kind: str, exe: str, title: str) -> bool:
    apps, pattern = KINDS[kind]
    if kind == "website":
        return exe.lower() in _browsers()
    return apps == () or exe.lower() in apps or bool(pattern and re.search(pattern, title, re.I))


def _answer(kind: str, label: str, start: dt.datetime | None, end: dt.datetime | None, cfg: dict) -> str:
    entries = _all()
    if not entries:
        return "I don't have anything recorded." if cfg.get("rewind") else \
            f"I don't know: Rewind is off. If you say \"turn on rewind\", I'll keep {KEPT}."
    b = end.timestamp() if end else entries[-1][1]
    a = start.timestamp() if start else b - 2 * 3600
    seconds: dict[tuple[str, str], float] = {}
    for s, e, exe, title in entries:
        if e >= a and s <= b:
            seconds[exe, title] = seconds.get((exe, title), 0) + min(e, b) - max(s, a) + LOOK_EVERY
    if not seconds:
        return f"{label}: I have nothing from then."
    hits = {k: v for k, v in seconds.items() if _fits(kind, *k)}
    unnamed = any(exe.lower() in _browsers() and not title for exe, title in seconds)
    hint = " I don't keep page names from your browser, so it may have been in there." \
        if unnamed and kind not in ("app", "folder") else ""
    if not hits:
        return f"{label}: no {kind} that I can see.{hint}"
    best = sorted(hits, key=lambda k: -hits[k])[:4]
    names = [f"{title or setups.app_name(exe)} ({_length(hits[exe, title])})" for exe, title in best]
    return f"{label}: {', '.join(names)}.{hint if not any(title for _, title in best) else ''}"


def _length(seconds: float) -> str:
    return tools._dur(seconds) if seconds >= 60 else "a moment"
