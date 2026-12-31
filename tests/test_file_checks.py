"""A file is only "checked" when it holds exactly what it should: the words being somewhere in it proves nothing."""

import os

import pytest

from toby import config, living, office, tools, verify
from toby.core import Assistant


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    return tmp_path


def doc(action, name, text):
    verify.forget()
    tools.desktop_doc(action, name, text)


def nothing_written(monkeypatch):
    monkeypatch.setattr(config, "write_file", lambda path, data, **_: None)


@pytest.fixture
def approved(request):
    """(name of the file, a text to put in twice): a sheet has the names of its columns on top."""
    return request.param, "| State | Count |\n| Approved | 5 |" if request.param.endswith(".xlsx") else "Approved"


EVERY_KIND = pytest.mark.parametrize("approved", ["plan.txt", "plan.docx", "plan.xlsx", "plan.pptx"], indirect=True)


@EVERY_KIND
def test_a_second_append_that_does_nothing_is_not_confirmed(desktop, monkeypatch, approved):
    doc("create", *approved)
    assert verify.run() == [True]
    monkeypatch.setattr(tools, "_added", (None, "", 0, 0.0))
    nothing_written(monkeypatch)
    doc("append", *approved)
    assert verify.run() == [False]


@EVERY_KIND
def test_a_maker_that_leaves_your_text_out_is_not_confirmed(desktop, monkeypatch, approved):
    name, text = approved
    if name.endswith(".txt"):
        return
    doc("create", name, text)
    monkeypatch.setattr(tools, "_added", (None, "", 0, 0.0))
    monkeypatch.setattr(office, "make", lambda path, text, old, picture: old + b"\0")  # the file changed, but the text isn't in it again
    doc("append", name, text)
    assert verify.run() == [None]


@pytest.mark.parametrize("name", ["plan.txt", "plan.docx"])
def test_a_replace_that_does_nothing_is_not_confirmed(desktop, monkeypatch, name):
    doc("create", name, "Approved, and much more")
    nothing_written(monkeypatch)
    doc("replace", name, "Approved")
    assert verify.run() == [False]


@EVERY_KIND
def test_the_same_words_twice_is_twice(desktop, monkeypatch, approved):
    doc("create", *approved)
    monkeypatch.setattr(tools, "_added", (None, "", 0, 0.0))
    doc("append", *approved)
    assert verify.run() == [True]
    path = desktop / approved[0]
    there = path.read_text("utf-8") if path.suffix == ".txt" else office.words(path)
    assert there.count("Approved") == 2


@pytest.mark.parametrize("old, new", [
    (b"", b"more"), (b"one\n", b"one\nmore"), (b"one", b"one\nmore"), (b"one\r\n", b"one\r\nmore"), (b"one\r\ntwo", b"one\r\ntwo\r\nmore"),
    ("नमस्ते ☕\n".encode(), "नमस्ते ☕\nmore".encode()), (b"  kept  \n\n", b"  kept  \n\nmore"), (b"\xef\xbb\xbfone\n", b"\xef\xbb\xbfone\nmore")])
def test_an_append_keeps_every_byte_and_the_files_own_line_ends(desktop, old, new):
    (desktop / "plan.txt").write_bytes(old)
    doc("append", "plan.txt", "more")
    end = b"\r\n" if b"\r\n" in old else b"\n" if b"\n" in old else os.linesep.encode()
    assert (desktop / "plan.txt").read_bytes() == (new if b"\n" in old or not old else b"one" + end + b"more") + end
    assert verify.run() == [True]


def test_spaces_that_mean_something_stay_and_count(desktop):
    doc("create", "code.txt", "if x:\n    y = 1  \n\n\nend")
    assert verify.run() == [True]
    assert (desktop / "code.txt").read_text("utf-8") == "if x:\n    y = 1  \n\n\nend\n"
    doc("create", "code2.txt", "if x:\n    y = 1")
    (desktop / "code2.txt").write_text("if x: y = 1", "utf-8")  # the same words, another meaning
    assert verify.run() == [None]


def test_a_file_that_changes_meanwhile_is_not_overwritten(desktop, monkeypatch):
    path = desktop / "plan.txt"
    path.write_text("mine", "utf-8")
    real = tools._joined
    monkeypatch.setattr(tools, "_joined", lambda *a: (path.write_text("mine, and newer", "utf-8"), real(*a))[1])
    with pytest.raises(tools.ToolError, match="changed"):
        doc("append", "plan.txt", "yours")
    assert path.read_text("utf-8") == "mine, and newer" and verify.run() == []


def test_a_word_file_that_changes_meanwhile_is_not_overwritten(desktop, monkeypatch):
    doc("create", "plan.docx", "mine")
    path, real = desktop / "plan.docx", office.make
    monkeypatch.setattr(office, "make", lambda *a: (path.write_bytes(b"newer"), real(*a))[1])
    with pytest.raises(tools.ToolError, match="changed"):
        doc("replace", "plan.docx", "yours")
    assert path.read_bytes() == b"newer"


def test_somebody_else_wrote_right_after_so_he_cannot_tell(desktop):
    doc("create", "plan.txt", "mine")
    (desktop / "plan.txt").write_text("mine, and yours", "utf-8")
    assert verify.run() == [None]


def test_a_full_disk_leaves_the_old_file_whole(desktop, monkeypatch):
    path = desktop / "plan.txt"
    path.write_text("mine", "utf-8")
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError(28, "no space left")))
    with pytest.raises(OSError):
        doc("append", "plan.txt", "yours")
    assert path.read_text("utf-8") == "mine" and verify.run() == [] and [p.name for p in desktop.iterdir()] == ["plan.txt"]


def test_a_note_you_have_already_is_only_confirmed_when_it_is_there_twice(monkeypatch):
    tools.notes("add", "buy milk")
    assert verify.run() == [True]
    monkeypatch.setattr(config, "write_file", lambda path, data, **_: None)
    tools.notes("add", "buy milk")
    assert verify.run() == [False]


@pytest.mark.parametrize("name", ["plan.txt", "plan.docx"])
def test_a_file_you_change_while_he_asks_is_left_alone(desktop, cfg, events, monkeypatch, name):
    doc("create", name, "mine")
    monkeypatch.setattr(events, "confirm", lambda question: (desktop / name).write_bytes(b"mine, and newer") > 0)
    assert "changed" in Assistant(cfg, events).run_tool("desktop_doc", {"action": "replace", "name": name, "text": "yours"})
    assert (desktop / name).read_bytes() == b"mine, and newer"


def test_a_living_summary_that_was_not_written_is_not_confirmed(tmp_path):
    item, path = {"id": "abcd1234"}, tmp_path / "news.md"
    item["made"] = living.add_part(path, item["id"], "old news")
    assert living._is_written(path, item)
    item["made"] = living._hash("new news")  # what he meant to write, but the file still has the old one
    assert not living._is_written(path, item)
