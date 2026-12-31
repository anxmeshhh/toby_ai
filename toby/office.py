"""Real Word, PowerPoint, Excel and PDF files, from a text the AI wrote.

The text has simple signs: "# title", "## heading" (in PowerPoint: a new slide), "- point", "1. step", "**bold**" and
"| a | b |" for a table. Without any signs it still becomes a proper file. Everything is made in memory, so a file is
only written when it's complete.
"""

from __future__ import annotations

import csv
import html
import io
import re
import string
import subprocess
import tempfile
import zipfile
from copy import copy
from pathlib import Path

KINDS = {".docx": "Word", ".pptx": "PowerPoint", ".xlsx": "Excel", ".pdf": "your PDF reader"}
OLD = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}  # said or meant like that: the new kind

_HEAD = re.compile(r"(#{1,6})\s+(?:slide\s+\d+\s*[:.–—-]\s*)?(.+)|slide\s+\d+\s*[:.–—-]\s*(.+)", re.I)
_POINT = re.compile(r"[-*•]\s+(.+)")
_STEP = re.compile(r"\d{1,3}[.)]\s+.+")
_NOTHING = re.compile(r"[-*_=\s]*|`{3}.*|\|[\s:|-]+\|?")  # a line drawn with signs, or the one under a table's first row
_NEVER = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # no Office file may have these in it

NAVY, BLUE, WHITE = "14304F", "2E75B6", "FFFFFF"
SLIDE_LINES, LINE = 9, 75  # what fits on one slide; and the letters on one of its lines


# What he carries from another app (carry.py) isn't written with signs: "# 7" in it is a number, not a heading. While the file is
# made, its signs are moved to a place in Unicode that nobody uses, and _unsigned() moves them back.
_FAR = 0x10F000
_EMPTY = chr(_FAR)  # a line or a cell with nothing in it, which would be left out
_UP = {ord(c): _FAR + ord(c) for c in string.punctuation} | {ord("•"): _FAR + 0x80}
_DOWN = {far: near for near, far in _UP.items()} | {_FAR: None} | {_FAR + n: n for n in range(0x20, 0x7F)}


def as_it_is(text: str) -> str:
    """The text for make() and holds(), with the parts he carries safe from being read as signs."""
    def kept(words: str) -> str:
        words = (_EMPTY if words.startswith("\t") else "") + words.rstrip()  # in Excel a tab in front is an empty first cell
        indent = len(words) - len(words.lstrip(" "))
        first = "".join(chr(_FAR + ord(c)) if 0x20 <= ord(c) < 0x7F else c for c in words[:indent + 1])  # "slide 2: x" is no heading either
        return (first + words[indent + 1:]).translate(_UP) or _EMPTY

    out = ""
    for part in getattr(text, "parts", (text,)):
        if isinstance(part, str):
            out += part
        elif part.kind == "table":
            rows = "\n".join("| " + " | ".join(kept(" ".join(c.split())) for c in row) + " |" for row in part.value)
            out = f"{out}\n{rows}\n" if out.strip(" \n") else f"{rows}\n"
        else:
            out += "\n".join(map(kept, part.value.splitlines()))
    return out


def pieces(text: str) -> list[tuple[str, object]]:
    """The text as (kind, what): "title", "head", "point", "step" or "text" with its words, or "row" with its cells."""
    found: list[tuple[str, object]] = []
    for line in _NEVER.sub("", text).splitlines():
        line = line.strip()
        if _NOTHING.fullmatch(line):
            continue
        if line.startswith("|"):
            found.append(("row", [c.strip() for c in line.strip("|").split("|")]))
        elif head := _HEAD.fullmatch(line):
            found.append(("title" if head[1] == "#" and not found else "head", (head[2] or head[3]).strip(" #*")))
        elif point := _POINT.fullmatch(line):
            found.append(("point", point[1]))
        else:
            found.append(("step" if _STEP.fullmatch(line) else "text", line))
    return found


_BOLD = re.compile(r"\*\*(.+?)\*\*")
_SIGNS = re.compile(r"`(.+?)`|(?<![\w*])\*([^\s*](?:[^*]*[^\s*])?)\*(?![\w*])")  # `code` and *slanted*, but not 2*3*4


def _unsigned(words: str) -> str:
    return _SIGNS.sub(lambda m: m[1] or m[2], words).translate(_DOWN)


def _not_bold(words: str) -> str:
    return _BOLD.sub(r"\1", words)


def _plain(words: str) -> str:
    return _unsigned(_not_bold(words))


def _fill(paragraph, words: str) -> None:
    """The words, with **these** in bold."""
    for i, part in enumerate(_BOLD.split(words)):
        if part:
            run = paragraph.add_run()
            run.text = _unsigned(part)
            if i % 2:
                run.font.bold = True


def make(path: Path, text: str, old: bytes | None = None, picture: Path | None = None) -> bytes:
    """The whole file, for a path that ends in one of KINDS. old: add to this one, and leave what's in it.
    picture: goes under the text, in Word and PowerPoint."""
    from .tools import ToolError

    if not pieces(text):
        raise ToolError("there is nothing to put in it")
    make_it = {".docx": _word, ".pptx": _slides, ".xlsx": _sheet, ".pdf": _pdf}[path.suffix.lower()]
    return make_it(path.stem, text, old, *([_picture(picture)] if picture else []))


def _picture(path: Path) -> io.BytesIO:
    """The picture as it is, or as a PNG when Office doesn't know its kind."""
    from PIL import Image

    from .tools import ToolError

    try:
        data = path.read_bytes()
        with Image.open(io.BytesIO(data)) as picture:
            picture.load()
            if picture.format in ("PNG", "JPEG", "GIF", "BMP"):
                return io.BytesIO(data)
            out = io.BytesIO()
            picture.save(out, "PNG")
            return out
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ToolError(f"I can't read the picture {path.name}, so I changed nothing") from None


def _fits_in(picture: io.BytesIO, width: int, height: int) -> dict[str, int]:
    """Its size on a page with this much room, in the shape it has: never larger than it is at 96 dots per inch."""
    from PIL import Image

    with Image.open(picture) as p:
        wide, high = p.size
    picture.seek(0)
    dot = min(914400 / 96, width / wide, height / high)
    return {"width": int(wide * dot), "height": int(high * dot)}


def _titled(text: str) -> list[tuple[str, object]]:
    """The pieces. In a text without any '#', the short first line is the title, and two or more short lines that each
    stand above something longer are headings."""
    found = pieces(text)
    if len(found) < 2 or not {k for k, _ in found}.isdisjoint({"title", "head"}):
        return found
    short = [kind == "text" and len(what) <= LINE and _FAR > ord(what[0]) for kind, what in found]
    heads = [n for n, (_, what) in enumerate(found[:-1]) if n and short[n] and not short[n + 1] and what[-1] not in ".,:;!?"]
    if len(heads) > 1:
        for n in heads:
            found[n] = ("head", found[n][1])
    if short[0]:
        found[0] = ("title", found[0][1])
    return found


def _saved(document) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# ---- Word ------------------------------------------------------------------------------

def _word(name: str, text: str, old: bytes | None, picture: io.BytesIO | None = None) -> bytes:
    from docx import Document
    from docx.shared import Inches

    doc = Document(io.BytesIO(old)) if old else Document()
    if not old:
        doc.styles["Normal"].font.name = "Calibri"
    styles = {s.name for s in doc.styles}

    def paragraph(style: str = "", words: str = "", sign: str = ""):
        """In that style. A file of yours may not have it: then with a sign in front."""
        p = doc.add_paragraph(style=style if style in styles else None)
        _fill(p, words if not style or style in styles else sign + words)
        return p

    rows: list[list[str]] = []
    for kind, what in [*(pieces(text) if old else _titled(text)), ("end", "")]:
        if kind == "row":
            rows.append(what)
            continue
        if rows:
            table = doc.add_table(len(rows), max(map(len, rows)), style="Table Grid" if "Table Grid" in styles else None)
            for r, cells in enumerate(rows):
                for c, words in enumerate(cells):
                    _fill(table.cell(r, c).paragraphs[0], f"**{_not_bold(words)}**" if r == 0 and words else words)
            doc.add_paragraph()
            rows = []
        if kind == "title":
            paragraph("Title" if not old else "Heading 1", what)
        elif kind == "head":
            paragraph("Heading 1", what)
        elif kind == "point":
            paragraph("List Bullet", what, "• ")
        elif kind == "step":  # with its own number: Word would go on counting from the list before it
            shape = paragraph(words=what).paragraph_format
            shape.left_indent, shape.first_line_indent = Inches(0.3), Inches(-0.3)
        elif kind == "text":
            paragraph(words=what)
    if picture:
        page = doc.sections[-1]
        doc.add_picture(picture, **_fits_in(picture, page.page_width - page.left_margin - page.right_margin,
                                            (page.page_height - page.top_margin - page.bottom_margin) * 9 // 10))
    if not old:
        doc.core_properties.author, doc.core_properties.title, doc.core_properties.comments = "", name, ""
    return _saved(doc)


# ---- PowerPoint ------------------------------------------------------------------------

def _parts(name: str, text: str) -> tuple[str, str, list[tuple[str, list[str]]]]:
    """(title, the line under it, [(a slide's title, its lines)]). Without headings, each block of text is a slide."""
    found, name = pieces(text), name.replace("_", " ")
    if not any(kind in ("title", "head") for kind, _ in found):
        blocks = [pieces(block) for block in re.split(r"\n\s*\n", text)]
        found = []
        for block in filter(None, blocks):
            kind, first = block[0]
            short = kind in ("text", "step") and len(first) <= LINE and len(blocks) > 1
            found += [("head", first if short else name), *block[short:]]
    title, under, slides = name, "", []
    for kind, what in found:
        if kind == "title":
            title = _plain(what)
        elif kind == "head":
            slides.append((_plain(what), []))
        else:
            what = " – ".join(what) if kind == "row" else what
            if slides:
                slides[-1][1].append(what)
            elif not under and kind == "text" and len(what) <= 2 * LINE:
                under = _plain(what)
            else:
                slides.append((title, [what]))
    if slides and not slides[0][1] and not under and not any(kind == "title" for kind, _ in found):
        title = slides.pop(0)[0]  # a heading with nothing under it, at the very start: that's the title
    return title, under, slides


def _fitting(lines: list[str]) -> list[list[str]]:
    """The lines of one slide, over as many slides as they need."""
    parts, room = [[]], SLIDE_LINES
    for line in lines:
        takes = 1 + len(line) // LINE
        if takes > room and parts[-1]:
            parts.append([])
            room = SLIDE_LINES
        parts[-1].append(line)
        room -= takes
    return parts


def _look(prs) -> None:
    """Wide slides in one calm look. In the layouts, so a slide you add yourself gets it too."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn
    from pptx.util import Inches

    wider = Inches(13.333) / prs.slide_width
    prs.slide_width = Inches(13.333)
    for page in [prs.slide_master, *prs.slide_layouts]:
        for shape in page.shapes:
            if shape._element.find(".//" + qn("a:off")) is not None:  # else it takes its place from the master
                shape.left, shape.width = int(shape.left * wider), int(shape.width * wider)
    style = prs.slide_master.element.find(".//" + qn("p:titleStyle") + "/" + qn("a:lvl1pPr"))
    style.set("algn", "l")
    letters = style.find(qn("a:defRPr"))
    letters.set("sz", "3600"), letters.set("b", "1")
    fill = letters.find(qn("a:solidFill"))
    fill.clear()
    fill.append(fill.makeelement(qn("a:srgbClr"), {"val": NAVY}))
    cover, inside = prs.slide_layouts[0], prs.slide_layouts[1]
    cover.background.fill.solid()
    cover.background.fill.fore_color.rgb = RGBColor.from_string(NAVY)
    for holder, top, high in zip(cover.placeholders, (2.2, 4.0), (1.6, 1.4)):
        holder.left, holder.top, holder.width, holder.height = Inches(0.9), Inches(top), Inches(11.5), Inches(high)
    draft = prs.slides.add_slide(inside)  # only a slide can make a shape; the bar moves to the layout from there
    bar = draft.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.22), prs.slide_height)
    bar.fill.solid()
    bar.fill.fore_color.rgb = RGBColor.from_string(BLUE)
    bar.line.fill.background()
    inside.shapes._spTree.insert(2, bar._element)
    ids = prs.slides._sldIdLst
    prs.part.drop_rel(ids[0].rId)
    ids.remove(ids[0])


def _slides(name: str, text: str, old: bytes | None, picture: io.BytesIO | None = None) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.enum.text import PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Pt

    from .tools import ToolError

    prs = Presentation(io.BytesIO(old)) if old else Presentation()
    title, under, slides = _parts(name, text)
    if not old:
        _look(prs)
        cover = prs.slides.add_slide(prs.slide_layouts[0])
        for holder, words in zip(cover.placeholders, (title, under)):
            holder.text = words
            holder.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
            for run in holder.text_frame.paragraphs[0].runs:
                run.font.color.rgb, run.font.size = RGBColor.from_string(WHITE), Pt(44 if words == title else 24)
        if not under:
            cover.placeholders[1]._element.getparent().remove(cover.placeholders[1]._element)

    def room(layout):
        """Its place for the title and for the points."""
        spots = {p.placeholder_format.type: p.placeholder_format.idx for p in layout.placeholders}
        body = spots.get(PP_PLACEHOLDER.OBJECT, spots.get(PP_PLACEHOLDER.BODY))
        return body if PP_PLACEHOLDER.TITLE in spots else None

    layout = next((one for one in prs.slide_layouts if room(one) is not None), None)
    if not layout:
        raise ToolError("these slides have no layout with a title and text, so I can't add to them")
    for head, lines in slides:
        for part in _fitting(lines):
            slide = prs.slides.add_slide(layout)
            slide.shapes.title.text = head
            frame = slide.placeholders[room(layout)].text_frame
            full = sum(1 + len(line) // LINE for line in part)
            for i, line in enumerate(part):
                paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                _fill(paragraph, line)
                if _STEP.fullmatch(line):  # it has its number, so no dot in front as well
                    place = paragraph._p.get_or_add_pPr()
                    place.set("marL", "0"), place.set("indent", "0")
                    place.append(place.makeelement(qn("a:buNone"), {}))
                paragraph.space_after = Pt(8)
                for run in paragraph.runs:
                    run.font.size = Pt(28 if full <= 5 else 22 if full <= SLIDE_LINES else 18)
    if picture:  # on a slide of its own: no text can lie under it
        slide = prs.slides.add_slide(min(prs.slide_layouts, key=lambda one: len(one.placeholders)))
        for holder in list(slide.placeholders):
            holder._element.getparent().remove(holder._element)
        size = _fits_in(picture, prs.slide_width * 9 // 10, prs.slide_height * 9 // 10)
        slide.shapes.add_picture(picture, (prs.slide_width - size["width"]) // 2, (prs.slide_height - size["height"]) // 2, **size)
    if not old:
        prs.core_properties.author, prs.core_properties.title = "", title
    return _saved(prs)


# ---- PDF -------------------------------------------------------------------------------

_STYLE = f"""@page {{ size: A4; margin: 22mm }}
body {{ font: 11pt/1.5 Calibri, "Nirmala UI", sans-serif; font-variant-ligatures: none; overflow-wrap: anywhere }}
h1 {{ color: #{NAVY}; font-size: 24pt; border-bottom: 1px solid #{BLUE} }} h2 {{ color: #{BLUE}; font-size: 14pt }}
h1, h2 {{ break-after: avoid }} li, tr {{ break-inside: avoid }} .step {{ margin: 0 0 4pt 18pt; text-indent: -18pt }}
table {{ border-collapse: collapse; width: 100%; margin: 10pt 0 }} td, th {{ border: 1px solid #888; padding: 3pt 6pt; text-align: left }}"""


def _pdf(name: str, text: str, old: bytes | None) -> bytes:
    from pypdf import PdfReader, PdfWriter
    from pypdf.errors import PyPdfError

    from .tools import ToolError

    if old:
        try:
            before = PdfReader(io.BytesIO(old))
            if before.is_encrypted or "/AcroForm" in before.root_object and "/SigFlags" in before.root_object["/AcroForm"]:
                raise ToolError("this PDF is locked or signed, so I can't add to it")
            book = PdfWriter(clone_from=before)
        except PyPdfError:
            raise ToolError("I can't read this PDF, so I can't add to it") from None
        book.append(io.BytesIO(_print(_page(name, pieces(text)))))
        out = io.BytesIO()
        book.write(out)
        return out.getvalue()
    return _print(_page(name, _titled(text)))


def _page(name: str, found: list[tuple[str, object]]) -> str:
    """A web page of it, with everything you or the AI wrote as plain words, never as code."""
    def marked(words: str) -> str:
        parts = [html.escape(_unsigned(part)) for part in _BOLD.split(words)]
        return "".join(f"<b>{part}</b>" if i % 2 else part for i, part in enumerate(parts))

    tags = {"title": ("<h1>", "</h1>"), "head": ("<h2>", "</h2>"), "point": ("<li>", "</li>"), "step": ('<p class="step">', "</p>"),
            "text": ("<p>", "</p>")}
    body, inside = [], ""
    for kind, what in [*found, ("end", "")]:
        group = {"point": "ul", "row": "table"}.get(kind, "")
        if group != inside:
            body += [f"</{inside}>"] * bool(inside) + [f"<{group}>"] * bool(group)
        if kind == "row":
            cell = "th" if inside != "table" else "td"
            body.append("<tr>" + "".join(f"<{cell}>{marked(c)}</{cell}>" for c in what) + "</tr>")
        elif kind != "end":
            body.append(tags[kind][0] + marked(what) + tags[kind][1])
        inside = group
    return f'<!doctype html><meta charset="utf-8"><title>{html.escape(name)}</title><style>{_STYLE}</style>' + "\n".join(body)


def _browser() -> str | None:
    """Edge comes with Windows; the others print the same way."""
    import winreg

    for exe in ("msedge.exe", "chrome.exe", "brave.exe"):
        try:
            found = winreg.QueryValue(winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
        except OSError:
            continue
        if Path(found).is_file():
            return found
    return None


def _print(page: str) -> bytes:
    """The page as a PDF, by a browser without a window and without your sign-ins or tabs. It knows every language's letters."""
    from . import private
    from .tools import NO_WINDOW, ToolError

    browser = _browser()
    if not browser:
        raise ToolError("I need Microsoft Edge to make a PDF, and it isn't on this PC")
    with tempfile.TemporaryDirectory(prefix="toby-pdf-", ignore_cleanup_errors=True) as folder:
        here = Path(folder)
        (here / "page.html").write_text(page, "utf-8")
        try:
            with private.out("Edge making a PDF"):  # the page stays here, but a browser that starts calls home
                subprocess.run([browser, "--headless=new", "--disable-gpu", "--disable-extensions", "--no-first-run", "--no-pdf-header-footer",
                                f"--user-data-dir={here / 'profile'}", f"--print-to-pdf={here / 'page.pdf'}", (here / "page.html").as_uri()],
                               capture_output=True, timeout=40, creationflags=NO_WINDOW)
            return (here / "page.pdf").read_bytes()
        except (subprocess.TimeoutExpired, FileNotFoundError):
            raise ToolError("Edge didn't make the PDF; try again") from None


# ---- Excel -----------------------------------------------------------------------------

_NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,14}|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")  # "007" or a phone number stays text
_SUM = re.compile(r"(=(?:SUM|AVERAGE|MIN|MAX|COUNT)\()([A-Z]{1,2})(\d{1,5}):([A-Z]{1,2})(\d{1,5})\)", re.I)
_RANGE = re.compile(r"[A-Z]{1,3}\$?(\d+):\$?[A-Z]{1,3}\$?(\d+)", re.I)
_TYPED_TOTAL = re.compile(r"(?:grand |sub-?)?(?:total|sum|average|mean)\b.*", re.I)
# what openpyxl gives back as it was. A file with anything else in it (a chart, a picture, a table, notes) could lose that
_KEPT = re.compile(r"\[Content_Types\]\.xml|_rels/\.rels|docProps/.+|xl/(?:workbook|styles|sharedStrings|calcChain)\.xml|.+/"
                   r"|xl/_rels/workbook\.xml\.rels|xl/theme/theme\d+\.xml|xl/worksheets/sheet\d+\.xml"
                   r"|xl/worksheets/_rels/sheet\d+\.xml\.rels|xl/printerSettings/.+")


def _rows(text: str) -> list[list[str]]:
    lines = [line.strip() for line in _NEVER.sub("", text).splitlines()]
    lines = [line for line in lines if line and not _NOTHING.fullmatch(line) and not line.startswith("#")]
    if any(line.startswith("|") for line in lines):
        return [[_plain(c.strip()) for c in line.strip("|").split("|")] for line in lines]
    return [[c.strip().translate(_DOWN) for c in row] for row in csv.reader(lines, delimiter="\t" if any("\t" in x for x in lines) else ",",
                                                           skipinitialspace=True)]


def _adds_up(said: str) -> bool:
    """=SUM(B2:B9): one column. Not =SUM(B2:D2), which every row may have."""
    m = _SUM.fullmatch(said)
    return bool(m) and m[2].upper() == m[4].upper()


def _put(cell, said: str) -> None:
    """A number as a number, and everything else as words: a formula could send your numbers somewhere."""
    # shortcut: "2026-12-27" stays words too, also under real dates; when someone sorts by date, read it as one
    if _NUMBER.fullmatch(said):
        cell.value = float(said.replace(",", "")) if "." in said else int(said.replace(",", ""))
        if cell.number_format == "General":
            cell.number_format = "#,##0.00" if "." in said else "#,##0" if "," in said else "General"
    else:
        cell.value, cell.data_type = said, "s"


def _sums(cell) -> re.Match | None:
    """This cell adds up cells of its own column."""
    m = _SUM.fullmatch(cell.value) if isinstance(cell.value, str) else None
    return m if m and m[2].upper() == m[4].upper() == cell.column_letter else None


def _opened(old: bytes):
    """Your Excel file, only if nothing in it would get lost."""
    from openpyxl import load_workbook

    from .tools import ToolError

    try:
        with zipfile.ZipFile(io.BytesIO(old)) as parts:
            if all(_KEPT.fullmatch(n) and not (n.startswith("xl/worksheets/s") and b"<extLst" in parts.read(n)) for n in parts.namelist()):
                return load_workbook(io.BytesIO(old), rich_text=True)
    except (zipfile.BadZipFile, KeyError, ValueError):
        raise ToolError("I can't open this Excel file; it may have a password. Nothing is changed") from None
    raise ToolError("this Excel file has charts, pictures, tables or notes that could get lost, so I changed nothing. Add the row in Excel itself")


def _add_rows(book, rows: list[list[str]]) -> None:
    """The new rows under the last one, above the total, and counted in it. Rather nothing than a wrong sum."""
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import get_column_letter

    from .tools import ToolError

    def key(value) -> str:
        return " ".join(str(value).split()).casefold()

    sheet = book.active
    filled = [row for row in ([c for c in cells if c.value not in (None, "")] for cells in sheet.iter_rows()) if row]
    names = next((row for row in filled if len(row) > 1), filled[0])
    there, asked = [key(c.value) for c in names], [key(c) for c in rows[0]]
    new = rows[1:]
    like = [sheet.cell(names[0].row + 1, c.column).value for c in names]  # its first row: which columns are numbers
    numbers = [isinstance(value, (int, float)) for value in like]
    if any(numbers) and all(len(row) == len(names) and all(not c or bool(_NUMBER.fullmatch(c)) == n for c, n in zip(row, numbers)) for row in rows):
        new, asked = rows, there  # without the names, and it's clear what goes where
    if not new or not set(asked) <= set(there) or len(set(asked)) < len(asked) or any(len(row) > len(asked) for row in new):
        line = f"| {' | '.join(str(c.value) for c in names)} |"
        raise ToolError(f"nothing is added yet: the columns of this sheet are {line}. Call it once more with one text: that line, "
                        "and below it the new rows, each with all of its columns")
    places = [names[there.index(a)].column for a in asked]

    head, last = names[0].row, filled[-1][0].row
    foot = {c.coordinate: _sums(c) for c in filled[-1] if last > head + 1 and _sums(c)}
    data = filled[-2][0].row if foot else last  # the last row that isn't the total
    if foot and any(map(_adds_up, new[-1])):
        new = new[:-1]  # it has its total
    if not new:
        raise ToolError("there are no new rows in it, only a total")
    if not foot and last > head and isinstance(filled[-1][0].value, str) and _TYPED_TOTAL.fullmatch(filled[-1][0].value.strip()):
        raise ToolError(f"the last row of this sheet, '{filled[-1][0].value}', is typed in and wouldn't count a new row, so I changed nothing")

    # the formulas that every row has, like =B8*C8, go on in the new rows. Any other that looks at the last rows would be wrong
    every, unsure = {}, bool(foot) and any(m.max_row > data for m in sheet.merged_cells.ranges)
    for c in filled[-2] if foot else filled[-1] if last > head else []:
        if c.data_type == "f" and isinstance(c.value, str):
            above = sheet.cell(data - 1, c.column).value
            rowwise = all(int(r) == data for r in re.findall(r"[A-Z](\d+)", c.value))
            if data - 1 > head and above == Translator(c.value, c.coordinate).translate_formula(f"{c.column_letter}{data - 1}") or rowwise:
                every[c.column] = c
    others = [n.attr_text or "" for n in book.defined_names.values()]
    for one in book.worksheets:
        for c in (c for cells in one.iter_rows() for c in cells if c.data_type == "f"):
            if one is sheet and (c.coordinate in foot or c is every.get(c.column)):
                continue
            unsure |= not isinstance(c.value, str)
            others += [str(c.value)] * (one is sheet or "!" in str(c.value))
    for said in others:
        said = said.replace("$", "")
        unsure |= any(int(a) < int(b) and int(a) <= data <= int(b) < last + len(new) for a, b in _RANGE.findall(said))
        unsure |= bool(foot) and bool(re.search(rf"[A-Z]{last}(?!\d)", said, re.I))
    if not foot and last > head and any(c.data_type == "f" and c.column not in every for c in filled[-1]):
        unsure = True
    if unsure:
        raise ToolError("other formulas in this sheet count on its last rows and could go wrong, so I changed nothing. Add the row in Excel itself")

    if foot:
        total = [c for c in filled[-1] if c.coordinate in foot]
        sheet.move_range(f"A{data + 1}:{get_column_letter(sheet.max_column)}{last}", rows=len(new))
        for c in total:
            if int(_sums(c)[5]) >= data:
                c.value = f"{_sums(c)[1]}{c.column_letter}{_sums(c)[3]}:{c.column_letter}{int(_sums(c)[5]) + len(new)})"
    for r, said in enumerate(new, data + 1):
        its_total = not foot and r == data + len(new) and any(map(_adds_up, said))
        for model in sheet[data] if data > head else ():
            cell = sheet.cell(r, model.column)
            cell._style = copy(model._style)
            if model.column in every and not its_total:
                cell.value = Translator(model.value, model.coordinate).translate_formula(cell.coordinate)
        for place, words in zip(places, said):
            cell = sheet.cell(r, place)
            if its_total and _adds_up(words):
                cell.value = f"{_SUM.fullmatch(words)[1]}{cell.column_letter}{head + 1}:{cell.column_letter}{r - 1})"
            elif words and not (words.startswith("=") and place in every):  # that column has its own formula
                _put(cell, words)


def _sheet(name: str, text: str, old: bytes | None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from .tools import ToolError

    rows = _rows(text)
    if not rows:
        raise ToolError("there are no rows to put in it")
    book = _opened(old) if old else Workbook()
    if any(c.value not in (None, "") for cells in book.active.iter_rows() for c in cells):
        _add_rows(book, rows)
        return _saved(book)
    sheet = book.active
    for r, cells in enumerate(rows, 1):
        for c, said in enumerate(cells, 1):
            cell = sheet.cell(r, c)
            if _SUM.fullmatch(said):
                cell.value, total = said, _SUM.fullmatch(said)
                if r == len(rows) and _sums(cell) and not any(_SUM.fullmatch(row[c - 1]) for row in rows[:-1] if len(row) >= c):
                    # the total under a column is of the whole column: the AI often miscounts the rows
                    cell.value = f"{total[1]}{cell.column_letter}2:{cell.column_letter}{r - 1})"
            elif r > 1:
                _put(cell, said)
            else:  # the names of the columns are words, also "2026"
                cell.value, cell.data_type = said, "s"
    if len(rows) > 1:
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True, color=WHITE), PatternFill("solid", fgColor=NAVY)
        sheet.freeze_panes = "A2"
    for c in range(1, sheet.max_column + 1):
        longest = max(len(row[c - 1]) for row in rows if len(row) >= c)
        sheet.column_dimensions[get_column_letter(c)].width = min(60, max(10, longest + 3))
    if not old:
        book.properties.creator, book.properties.title = "", name
    return _saved(book)


# ---- looking again -----------------------------------------------------------------------

def words(path: Path, content: bytes | None = None) -> str:
    """All words in the file, read the way Word, PowerPoint or Excel would. content: read this instead, as a file of that kind."""
    kind, path = path.suffix.lower(), path if content is None else io.BytesIO(content)
    if kind == ".docx":
        from docx import Document

        doc = Document(path if content else str(path))
        said = [p.text for p in doc.paragraphs] + [c.text for t in doc.tables for row in t.rows for c in row.cells]
    elif kind == ".pptx":
        from pptx import Presentation

        said = [s.text_frame.text for slide in Presentation(path if content else str(path)).slides for s in slide.shapes if s.has_text_frame]
    elif kind == ".pdf":
        from pypdf import PdfReader

        said = [page.extract_text() for page in PdfReader(path if content else str(path)).pages]
    else:
        from openpyxl import load_workbook

        book = load_workbook(path)
        said = [str(v) for row in book.active.iter_rows(values_only=True) for v in row if v is not None]
        book.close()
    return "\n".join(said)


def holds(path: Path, text: str, old: bytes | None = None) -> bool | None:
    """The file opens, and everything from the text is in it. old: what the text was added to; then None (can't tell) when
    its words aren't there more often than before."""
    if old is None or not _holds(path, text):
        return _holds(path, text)
    now, was = (words(path, content) for content in (None, old))
    said = _cells(_rows(text), was) if path.suffix.lower() == ".xlsx" else _said(text)
    said = [c for c in ("".join(c.split()).casefold() for c in said) if c]
    if not said:  # only numbers, which a sheet may write in another way
        return len(now.split()) > len(was.split()) or None
    now, was = ("".join(w.split()).casefold() for w in (now, was))
    return all(now.count(c) >= was.count(c) + said.count(c) for c in set(said)) or None


def _said(text: str) -> list[str]:
    return [_plain(c) for kind, what in pieces(text) for c in (what if kind == "row" else [what])]


def _cells(rows: list[list[str]], was: str) -> list[str]:
    """The words in new rows. The first row may only repeat the names of the columns, and those aren't written again."""
    if len(rows) > 1 and {c.casefold() for c in rows[0]} <= set(was.casefold().split("\n")):
        rows = rows[1:]
    return [c for row in rows for c in row if not _NUMBER.fullmatch(c) and not _SUM.fullmatch(c)]


def _holds(path: Path, text: str) -> bool:
    if not path.is_file():
        return False
    there = " ".join(words(path).split())
    if path.suffix.lower() == ".xlsx":
        there = there.casefold()
        return all(c.casefold() in there or _NUMBER.fullmatch(c) or _SUM.fullmatch(c) for row in _rows(text) for c in (" ".join(c.split()) for c in row))
    said = _said(text)
    if path.suffix.lower() == ".pdf":  # its lines break anywhere, and Hindi letters come back in another order
        def simple(words: str) -> str:
            return "".join(c for c in words if c.isascii() and not c.isspace())

        return all(simple(c) in simple(there) for c in said)
    return all(" ".join(c.split()) in there for c in said)
