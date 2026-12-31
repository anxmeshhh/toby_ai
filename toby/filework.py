"""Jobs on one whole file: "what's the total in invoice.pdf?", "convert this photo to jpg".

Reading: Toby finds the parts of the file that fit your question, on this PC, and only those go to the
AI. Converting always makes a new file next to the old one; nothing is replaced. Sorting photos by the
date they were taken is in tidy.py. Only your own folders, never the rest of the PC.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from . import buddy, knowledge, semantic, tidy, tools, verify, ways
from .tools import ToolError

log = logging.getLogger("toby.filework")

READABLE = {*knowledge.TEXT_SUFFIXES, ".json", ".log", ".xlsx", ".pptx"}
SHEET_ROWS = 2000  # of each sheet
PICTURES = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP", ".gif": "GIF",
            ".tif": "TIFF", ".tiff": "TIFF"}
TO = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "pdf": "PDF"}
WORD = (".docx", ".doc", ".rtf")
PART_CHARS = 4500  # of the file, sent to the AI for one question
MOST_CHUNKS = 300
PDF_PAGES = 60  # knowledge.read_text stops there


def hidden(path: Path) -> bool:
    """You're on your phone and this looks like passwords or keys: whoever holds that phone mustn't get at them, in words neither."""
    from . import phone_files, tasks

    return tasks.from_afar() and phone_files.for_secrets(path.name)


def find(name: str, asks_at_pc: bool = False) -> Path:
    """The one file you mean: a full path, or a name in your own folders. asks_at_pc: nothing happens with it before your yes there."""
    path = _find(name)
    if hidden(path) and not asks_at_pc:
        raise ToolError(f"{path.name} looks like it holds passwords or keys, so from a phone nobody gets at it. The user can ask at the PC")
    return path


def _find(name: str) -> Path:
    given = tools._resolve(name)
    if given.is_absolute() and given.exists():
        path = given.resolve()
        mine = [p.resolve() for p in map(tools.known_folder, tidy.MINE) if p]
        if not any(p in path.parents for p in mine):
            raise ToolError("I only work on files in your own folders, like Documents, Desktop and Downloads")
        if not path.is_file():
            raise ToolError(f"{path.name} is a folder, not a file")
        return path
    found = [Path(line) for line in tools.files_named(name)]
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
    text = (_office(path) if path.suffix.lower() in (".xlsx", ".pptx") else knowledge.read_text(path)).strip()
    if not text:
        raise ToolError(f"I found no text in {path.name}; it may be a scan, locked or empty")
    return text


def _office(path: Path) -> str:
    """An Excel file row by row, sheet by sheet, or PowerPoint slide by slide. "" when it can't be opened."""
    try:
        if path.suffix.lower() == ".pptx":
            from pptx import Presentation

            return "\n\n".join(f"Slide {n}:\n" + "\n".join(_shape(s) for s in slide.shapes if _shape(s))
                               for n, slide in enumerate(Presentation(str(path)).slides, 1))
        from openpyxl import load_workbook

        # what Excel worked out, and the formula itself where Excel never opened the file, as in the ones Toby made
        books = [load_workbook(path, read_only=True, data_only=worked_out) for worked_out in (True, False)]
        try:
            said = []
            for name in books[1].sheetnames:
                rows = [[str(f if v is None else v) if f is not None else "" for v, f in zip(values, formulas)]
                        for values, formulas in zip(*(getattr(b[name], "iter_rows", lambda **k: [])(max_row=SHEET_ROWS, values_only=True) for b in books))]
                lines = [" | ".join(row).rstrip(" |") for row in rows if any(row)]
                said += [f"Sheet {name}{f', its first {SHEET_ROWS} rows' if len(rows) == SHEET_ROWS else ''}:\n" + "\n".join(lines)] if lines else []
            return "\n\n".join(said)
        finally:
            for book in books:
                book.close()
    except Exception as exc:  # broken, or locked with a password: these libraries raise all sorts
        log.warning("can't read an office file: %s", type(exc).__name__)
        return ""


def _shape(shape) -> str:
    if shape.has_text_frame:
        return shape.text_frame.text.strip()
    return "\n".join(" | ".join(c.text for c in row.cells) for row in shape.table.rows) if getattr(shape, "has_table", False) else ""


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


@tools.tool("Answer a question about one file the user names (pdf, Word, Excel, PowerPoint, txt, csv): totals, dates, names, a summary.",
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


def _prepare(a: dict) -> dict:
    path, to = find(a["file"]), a["to"].lower().lstrip(".")
    kind = path.suffix.lower()
    if kind.lstrip(".") == to or (kind, to) == (".jpeg", "jpg"):
        raise ToolError(f"{path.name} is already a {to} file")
    if not (kind in PICTURES and to in TO or kind in (".pdf", ".docx") and to == "txt"
            or kind in WORD and to == "pdf"):
        raise ToolError(f"I can't turn {kind or 'this'} into {to}. I can turn pictures into jpg, png, webp or pdf, "
                        "Word documents into pdf, and pdf or docx into txt")
    return {**a, "path": path, "to": to, "target": tidy._free(path.with_suffix(f".{to}"), set())}


def _picture(path: Path, to: str, out) -> None:
    from PIL import Image, ImageOps

    with Image.open(path) as opened:
        picture = ImageOps.exif_transpose(opened)  # phones store "this side up" separately; not every format can
        if to in ("jpg", "pdf") and picture.mode != "RGB":  # these have no see-through: put it on white
            picture = picture.convert("RGBA")
            page = Image.new("RGBA", picture.size, "white")
            picture = Image.alpha_composite(page, picture).convert("RGB")
        picture.save(out, TO[to], **({"quality": 92} if to in ("jpg", "webp") else {}))


def _by_word(path: Path, target: Path) -> None:
    """Word itself makes the PDF, so it looks the same. In a Word of its own that nobody sees, without macros; yours stays as it is.
    shortcut: a Word that never answers keeps this job waiting; give it a process with a time limit if that ever happens."""
    import comtypes
    from comtypes.client import CreateObject

    comtypes.CoInitialize()
    word = None
    try:
        word = CreateObject("Word.Application", dynamic=True)
        if word.Visible or word.Documents.Count:  # that would be yours
            word = None
            raise ToolError("Word is busy, so I made nothing. Close Word and ask me again")
        word.DisplayAlerts, word.AutomationSecurity = 0, 3  # no questions, no macros
        doc = word.Documents.Open(str(path), False, True, False)  # no conversion question, read only, not in the recent files
        doc.ExportAsFixedFormat(str(target), 17)  # 17 = PDF
        doc.Close(False)
    except (OSError, comtypes.COMError) as exc:
        raise ToolError(f"Word couldn't make a PDF of {path.name}. Is Word installed, and does the file open in it?") from exc
    finally:
        try:
            if word:
                word.Quit(False)
        except (OSError, comtypes.COMError):
            pass  # it closed by itself
        comtypes.CoUninitialize()


@tools.tool("Convert a file: a picture to jpg, png, webp or pdf; a docx to pdf; a pdf or docx to txt. Makes a new file.",
            {"file": tools._str("File name or full path"), "to": {"type": "string", "enum": [*TO, "txt"]}},
            ["file", "to"], risk="write", prepare=_prepare,
            describe=lambda a: f"making {a['target'].name} from {a['path'].name}, in {a['path'].parent.name}"
            if a.get("target") else "converting a file")
def convert_file(file: str, to: str, path: Path | None = None, target: Path | None = None) -> str:
    if not target:
        ready = _prepare({"file": file, "to": to})
        path, to, target = ready["path"], ready["to"], ready["target"]
    text = _text(path) if to == "txt" else ""
    if path.suffix.lower() in WORD and to == "pdf":
        if target.exists():
            raise ToolError(f"{target.name} exists by now, so I changed nothing")
        try:
            _by_word(path, target)
        except ToolError:
            target.unlink(missing_ok=True)  # ours, and only half there
            raise
        buddy.can_undo(ways.file(target, None))
        verify.later(lambda: target.read_bytes()[:5] == b"%PDF-")
        return f"made {target}; the original is untouched"
    try:
        out = open(target, "xb")  # x: never replaces a file that appeared meanwhile
    except FileExistsError:
        raise ToolError(f"{target.name} exists by now, so I changed nothing") from None
    try:
        with out:
            if to == "txt":
                out.write(text.encode("utf-8"))
            else:
                _picture(path, to, out)
    except Exception as exc:
        target.unlink(missing_ok=True)  # ours, and only half there
        if isinstance(exc, OSError) and exc.errno:  # a full disk, not a bad picture
            raise
        raise ToolError(f"I couldn't read {path.name} as a picture; it may be damaged or too large") from None
    buddy.can_undo(ways.file(target, None))
    verify.later(lambda: target.stat().st_size > 0)
    cut = f", from the first {PDF_PAGES} pages" if to == "txt" and _pages(path) > PDF_PAGES else ""
    frame = ". Only the first frame of a moving picture is kept" if path.suffix.lower() == ".gif" else ""
    return f"made {target}{cut}; the original is untouched{frame}"
