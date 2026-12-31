"""Find things by what's in them: your documents, and Toby's own code and docs.

    "find my notes about neural networks"   → the notes, even if the file is "ml-week3.md"
    "how does Toby's hotkey work?"           → the right part of overlay.py and the docs

Files are cut into chunks of about 800 characters (whole paragraphs where possible),
each chunk is embedded, and the chunks go into a vector index ("documents" or
"project"). Re-indexing is incremental: only new or changed files are read again,
and files that disappeared are dropped.

Your files never leave the PC to be indexed. When the AI searches, only the few best
snippets (not whole files) go into that one request.
"""

from __future__ import annotations

import logging
import os
import re
import time
import zipfile
from pathlib import Path

from . import private, semantic

log = logging.getLogger("toby.knowledge")

CHUNK = 800
SEARCH_MIN = 0.5  # lenient: the AI reads the snippets and judges
MAX_FILE_BYTES = 5_000_000
MAX_FILES = 3000  # shortcut: caps a first index of a huge Documents folder; raise or add folders in settings later
TEXT_SUFFIXES = {".txt", ".md", ".pdf", ".docx", ".rtf", ".csv"}
SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "AppData", "site-packages", ".cache",
             "My Music", "My Pictures", "My Videos"}
PROJECT = Path(__file__).resolve().parent.parent


def roots(name: str) -> list[tuple[Path, set[str]]]:
    """Where each index looks, and which file types it reads."""
    if name == "project":
        return [(PROJECT / "toby", {".py"}), (PROJECT / "docs", {".md"}), (PROJECT, {".md"})]
    home = Path.home()
    found = []
    for folder in ("Documents", "Desktop", "OneDrive/Documents", "OneDrive/Desktop"):
        p = home / folder
        if p.is_dir() and not any(p.resolve() == q.resolve() for q, _ in found):
            found.append((p, TEXT_SUFFIXES))
    return found


def files(name: str) -> list[Path]:
    out = []
    for root, suffixes in roots(name):
        shallow = name == "project" and root == PROJECT  # just README.md etc. at the top
        walker = [(str(root), [], os.listdir(root))] if shallow else os.walk(root)
        for folder, dirs, names in walker:
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for n in names:
                p = Path(folder) / n
                if p.suffix.lower() in suffixes and p.is_file():
                    out.append(p)
                    if len(out) >= MAX_FILES:
                        return out
    return out


def read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if path.stat().st_size > MAX_FILE_BYTES:
        return ""
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader

            return "\n\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages[:60])
        except Exception:
            return ""
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "ignore")
            return re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n\n"))
        except (OSError, KeyError, zipfile.BadZipFile):
            return ""
    try:
        return path.read_text("utf-8", errors="ignore")
    except OSError:
        return ""


def chunks(text: str) -> list[str]:
    """~CHUNK-character pieces, cut at paragraph breaks when possible."""
    parts, current = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"[ \t]+", " ", para).strip()
        if not para:
            continue
        while len(para) > CHUNK:  # one huge paragraph: hard-cut it
            parts.append(para[:CHUNK])
            para = para[CHUNK - 100:]
        if len(current) + len(para) + 2 > CHUNK and current:
            parts.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        parts.append(current)
    return parts


def build(name: str, progress=None) -> tuple[int, int]:
    """Bring an index up to date. Returns (files read, chunks added)."""
    ix = semantic.index(name)
    seen = {}
    for it in ix.items:
        seen.setdefault(it["path"], it["mtime"])
    current = files(name)
    paths = {str(p) for p in current}
    gone = ix.remove(lambda it: it["path"] in paths)  # keep files still there; forget deleted/moved ones
    read = added = 0
    for i, p in enumerate(current):
        mtime = int(p.stat().st_mtime)
        if seen.get(str(p)) == mtime:
            continue
        if str(p) in seen:  # changed since last time: drop its old chunks first
            ix.remove(lambda it, s=str(p): it["path"] != s)
        pieces = chunks(read_text(p))
        if pieces:
            ix.add([f"{p.name}\n{c}" for c in pieces], [{"path": str(p), "mtime": mtime, "part": n}
                                                        for n in range(len(pieces))], background=True)
            added += len(pieces)
        read += 1
        if progress:
            progress(i + 1, len(current), p)
    log.info("index %s: %d files read, %d chunks added, %d removed", name, read, added, gone)
    return read, added


def search(query: str, where: str = "documents", k: int = 5) -> list[tuple[float, dict]]:
    """Best chunks, at most one per file."""
    hits, files_seen = [], set()
    for score, it in semantic.index(where).search(query, k=k * 4, min_score=SEARCH_MIN):
        if it["path"] not in files_seen:
            files_seen.add(it["path"])
            hits.append((score, it))
        if len(hits) >= k:
            break
    return hits


def refresh_in_background() -> None:
    """At startup: bring both indexes up to date, quietly (incremental, so usually fast)."""
    if not semantic.available() or private.on():
        return
    for name in ("project", "documents"):
        try:
            start = time.time()
            build(name)
            log.info("index %s refreshed in %.1fs", name, time.time() - start)
        except Exception:
            log.exception("indexing %s failed", name)
