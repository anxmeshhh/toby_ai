"""Real Word, PowerPoint and Excel files, from a text the AI wrote.

The text has simple signs: "# title", "## heading" (in PowerPoint: a new slide), "- point", "1. step", "**bold**" and
"| a | b |" for a table. Without any signs it still becomes a proper file. Everything is made in memory, so a file is
only written when it's complete.
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

KINDS = {".docx": "Word", ".pptx": "PowerPoint", ".xlsx": "Excel"}
OLD = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}  # said or meant like that: the new kind

_HEAD = re.compile(r"(#{1,6})\s+(?:slide\s+\d+\s*[:.–—-]\s*)?(.+)|slide\s+\d+\s*[:.–—-]\s*(.+)", re.I)
_POINT = re.compile(r"[-*•]\s+(.+)")
_STEP = re.compile(r"\d{1,3}[.)]\s+.+")
_NOTHING = re.compile(r"[-*_=\s]*|`{3}.*|\|[\s:|-]+\|?")  # a line drawn with signs, or the one under a table's first row
_NEVER = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # no Office file may have these in it

NAVY, BLUE, WHITE = "14304F", "2E75B6", "FFFFFF"
SLIDE_LINES, LINE = 9, 75  # what fits on one slide; and the letters on one of its lines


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
    return _SIGNS.sub(lambda m: m[1] or m[2], words)


def _plain(words: str) -> str:
    return _unsigned(_BOLD.sub(r"\1", words))


def _fill(paragraph, words: str) -> None:
    """The words, with **these** in bold."""
    for i, part in enumerate(_BOLD.split(words)):
        if part:
            run = paragraph.add_run()
            run.text = _unsigned(part)
            if i % 2:
                run.font.bold = True


def make(path: Path, text: str, old: bytes | None = None) -> bytes:
    """The whole file, for a path that ends in one of KINDS. old: add to this one, and leave what's in it."""
    from .tools import ToolError

    if not pieces(text):
        raise ToolError("there is nothing to put in it")
    return {".docx": _word, ".pptx": _slides, ".xlsx": _sheet}[path.suffix.lower()](path.stem, text, old)


def _saved(document) -> bytes:
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# ---- Word ------------------------------------------------------------------------------

def _word(name: str, text: str, old: bytes | None) -> bytes:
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

    found = pieces(text)
    if not old and len(found) > 1 and {k for k, _ in found}.isdisjoint({"title", "head"}) and found[0][0] == "text" and len(found[0][1]) <= LINE:
        found[0] = ("title", found[0][1])
    rows: list[list[str]] = []
    for kind, what in [*found, ("end", "")]:
        if kind == "row":
            rows.append(what)
            continue
        if rows:
            table = doc.add_table(len(rows), max(map(len, rows)), style="Table Grid" if "Table Grid" in styles else None)
            for r, cells in enumerate(rows):
                for c, words in enumerate(cells):
                    _fill(table.cell(r, c).paragraphs[0], f"**{_plain(words)}**" if r == 0 and words else words)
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


def _slides(name: str, text: str, old: bytes | None) -> bytes:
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
    if not old:
        prs.core_properties.author, prs.core_properties.title = "", title
    return _saved(prs)


# ---- Excel -----------------------------------------------------------------------------

_NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,14}|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")  # "007" or a phone number stays text
_SUM = re.compile(r"(=(?:SUM|AVERAGE|MIN|MAX|COUNT)\()([A-Z]{1,2})\d{1,5}:([A-Z]{1,2})\d{1,5}\)", re.I)


def _rows(text: str) -> list[list[str]]:
    lines = [line.strip() for line in _NEVER.sub("", text).splitlines()]
    lines = [line for line in lines if line and not _NOTHING.fullmatch(line) and not line.startswith("#")]
    if any(line.startswith("|") for line in lines):
        return [[_plain(c.strip()) for c in line.strip("|").split("|")] for line in lines]
    return [[c.strip() for c in row] for row in csv.reader(lines, delimiter="\t" if any("\t" in x for x in lines) else ",",
                                                           skipinitialspace=True)]


def _sheet(name: str, text: str, old: bytes | None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from .tools import ToolError

    if old:  # openpyxl drops the charts and pictures of a file it opens
        raise ToolError("I can't add to an Excel file without losing its charts. I can make a new one with everything in it")
    rows = _rows(text)
    if not rows:
        raise ToolError("there are no rows to put in it")
    book = Workbook()
    sheet = book.active
    for r, cells in enumerate(rows, 1):
        for c, said in enumerate(cells, 1):
            cell = sheet.cell(r, c)
            if r > 1 and _NUMBER.fullmatch(said):
                cell.value = float(said.replace(",", "")) if "." in said else int(said.replace(",", ""))
                cell.number_format = "#,##0.00" if "." in said else "#,##0" if "," in said else "General"
            else:
                cell.value, total = said, _SUM.fullmatch(said)
                if not total:  # any other formula could send your numbers somewhere: it stays words
                    cell.data_type = "s"
                elif r == len(rows) and total[2].upper() == total[3].upper() == cell.column_letter and not any(
                        _SUM.fullmatch(row[c - 1]) for row in rows[:-1] if len(row) >= c):
                    # the total under a column is of the whole column: the AI often miscounts the rows
                    cell.value = f"{total[1]}{cell.column_letter}2:{cell.column_letter}{r - 1})"
    if len(rows) > 1:
        for cell in sheet[1]:
            cell.font, cell.fill = Font(bold=True, color=WHITE), PatternFill("solid", fgColor=NAVY)
        sheet.freeze_panes = "A2"
    for c in range(1, sheet.max_column + 1):
        longest = max(len(row[c - 1]) for row in rows if len(row) >= c)
        sheet.column_dimensions[get_column_letter(c)].width = min(60, max(10, longest + 3))
    book.properties.creator, book.properties.title = "", name
    return _saved(book)


# ---- looking again -----------------------------------------------------------------------

def words(path: Path) -> str:
    """All words in the file, read the way Word, PowerPoint or Excel would."""
    kind = path.suffix.lower()
    if kind == ".docx":
        from docx import Document

        doc = Document(str(path))
        said = [p.text for p in doc.paragraphs] + [c.text for t in doc.tables for row in t.rows for c in row.cells]
    elif kind == ".pptx":
        from pptx import Presentation

        said = [s.text_frame.text for slide in Presentation(str(path)).slides for s in slide.shapes if s.has_text_frame]
    else:
        from openpyxl import load_workbook

        book = load_workbook(path)
        said = [str(v) for row in book.active.iter_rows(values_only=True) for v in row if v is not None]
        book.close()
    return "\n".join(said)


def holds(path: Path, text: str) -> bool:
    """The file opens, and everything from the text is in it."""
    if not path.is_file():
        return False
    there = " ".join(words(path).split())
    if path.suffix.lower() == ".xlsx":
        return all(c in there or _NUMBER.fullmatch(c) or _SUM.fullmatch(c) for row in _rows(text) for c in (" ".join(c.split()) for c in row))
    said = [c for kind, what in pieces(text) for c in (what if kind == "row" else [what])]
    return all(" ".join(_plain(c).split()) in there for c in said)
