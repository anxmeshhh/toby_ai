"""Files from your phone. door.py brings them over; here is what may come in.

    phone → PC   into Downloads\\From your phone, with a safe name. Nothing opens it by itself, and what can run is refused
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from . import buddy, tools, ways
from .tools import ToolError

log = logging.getLogger("toby.phone")
BIGGEST = 25_000_000  # bytes, both ways
FOLDER = "From your phone"
LONGEST_NAME = 100
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.I)  # Windows has other plans with these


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
