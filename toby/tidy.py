"""Tidy a folder: sort its files into subfolders by type or month, and set exact copies aside.

Toby works out every move first, asks you once, and then makes exactly those moves. It never deletes
and never overwrites: copies go to "Review before deleting", for you to look through. "Undo that"
puts everything back. Only files lying loose in the folder are touched, never what's in subfolders.
"""

from __future__ import annotations

import filecmp
import os
import stat
import time
from collections import Counter, defaultdict
from functools import partial
from pathlib import Path

from . import buddy, tasks, tools, verify
from .tools import ToolError
from .watching import PARTIAL

REVIEW = "Review before deleting"
MINE = ("downloads", "desktop", "documents", "pictures", "videos", "music")
RECENT = 3600  # seconds; a file this new may still be in use
MOST = 2000  # files in one go
KINDS = {
    "Pictures": ".jpg .jpeg .png .gif .webp .bmp .heic .svg .tif .tiff",
    "Videos": ".mp4 .mkv .mov .avi .webm .wmv",
    "Music": ".mp3 .wav .flac .m4a .ogg .aac",
    "Documents": ".pdf .docx .doc .txt .md .rtf .odt .epub",
    "Spreadsheets": ".xlsx .xls .csv .ods",
    "Presentations": ".pptx .ppt .odp",
    "Archives": ".zip .rar .7z .tar .gz",
    "Installers": ".exe .msi .msix .appx",
}
KIND_OF = {ending: kind for kind, endings in KINDS.items() for ending in endings.split()}
ONLINE_ONLY = 0x1000 | 0x400000  # OneDrive would have to download these before they can be compared


def _folder(name: str) -> Path:
    folder = tools._resolve(name or "downloads").resolve()
    mine = [p.resolve() for p in map(tools.known_folder, MINE) if p]
    if not any(folder == p or p in folder.parents for p in mine):
        raise ToolError("I only tidy your own folders: Downloads, Desktop, Documents, Pictures, Videos and Music")
    if not folder.is_dir():
        raise ToolError(f"there is no folder {folder}")
    if any((p / ".git").exists() for p in (folder, *folder.parents)):
        raise ToolError(f"{folder.name} is part of a code project; moving its files would break it")
    return folder


def _loose_files(folder: Path) -> list[tuple[Path, os.stat_result]]:
    found = []
    for p in folder.iterdir():
        try:
            s = p.lstat()
        except OSError:
            continue
        hidden = s.st_file_attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM)
        if (stat.S_ISREG(s.st_mode) and not hidden and not p.name.startswith((".", "~$"))
                and p.suffix.lower() not in (*PARTIAL, ".lnk", ".url") and time.time() - s.st_mtime > RECENT):
            found.append((p, s))
    return found


def _copies(files: list[tuple[Path, os.stat_result]]) -> set[Path]:
    """Files whose content is exactly the same as another one's. "report.pdf" stays, "report (1).pdf" is the copy."""
    same_size = defaultdict(list)
    for p, s in files:
        if s.st_size and not s.st_file_attributes & ONLINE_ONLY:
            same_size[s.st_size].append((len(p.name), s.st_mtime, p))
    copies = set()
    for group in same_size.values():
        kept: list[Path] = []
        for _, _, p in sorted(group):
            try:
                if any(filecmp.cmp(p, k, shallow=False) for k in kept):
                    copies.add(p)
                else:
                    kept.append(p)
            except OSError:
                pass  # in use: leave it be
    return copies


def _free(target: Path, taken: set[str]) -> Path:
    n, path = 2, target
    while str(path).lower() in taken or path.exists():
        path, n = target.with_name(f"{target.stem} ({n}){target.suffix}"), n + 1
    taken.add(str(path).lower())
    return path


def _taken(photo: Path) -> str | None:
    """The month a photo was taken, from the camera's own note inside it. None if it has none."""
    from PIL import Image

    try:
        with Image.open(photo) as p:
            exif = p.getexif()
        when = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)  # when it was taken, else saved
        return time.strftime("%Y-%m", time.strptime(str(when)[:19], "%Y:%m:%d %H:%M:%S"))
    except Exception:  # not a photo, a damaged one, or no date
        return None


def plan(folder: Path, by: str) -> list[tuple[Path, Path]]:
    """Every move, as (from, to)."""
    files = _loose_files(folder)
    if by == "photo date":
        files = [(p, s) for p, s in files if KIND_OF.get(p.suffix.lower()) == "Pictures"
                 and not s.st_file_attributes & ONLINE_ONLY]
    if len(files) > MOST:
        raise ToolError(f"{len(files)} files are too many to move at once; I can do {MOST}")
    copies, taken, moves = _copies(files), set(), []
    for p, s in sorted(files):
        place = REVIEW if p in copies else _taken(p) if by == "photo date" else (time.strftime("%Y-%m", time.localtime(s.st_mtime)) if by == "month"
                                            else KIND_OF.get(p.suffix.lower()))
        if place:
            moves.append((p, _free(folder / place / p.name, taken)))
    return moves


def _prepare(a: dict) -> dict:
    folder = _folder(a.get("folder") or ("pictures" if a.get("by") == "photo date" else "downloads"))
    moves = plan(folder, a.get("by", "type"))
    if not moves and a.get("by") == "photo date":
        raise ToolError(f"I found no loose photos in {folder.name} that say when they were taken")
    if not moves:
        raise ToolError(f"{folder.name} is already tidy: there's nothing I'd move")
    return {**a, "folder": str(folder), "moves": moves}


def _line(a: dict) -> str:
    name = Path(a.get("folder") or "Downloads").name
    if not a.get("moves"):
        return f"tidying {name}"
    into = Counter(to.parent.name for _, to in a["moves"])
    copies = into.pop(REVIEW, 0)
    parts = [f"{n} to {place}" for place, n in into.most_common()]
    if len(parts) > 8:
        parts[8:] = [f"the rest to {len(parts) - 8} more folders"]
    if copies:
        parts.append(f"{copies} exact cop{'ies' if copies > 1 else 'y'} to “{REVIEW}”")
    return f"tidying {name} by moving {len(a['moves'])} file{'s' * (len(a['moves']) != 1)} into subfolders ({', '.join(parts)}); nothing is deleted"


def _undo(done: list[tuple[Path, Path]], made: list[Path]) -> None:
    stuck = 0
    for old, new in reversed(done):
        try:
            os.rename(new, old)  # on Windows this refuses to replace a file
        except OSError:
            stuck += 1
    for folder in made:
        try:
            Path(folder).rmdir()  # only if it's empty
        except OSError:
            pass
    if stuck:
        raise ToolError(f"{stuck} of {len(done)} files were moved, renamed or in use since; the rest are back")


@tools.tool("Tidy a folder: sort loose files into subfolders by type, month or the date photos were taken; set exact duplicates aside.",
            {"folder": tools._str("Default: downloads, or pictures for photo date"), "by": {"type": "string", "enum": ["type", "month", "photo date"]}},
            confirm=True, risk="write", prepare=_prepare, describe=_line)
def tidy_folder(folder: str = "downloads", by: str = "type", moves: list | None = None) -> str:
    done, made, failed = [], [], 0
    task = tasks.current()
    buddy.can_undo(partial(_undo, done, made))  # set first: a stop halfway can be undone too
    for old, new in moves or []:
        if task and task.cancelled.is_set():
            break
        try:
            if not new.parent.exists():
                new.parent.mkdir()
                made.append(new.parent)
            os.rename(old, new)
            done.append((old, new))
        except OSError:  # open in an app, or gone
            failed += 1
    verify.later(lambda: all(new.exists() and not old.exists() for old, new in done))
    if not done:
        raise ToolError("none of the files could be moved; they may be open in an app")
    return (f"moved {len(done)} file{'s' * (len(done) != 1)}" + (f"; {failed} could not be moved (open in an app?)" if failed else "")
            + (f". The exact copies are in '{REVIEW}'" if any(new.parent.name == REVIEW for _, new in done) else "")
            + ". 'Undo that' puts them back")
