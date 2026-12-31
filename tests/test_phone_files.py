"""Files from the phone: a pretend phone over 127.0.0.1, and temporary folders."""

import os

import pytest
from test_door import Phone, ask, bar, gate, heard, let_in, wait  # noqa: F401  (fixtures and helpers)
from test_overlay import ov, stub_window_manager, wait_until  # noqa: F401

from toby import buddy, door, lock, phone_files, phones, tools

PDF = b"%PDF-1.7 made up"


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    for name in ("Downloads", "Documents"):
        (tmp_path / name).mkdir(exist_ok=True)
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path / name.capitalize() if name.lower() in ("downloads", "documents") else None)
    return tmp_path


@pytest.fixture
def into(folders):
    return folders / "Downloads" / phone_files.FOLDER


def offer(phone, name="report.pdf", data=PDF, id="f1", **more):
    phone.send(**{"t": "file", "id": id, "name": name, "size": len(data), **more})


def parts(phone, data=PDF, id="f1", size=door.PART):
    for i, at in enumerate(range(0, len(data), size)):
        phone.send(t="part", id=id, i=i, data=lock.to_text(data[at:at + size]))


@pytest.fixture
def sender(let_in):  # noqa: F811
    """A phone that you let send files before."""
    phone = let_in("files")
    phones.change(phone.who, sends=True)
    return phone


# ---- phone to PC ---------------------------------------------------------------------------------

def test_the_first_file_needs_your_yes_at_the_pc_and_the_next_ones_do_not(gate, let_in, into):  # noqa: F811
    phone = let_in("files")
    offer(phone)
    assert wait(lambda: gate.posted and gate.posted[-1][0] == "phone_file")
    _, who, name, size, answer = gate.posted[-1]
    assert (who, name, size) == ("iPhone", "report.pdf", "1 KB") and not into.exists()
    answer(True)
    assert phone.until("file", id="f1")["ready"] is True
    parts(phone, size=5)
    assert phone.until("file", id="f1")["saved"] == "report.pdf" and (into / "report.pdf").read_bytes() == PDF
    offer(phone, id="f2")
    assert phone.until("file", id="f2")["ready"]
    parts(phone, id="f2")
    assert phone.until("file", id="f2")["saved"] == "report (2).pdf"  # never over the one that is there
    assert len([p for p in gate.posted if p[0] == "phone_file"]) == 1
    assert "sent a file" in [d["what"] for d in phones.did()] and "report" not in str(phones.did())


def test_your_no_keeps_it_out_and_is_not_a_yes_for_later(gate, let_in, into):  # noqa: F811
    phone = let_in("files")
    offer(phone)
    assert wait(lambda: gate.posted)
    gate.posted[-1][-1](False)
    assert phone.until("error", id="f1")["text"] == "Your PC said no."
    gate.posted[-1][-1](True)  # too late
    parts(phone)
    offer(phone, id="f2")
    assert wait(lambda: len(gate.posted) == 2) and not into.exists()


def test_parts_without_a_yes_are_not_taken(gate, let_in, into):  # noqa: F811
    phone = let_in("files")
    offer(phone)
    parts(phone)
    assert "mixed up" in phone.until("error", id="f1")["text"]
    assert wait(lambda: ("phone_gone", gate.posted[0][-1]) in gate.posted) and not into.exists()  # the question goes too


def test_the_question_goes_when_the_phone_does_or_nobody_answers(gate, let_in, monkeypatch):  # noqa: F811
    phone = let_in("files")
    offer(phone)
    assert wait(lambda: gate.posted)
    phone.ws.close()
    assert wait(lambda: gate.posted[-1][0] == "phone_gone")
    gate.posted[0][-1](True)
    assert not phones.known()[phone.who].get("sends")
    monkeypatch.setattr(door, "ASK_SECONDS", 0.05)
    late = let_in("files")
    offer(late)
    assert late.until("error", id="f1")


def test_without_the_right_no_file_comes_in(gate, let_in):  # noqa: F811
    phone = let_in("jobs", "ask")
    offer(phone)
    assert "may not do that" in phone.until("error", id="f1")["text"] and not gate.posted


@pytest.mark.parametrize("name", ["run.exe", "a.pdf.lnk", "script.PS1", "x.bat", "x.docm", "page.html", "x.url", "x.iso", "noending", "", "...pdf", "report.pdf:x.exe", "x.pdf\u202eexe.scr"])
def test_what_can_run_is_refused(sender, into, name):
    offer(sender, name)
    assert "I don't take" in sender.until("error", id="f1")["text"] and not into.exists()


@pytest.mark.parametrize("name, here", [
    ("..\\..\\Desktop\\a.pdf", "a.pdf"), ("/etc/x/b.txt", "b.txt"), ("CON.txt", "_CON.txt"), ("a<b>:c?.png", "abc.png"), ("  .hidden.txt", "hidden.txt"),
    ("a\nb\u202e.jpg", "ab.jpg"), ("x" * 300 + ".pdf", "x" * 100 + ".pdf"), ("Übung 1.docx", "Übung 1.docx")])
def test_a_safe_name(name, here):
    assert phone_files.safe_name(name) == here


def test_a_program_with_another_name_is_not_kept(sender, into):
    offer(sender, data=b"MZ\x90\0")
    sender.until("file", ready=True)
    parts(sender, b"MZ\x90\0")
    assert "is a program" in sender.until("error", id="f1")["text"] and not into.exists()


@pytest.mark.parametrize("size, says", [(phone_files.BIGGEST + 1, "over 25 MB"), (0, "empty"), (-1, "empty"), ("9", "couldn't read"), (True, "couldn't read")])
def test_a_size_that_does_not_fit(sender, size, says):
    offer(sender, size=size)
    assert says in sender.until("error")["text"]


@pytest.mark.parametrize("wrong", [{"i": 1}, {"i": "0"}, {"data": "!"}, {"data": ""}, {"data": lock.to_text(PDF + b"more")}])
def test_a_wrong_part_ends_it(sender, into, wrong):
    offer(sender)
    sender.until("file", ready=True)
    sender.send(**{"t": "part", "id": "f1", "i": 0, "data": lock.to_text(PDF), **wrong})
    assert "mixed up" in sender.until("error", id="f1")["text"]
    parts(sender)
    sender.send(t="ping")
    sender.until("pong")
    assert not into.exists()


def test_a_big_one_is_not_too_many_messages_and_a_file_sent_twice_is_kept_once(sender, into):
    data = os.urandom(70_000)
    offer(sender, "photo.jpg", data)
    sender.until("file", ready=True)
    parts(sender, data, size=1000)
    assert sender.until("file", id="f1", saved="photo.jpg") and (into / "photo.jpg").read_bytes() == data
    offer(sender, "photo.jpg", data)  # the phone never heard that it was there
    assert sender.until("file", id="f1")["saved"] == "photo.jpg" and len(list(into.iterdir())) == 1


def test_it_is_marked_like_a_download_and_can_be_undone(into):
    path = phone_files.save("a.docx", PDF, "iPhone")
    with open(f"{path}:Zone.Identifier") as mark:
        assert "ZoneId=3" in mark.read()
    assert buddy.actions()[-1]["what"] == "saving a.docx from iPhone"
    assert buddy.undo()[1] and not path.exists()


def test_a_full_disk_leaves_nothing_half(into, monkeypatch):
    monkeypatch.setattr(phone_files, "open", lambda *a, **k: (into.joinpath("a.pdf").touch(), (_ for _ in ()).throw(OSError("full")))[1], raising=False)
    with pytest.raises(tools.ToolError, match="disk full"):
        phone_files.save("a.pdf", PDF, "iPhone")
    assert not list(into.iterdir())


def test_the_question_on_the_bar(ov, monkeypatch):  # noqa: F811
    from test_overlay import texts

    from toby import overlay

    monkeypatch.setattr(ov, "_come_by", lambda: None)
    press, said, before = {}, [], []
    real = overlay.Chip
    monkeypatch.setattr(overlay, "Chip", lambda parent, label, command, **k: (press.update({label: command}), real(parent, label, command, **k))[1])
    ov._on_phone_new("iPad", "1234", before.append)
    ov._on_phone_file("iPhone", "report.pdf", "2.0 MB", said.append)
    assert before == [None]  # one at a time
    assert "“iPhone” wants to send you report.pdf (2.0 MB). May it?" in texts(ov)
    press["Yes"]()
    assert said == [True] and not ov.phone_question
