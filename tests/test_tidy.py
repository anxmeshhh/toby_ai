"""Tidying folders, only ever inside pytest's temporary folder."""

import os
import time

import pytest

from toby import buddy, tidy, tools

OLD = time.mktime((2026, 3, 5, 12, 0, 0, 0, 0, -1))


@pytest.fixture
def downloads(tmp_path, monkeypatch):
    folder = tmp_path / "Downloads"
    folder.mkdir()
    monkeypatch.setattr(tools, "known_folder", lambda name: folder if tools._normal(name) == "downloads" else None)
    return folder


def put(folder, name, text="x", when=OLD):
    path = folder / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    os.utime(path, (when, when))
    return path


def tree(folder):
    return {str(p.relative_to(folder)).replace("\\", "/"): p.read_text() for p in folder.rglob("*") if p.is_file()}


def fill(folder):
    put(folder, "cat.JPG", "cat")
    put(folder, "report.pdf", "same")
    put(folder, "report (1).pdf", "same")
    put(folder, "other.pdf", "diff")  # the same size as the report, but not the same file
    put(folder, "strange.xyz", "?")
    put(folder, "empty1.txt", "")
    put(folder, "empty2.txt", "")
    put(folder, "Pictures/cat.JPG", "an older cat")


def test_it_asks_once_moves_and_undo_brings_everything_back(downloads, assistant, events):
    fill(downloads)
    before = tree(downloads)
    events.allow = False
    assert "declined" in assistant.run_tool("tidy_folder", {}) and tree(downloads) == before
    question = events.log[-1][1] if events.log[-1][0] == "confirm" else next(e[1] for e in events.log if e[0] == "confirm")
    assert "6 files" in question and "4 to Documents" in question and "1 exact copy to" in question
    assert "nothing is deleted" in question and "can't undo" not in question

    events.allow = True
    assert "moved 6 files" in assistant.run_tool("tidy_folder", {})
    after = tree(downloads)
    assert after == {"Pictures/cat (2).JPG": "cat", "Pictures/cat.JPG": "an older cat", "Documents/report.pdf": "same",
                     "Documents/other.pdf": "diff", "Documents/empty1.txt": "", "Documents/empty2.txt": "",
                     "Review before deleting/report (1).pdf": "same", "strange.xyz": "?"}
    assert buddy.undo()[1] and tree(downloads) == before
    assert sorted(p.name for p in downloads.iterdir() if p.is_dir()) == ["Pictures"]  # its own folders are gone again


def test_by_month(downloads):
    put(downloads, "strange.xyz")
    assert [str(to.relative_to(downloads)) for _, to in tidy.plan(downloads, "month")] == ["2026-03\\strange.xyz"]


def test_files_in_use_shortcuts_and_hidden_ones_stay(downloads):
    put(downloads, "new.pdf", when=time.time())
    for name in ("Game.lnk", "film.mp4.crdownload", ".secret.txt", "~$letter.docx"):
        put(downloads, name)
    hidden = put(downloads, "desktop.txt")
    os.system(f'attrib +h "{hidden}"')
    with pytest.raises(tools.ToolError, match="already tidy"):
        tidy._prepare({})


def test_only_your_own_folders_and_never_a_code_project(downloads, tmp_path):
    for folder in (str(tmp_path), "C:\\Windows", str(downloads / ".."), str(downloads / "missing")):
        with pytest.raises(tools.ToolError):
            tidy._folder(folder)
    (downloads / "app" / ".git").mkdir(parents=True)
    (downloads / "app" / "src").mkdir()
    with pytest.raises(tools.ToolError, match="code project"):
        tidy._folder(str(downloads / "app" / "src"))
    assert tidy._folder("downloads") == downloads.resolve()


def test_a_file_that_appeared_since_is_never_replaced(downloads):
    put(downloads, "cat.jpg", "cat")
    args = tidy._prepare({})
    put(downloads, "Pictures/cat.jpg", "just arrived")
    with pytest.raises(tools.ToolError, match="none of the files"):
        tidy.tidy_folder(**{k: v for k, v in args.items() if k == "moves"})
    assert tree(downloads) == {"cat.jpg": "cat", "Pictures/cat.jpg": "just arrived"}


def test_undo_says_what_it_could_not_put_back(downloads, assistant):
    put(downloads, "a.pdf", "a")
    put(downloads, "b.pdf", "b")
    assistant.run_tool("tidy_folder", {})
    put(downloads, "a.pdf", "a new one")
    said, ok = buddy.undo()
    assert not ok and "1 of 2 files" in said
    assert tree(downloads) == {"a.pdf": "a new one", "b.pdf": "b", "Documents/a.pdf": "a"}
