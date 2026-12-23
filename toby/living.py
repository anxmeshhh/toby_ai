"""Living summaries: a document on your Desktop with a part that Toby keeps up to date.

The part sits between two marker lines (you don't see them in a Markdown preview). Everything above
and below it is yours. If you change something inside it, or take it out, Toby stops instead of
writing over your words.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .tools import ToolError

START = "<!-- Toby keeps this part up to date ({id}). Write above or below it. -->"
END = "<!-- end of Toby's part ({id}) -->"


class Yours(ToolError):
    """The part isn't as Toby left it: it's yours now, until you say otherwise."""


def _hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]


def _clean(text: str) -> str:
    """What the AI wrote, without anything that could close the part early, or load a picture from the web
    when you look at the document (its address could carry your data out)."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)|!\[[^\]]*\]\[[^\]]*\]", "", text)
    return re.sub(r"<!--|-->|<[a-zA-Z/][^>]*>", "", text).strip()


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(f"{path.name} isn't UTF-8 text, so I can't safely write in it") from None


def _part(text: str, id: str) -> re.Match | None:
    return re.search(rf"({re.escape(START.format(id=id))}\r?\n)(.*?)(\r?\n{re.escape(END.format(id=id))})", text, re.S)


def add_part(path: Path, id: str, new: str) -> str:
    """Put Toby's part at the end of the document, which is made if needed. Returns the part's hash."""
    old = _read(path) if path.exists() else f"# {path.stem}\n"
    new = _clean(new)
    block = f"{START.format(id=id)}\n{new}\n{END.format(id=id)}\n"
    line = "\r\n" if "\r\n" in old else "\n"
    path.write_bytes((old.rstrip("\r\n") + line * 2 + block.replace("\n", line)).encode())
    return _hash(new)


def write_part(path: Path, id: str, new: str, was: str) -> str:
    """Replace Toby's part, only if it's still what Toby wrote (`was`: its hash). Returns the new hash."""
    if not path.exists():
        raise Yours(f"{path.name} isn't on your Desktop any more")
    text = _read(path)
    part = _part(text, id)
    if not part:
        raise Yours(f"my part in {path.name} is gone")
    if _hash(part[2]) != was:
        raise Yours(f"you changed my part in {path.name}")
    new = _clean(new)
    line = "\r\n" if "\r\n" in text else "\n"
    path.write_bytes((text[:part.start(2)] + new.replace("\r\n", "\n").replace("\n", line) + text[part.end(2):]).encode())
    return _hash(new)
