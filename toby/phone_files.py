"""Files between your phone and this PC. door.py brings them over; here is what may come in and go out.

    phone → PC   into Downloads\\From your phone, with a safe name. Nothing opens it by itself, and what can run is refused
    PC → phone   "send me my resume": only a file you named in that very request, or one he just made for it. He always asks
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from . import buddy, carry, filework, memory, phones, tasks, tools, ways
from .tools import ToolError

log = logging.getLogger("toby.phone")
BIGGEST = 25_000_000  # bytes, both ways
FOLDER = "From your phone"
LONGEST_NAME = 100
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.I)  # Windows has other plans with these
# "send me my resume": the rest, like "send me a summary of …", is for the AI
ASK = re.compile(r"(?:please )?send (?:me (?:my |the )?(?P<a>[^,;]+?)(?: file)?(?: (?:on|to) (?:my|this) phone)?|(?:my |the )?(?P<b>[^,;]+?)(?: file)? to (?:my|this) phone)(?: please)?")
_SECRET = re.compile(r"(?<![^\W\d_])(?:pass(?:wor[dt]|code|phrase)s?|logins?|credentials?|secrets?|tokens?|api[\W_]*keys?|recovery"
                     r"|seed[\W_]*phrases?|2fa|backup[\W_]*codes?)(?![^\W\d_])", re.I)  # _ and digits don't count as letters
door = None  # door.Door, while it's open


def size(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


# ---- phone to PC ---------------------------------------------------------------------------------

def safe_name(name: object) -> str:
    """The name it gets here: one plain file name, and never a kind that could run."""
    kept = "".join(c for c in unicodedata.normalize("NFC", str(name)[:1000]).replace("\\", "/").rsplit("/", 1)[-1]
                   if unicodedata.category(c)[0] != "C" and c not in '<>:"|?*')  # C: also what turns "fdp.exe" around
    stem, dot, kind = " ".join(kept.split()).strip(". ").rpartition(".")
    if not dot or f".{kind.lower()}" not in tools.JUST_SHOWN:
        raise ToolError(f"I don't take {f'.{kind[:10]}' if dot else 'these'} files from a phone, only documents, pictures, sound, video and zip files.")
    stem = stem.strip(". ")[:LONGEST_NAME].strip(". ") or "file"
    return f"{'_' * bool(_RESERVED.fullmatch(stem))}{stem}.{kind}"


def save(name: str, data: bytes, phone: str) -> Path:
    """name: from safe_name(). Never over a file that is there."""
    if data[:2] == b"MZ":
        raise ToolError(f"{name} is a program with another name, so I didn't keep it.")
    folder = tools.known_folder("downloads") / FOLDER
    path = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stem, dot, kind = name.rpartition(".")
        for n in range(1, 1000):
            path = folder / f"{stem}{f' ({n})' * (n > 1)}.{kind}"
            try:
                with open(path, "xb") as file:
                    file.write(data)
                break
            except FileExistsError:
                path = None
        if not path:
            raise OSError("no free name")
    except OSError as exc:
        if path:
            path.unlink(missing_ok=True)
        log.warning("couldn't save a file from a phone: %s", type(exc).__name__)
        raise ToolError("I couldn't save that file. Is the disk full?") from None
    try:  # like a download: Word and others open it without its macros
        with open(f"{path}:Zone.Identifier", "w") as mark:
            mark.write("[ZoneTransfer]\nZoneId=3\n")
    except OSError:
        pass  # a disk that can't keep that
    buddy.record(f"saving {path.name} from {phone}", ways.file(path, None), allowed="you")
    return path


# ---- PC to phone ---------------------------------------------------------------------------------

def for_secrets(file: str) -> bool:
    """Whether it looks like passwords or keys, by its name or kind: then only a yes at the PC counts (door.at_pc)."""
    name = Path(file).name
    return bool(carry._KEY_FILE.fullmatch(name) or _SECRET.search(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)))  # "myPasswords.txt"


def _yours(path: Path, task: tasks.Task) -> bool:
    """Whether you named this file in this request, or it was made in it. Else it would be a guess of the AI."""
    asked = " ".join([task.text, *(c["note"] for c in task.changes)])
    named = memory.telling(path.stem.replace("_", " ")) & memory.telling(asked.replace("_", " "))
    # shortcut: "made in it" goes by the time, so a file something else saved meanwhile counts too; the question still names it
    return bool(named) or path.stem.lower() in asked.lower() or path.stat().st_mtime >= task.created


def _prepare(a: dict) -> dict:
    """Finds the file and the phone before asking, so you approve the real ones."""
    task = tasks.current()
    phone = door.asker(task) if door and task and task.afar else ""
    if not phone:
        raise ToolError("a file goes only to the phone you ask on, so ask me there")
    if not phones.may(phone, "files"):
        raise ToolError("this phone may not get files. The user can allow it at the PC, in /settings under Phone")
    path = filework.find(a["file"], asks_at_pc=True)  # door.at_pc
    if not _yours(path, task):
        raise ToolError(f"the user didn't name {path.name} in this request. Don't guess: ask which file they want, by its name")
    now = path.stat()
    if not 0 < now.st_size <= BIGGEST:
        raise ToolError(f"{path.name} is {'over 25 MB, too big for the phone' if now.st_size else 'empty'}")
    return {"file": str(path), "size": size(now.st_size), "to": phones.known()[phone]["name"], "stamp": (now.st_size, now.st_mtime_ns)}


@tools.tool("Send a file from this PC to the phone the user is asking from ('send me my resume', 'send it to me'), when they don't "
            "name an app like WhatsApp. Only a file they named, or one you just made for them. Finds it itself, and asks the user.",
            {"file": {"type": "string", "description": "File name or full path"}}, ["file"],
            describe=lambda a: f"sending the file {Path(a.get('file', '')).name}{' (' + a['size'] + ')' if a.get('size') else ''} "
                               f"to your phone{' “' + a['to'] + '”' if a.get('to') else ''}",
            risk="sensitive", prepare=_prepare)
def send_to_phone(file: str, size: str = "", to: str = "", stamp: tuple[int, int] | None = None) -> str:
    path, task = Path(file), tasks.current()
    try:
        data, now = path.read_bytes(), path.stat()
    except OSError:
        raise ToolError(f"I can't read {path.name} any more, so I sent nothing") from None
    if stamp and (now.st_size, now.st_mtime_ns) != stamp:
        raise ToolError(f"{path.name} was changed after the user said yes to it, so I sent nothing. Call this again to ask about the new one")
    if not door or not task:
        raise ToolError("the phone isn't connected any more, so I sent nothing")
    problem = door.give(task, path.name, data)
    if problem:
        raise ToolError(problem)
    return f"Sent {path.name} ({size}) to your phone."


def understand(t: str) -> str:
    """The file in "send me my resume" (normalized text), if one has all of these words in its name. Else "": the AI's turn."""
    m = ASK.fullmatch(t)
    words = set(re.findall(r"\w+", m["a"] or m["b"])) if m else set()
    found = tools.find_files(max(words, key=len)).splitlines() if words else []
    return (m["a"] or m["b"]) if any(words <= set(re.findall(r"[^\W_]+", Path(p).name.lower())) for p in found if Path(p).is_absolute()) else ""
