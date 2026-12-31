"""Jobs on whole files, only ever inside pytest's temporary folder, on pictures made here."""

import os
import time

import pytest
from PIL import Image

from toby import buddy, filework, semantic, tidy, tools


@pytest.fixture
def docs(tmp_path, monkeypatch):
    folder = tmp_path / "Documents"
    folder.mkdir()
    monkeypatch.setattr(tools, "known_folder", lambda name: folder if tools._normal(name) == "documents" else None)

    def no_model(texts):
        raise semantic.SemanticUnavailable

    monkeypatch.setattr(semantic, "embed", no_model)
    return folder


def test_a_short_file_is_read_whole_and_a_long_one_by_the_question(docs, assistant):
    (docs / "bill.txt").write_text("Total due: 1,840")
    assert "Total due: 1,840" in assistant.run_tool("ask_file", {"file": "bill", "question": "how much?"})
    filler = "\n\n".join(f"Paragraph {i} about gardens and rivers. " * 12 for i in range(60))
    (docs / "contract.txt").write_text(filler + "\n\nThe notice period is ninety days.\n\n" + filler)
    said = filework.ask_file("contract.txt", "what is the notice period?")
    assert "ninety days" in said and len(said) < 5000


def test_which_file(docs, tmp_path):
    (docs / "a").mkdir()
    for name in ("report.txt", "a/report.txt", "photo.xyz", "empty.txt"):
        (docs / name).write_text("" if "empty" in name else "x")
    with pytest.raises(tools.ToolError, match="which one"):
        filework.find("report")
    assert filework.find(str(docs / "report.txt")).name == "report.txt"
    (tmp_path / "secret.txt").write_text("x")
    for path in (str(tmp_path / "secret.txt"), str(docs / ".." / "secret.txt")):
        with pytest.raises(tools.ToolError, match="your own folders"):
            filework.find(path)
    for name, why in (("nothing", "couldn't find"), (str(docs / "a"), "a folder")):
        with pytest.raises(tools.ToolError, match=why):
            filework.find(name)
    for name, why in (("photo.xyz", "I can read"), ("empty", "no text")):
        with pytest.raises(tools.ToolError, match=why):
            filework.ask_file(name, "?")


def test_convert_makes_a_new_file_and_undo_removes_only_that(docs, assistant):
    Image.new("RGBA", (40, 20), (0, 0, 0, 0)).save(docs / "logo.png")
    (docs / "logo.jpg").write_bytes(b"another file")
    before = (docs / "logo.png").read_bytes()
    assert "logo (2).jpg" in assistant.run_tool("convert_file", {"file": "logo.png", "to": "jpg"})
    with Image.open(docs / "logo (2).jpg") as made:
        assert made.format == "JPEG" and made.getpixel((5, 5)) == (255, 255, 255)  # see-through became white
    assert (docs / "logo.jpg").read_bytes() == b"another file" and (docs / "logo.png").read_bytes() == before
    assert buddy.undo()[1] and sorted(p.name for p in docs.iterdir()) == ["logo.jpg", "logo.png"]


def test_every_picture_kind_and_text(docs):
    Image.new("P", (8, 8)).save(docs / "p.gif")
    for to, starts in (("jpg", b"\xff\xd8"), ("png", b"\x89PNG"), ("webp", b"RIFF"), ("pdf", b"%PDF")):
        filework.convert_file("p.gif", to)
        assert (docs / f"p.{to}").read_bytes().startswith(starts)
    for file, to in (("p.gif", "txt"), ("p.jpg", "jpg")):
        with pytest.raises(tools.ToolError):
            filework.convert_file(file, to)
    with pytest.raises(tools.ToolError, match="no text"):  # a PDF that is only a picture
        filework.convert_file("p.pdf", "txt")
    assert not (docs / "p.txt").exists()


def test_a_damaged_picture_leaves_nothing_behind(docs):
    (docs / "bad.png").write_bytes(b"not a picture")
    with pytest.raises(tools.ToolError, match="damaged"):
        filework.convert_file("bad.png", "jpg")
    assert [p.name for p in docs.iterdir()] == ["bad.png"]


def test_photos_by_the_date_they_were_taken(docs, assistant):
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = "2024:07:19 10:00:00"
    Image.new("RGB", (8, 8), "red").save(docs / "beach.jpg", exif=exif)
    Image.new("RGB", (8, 8), "blue").save(docs / "screenshot.png")
    (docs / "letter.txt").write_text("x")
    old = time.time() - 2 * tidy.RECENT
    for p in docs.iterdir():
        os.utime(p, (old, old))
    assert "moved 1 file" in assistant.run_tool("tidy_folder", {"folder": "documents", "by": "photo date"})
    assert sorted(p.name for p in docs.iterdir()) == ["2024-07", "letter.txt", "screenshot.png"]
    assert buddy.undo()[1] and (docs / "beach.jpg").exists()


def test_excel_and_powerpoint_are_read(docs):
    from openpyxl import Workbook
    from pptx import Presentation

    book = Workbook()
    for row in (["Cost", "Rupees"], ["Rent", 9000], [None, None], ["Total", "=SUM(B2:B2)"]):
        book.active.append(row)
    book.create_sheet("Notes").append(["paid by Sam"])
    book.create_sheet("Empty")
    book.save(docs / "budget.xlsx")
    said = filework.ask_file("budget.xlsx", "how much?")
    assert "Cost | Rupees\nRent | 9000\nTotal | =SUM(B2:B2)\n\nSheet Notes:\npaid by Sam" in said and "Empty" not in said
    show = Presentation()
    show.slides.add_slide(show.slide_layouts[0]).shapes.title.text = "Lamps"
    show.save(docs / "demo.pptx")
    assert "Slide 1:\nLamps" in filework.ask_file("demo.pptx", "?")
    (docs / "broken.xlsx").write_bytes(b"not a sheet")
    with pytest.raises(tools.ToolError, match="no text"):
        filework.ask_file("broken.xlsx", "?")
