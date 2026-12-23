"""Ask about one whole file: "what's the total in invoice.pdf?"

Toby finds the parts of the file that fit your question, on this PC, and only those go to the AI.
Only your own folders, never the rest of the PC.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import knowledge, semantic, tidy, tools
from .tools import ToolError

READABLE = {*knowledge.TEXT_SUFFIXES, ".json", ".log"}
PART_CHARS = 4500  # of the file, sent to the AI for one question
MOST_CHUNKS = 300
PDF_PAGES = 60  # knowledge.read_text stops there


def find(name: str) -> Path:
    """The one file you mean: a full path, or a name in your own folders."""
    given = tools._resolve(name)
    if given.is_absolute() and given.exists():
        path = given.resolve()
        mine = [p.resolve() for p in map(tools.known_folder, tidy.MINE) if p]
        if not any(p in path.parents for p in mine):
            raise ToolError("I only work on files in your own folders, like Documents, Desktop and Downloads")
        if not path.is_file():
            raise ToolError(f"{path.name} is a folder, not a file")
        return path
    found = [Path(line) for line in tools.find_files(name).splitlines()]
    found = [p for p in found if p.is_absolute() and p.is_file()]
    exact = [p for p in found if name.strip().lower() in (p.name.lower(), p.stem.lower())]
    found = exact or found
    if not found:
        raise ToolError(f"I couldn't find a file called '{name}' in your folders")
    if len(found) > 1:
        raise ToolError("several files match, so tell me which one: " + "; ".join(str(p) for p in found[:6]))
    return found[0].resolve()


def _text(path: Path) -> str:
    if path.suffix.lower() not in READABLE:
        raise ToolError(f"I can read {', '.join(sorted(READABLE))} files, not {path.suffix or 'this kind'}")
    if path.stat().st_size > knowledge.MAX_FILE_BYTES:
        raise ToolError(f"{path.name} is over {knowledge.MAX_FILE_BYTES // 1_000_000} MB, too big for me to read")
    text = knowledge.read_text(path).strip()
    if not text:
        raise ToolError(f"I found no text in {path.name}; it may be a scan, locked or empty")
    return text


def _pages(path: Path) -> int:
    if path.suffix.lower() != ".pdf":
        return 0
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def _fitting(question: str, text: str) -> str:
    """The parts of a long text closest to the question, in the order they appear."""
    parts = knowledge.chunks(text)[:MOST_CHUNKS]
    try:
        scores = semantic.embed(parts) @ semantic.embed([question])[0]
    except semantic.SemanticUnavailable:
        asked = set(re.findall(r"\w{3,}", question.lower()))
        scores = [len(asked & set(re.findall(r"\w+", p.lower()))) for p in parts]
    chosen, room = [], PART_CHARS
    for i in sorted(range(len(parts)), key=lambda i: -scores[i]):
        if len(parts[i]) > room:
            break
        chosen.append(i)
        room -= len(parts[i])
    return "\n[…]\n".join(parts[i] for i in sorted(chosen))


@tools.tool("Answer a question about one file the user names (pdf, docx, txt, csv): totals, dates, names, a summary.",
            {"file": tools._str("File name or full path"), "question": tools._str("What they want to know")},
            ["file", "question"], describe=lambda a: f"reading {Path(a.get('file', '')).name}", risk="read")
def ask_file(file: str, question: str) -> str:
    path = find(file)
    text = _text(path)
    limits = f", first {PDF_PAGES} pages only" if _pages(path) > PDF_PAGES else ""
    if len(text) <= PART_CHARS:
        return f"All the text of {path.name}{limits}:\n{text}"
    return (f"The parts of {path.name} that fit the question best{limits}. If the answer isn't here, say you "
            f"couldn't find it:\n{_fitting(question, text)}")
