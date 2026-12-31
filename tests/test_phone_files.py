"""Files between the phone and the PC: a pretend phone over 127.0.0.1, and temporary folders."""

import os
import threading

import pytest
from test_door import Phone, ask, bar, gate, heard, let_in, wait  # noqa: F401  (fixtures and helpers)
from test_overlay import ov, stub_window_manager, wait_until  # noqa: F401

from toby import buddy, core, door, knowledge, living, lock, phone_files, phones, private, semantic, tasks, tools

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


# ---- PC to phone ---------------------------------------------------------------------------------

@pytest.fixture
def mine(bar, folders, monkeypatch):  # noqa: F811
    """The bar with a phone that may get files, the real assistant, and a resume. .answers: what you say to each question."""
    (folders / "Documents" / "Sam_Resume_2030.pdf").write_bytes(PDF * 100_000)
    phones.allow(bar.phone.who, "files", True)
    bar.asked, bar.yes = [], True
    monkeypatch.setattr(bar, "confirm", lambda question: (bar.asked.append(question), bar.yes)[1])
    monkeypatch.setattr(bar.assistant, "events", bar)
    monkeypatch.setattr(bar.assistant, "_handle", lambda text: core.Assistant._handle(bar.assistant, text))
    return bar


def get(b, **last):
    """The phone takes a file. Returns (file message, its bytes)."""
    got = []

    def take():
        head = b.phone.until("file")
        data = b""
        while len(data) < head["size"]:
            part = b.phone.until("part", id=head["id"])
            data += door.base64.urlsafe_b64decode(part["data"] + "==")
        b.phone.send(t="file", id=head["id"], got=True)
        got.append((head, data))
    threading.Thread(target=take, daemon=True).start()
    assert wait_until(b, lambda: got, 10)
    return got[0]


def test_send_me_my_resume(mine):
    ask(mine.phone, "send me my resume")
    head, data = get(mine)
    assert head["name"] == "Sam_Resume_2030.pdf" and head["size"] == len(data) == len(PDF) * 100_000 and head["ask"] == "a1" and data[:8] == PDF[:8]
    said = heard(mine, "said", id="a1")["text"]
    assert said == "Sent Sam_Resume_2030.pdf (1.6 MB) to your phone."
    assert len(mine.asked) == 1 and "Sam_Resume_2030.pdf (1.6 MB) to your phone “iPhone”" in mine.asked[0]


def test_a_no_sends_nothing(mine):
    mine.yes = False
    assert mine.ask("send me my resume")["text"] == "Okay, I won't."


def test_it_says_so_when_the_phone_never_had_all_of_it(mine, monkeypatch):
    monkeypatch.setattr(door, "ARRIVE", 0.2)
    ask(mine.phone, "send me my resume")
    assert "probably doesn't" in heard(mine, "said", id="a1", seconds=10)["text"]


@pytest.fixture
def on_phone(monkeypatch, folders, gate, let_in):  # noqa: F811
    """A task from a phone that may get files, on this thread."""
    phone = let_in("jobs", "ask", "files")
    task = tasks.Task(1, "send me the photo of the garden", afar=True)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    gate.theirs[1] = phone.who, "a1"
    task.phone = phone.who
    return task


def test_never_a_file_you_did_not_name(on_phone, folders):
    file = folders / "Documents" / "passwords.txt"
    file.write_text("x")
    os.utime(file, (1, 1))
    with pytest.raises(tools.ToolError, match="didn't name passwords.txt"):
        phone_files._prepare({"file": "passwords"})
    on_phone.text = "send me passwords.txt"
    assert phone_files._prepare({"file": "passwords"})["to"] == "iPhone"
    on_phone.text = "write a report on black holes and send it to me"
    made = folders / "Documents" / "Space.docx"
    made.write_text("x")
    os.utime(made, (on_phone.created + 5, on_phone.created + 5))
    assert phone_files._prepare({"file": "Space"})["file"] == str(made.resolve())  # just made for it


def test_only_to_the_phone_that_asks_and_only_if_it_may(on_phone, folders):
    (folders / "Documents" / "garden.jpg").write_text("x")
    assert phone_files._prepare({"file": "garden"})["size"] == "1 KB"
    phones.allow(on_phone.phone, "files", False)
    with pytest.raises(tools.ToolError, match="may not get files"):
        phone_files._prepare({"file": "garden"})
    on_phone.afar = False
    with pytest.raises(tools.ToolError, match="ask me there"):
        phone_files._prepare({"file": "garden"})


def test_it_always_asks_and_never_in_private_mode(on_phone, folders, cfg):
    with pytest.raises(ValueError):
        tools.set_permission("send_to_phone", "auto", cfg)
    assert tools.needs_ok("send_to_phone", {"file": "x"}, cfg)
    private.go()
    assert private.refuses("send_to_phone", {"file": "x"})


def test_a_file_that_changed_after_your_yes_stays_here(on_phone, folders):
    file = folders / "Documents" / "garden.jpg"
    file.write_text("x")
    a = phone_files._prepare({"file": "garden"})
    file.write_text("another")
    with pytest.raises(tools.ToolError, match="was changed after"):
        phone_files.send_to_phone(**a)


@pytest.mark.parametrize("words, file", [("send me my resume", "resume"), ("send me the sam resume 2030", "sam resume 2030"), ("send my resume to my phone", "resume"),
                                         ("send me a summary of my resume", ""), ("send me the news", ""), ("send me my resume on whatsapp", ""),
                                         ("send my resume to alex", ""), ("send me a joke", "")])
def test_which_words_need_no_ai(folders, words, file):
    (folders / "Documents" / "Sam_Resume_2030.pdf").write_bytes(PDF)
    (folders / "Documents" / "newsletter.pdf").write_bytes(PDF)
    assert phone_files.understand(words) == file


@pytest.mark.parametrize("afar", [True, False])
def test_the_ai_gets_this_skill_only_for_a_request_from_the_phone(monkeypatch, afar):
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "send me my resume", afar=afar), raising=False)
    offered = tools.relevant({}, "send me my resume")
    assert ("send_to_phone" in [s["function"]["name"] for s in offered]) == afar


@pytest.mark.parametrize("name, needs", [
    *((n, True) for n in ("passwords.txt", "my_password.docx", "myPasswords.txt", "Passwort-Liste.pdf", "passcode.txt", "bank login.xlsx", "credentials.json",
                          "client-secret.json", "token2.txt", "api_key.txt", "apiKey.txt", "recovery codes.pdf", "seed phrase.png", "2fa.txt", "github-backup-codes.txt",
                          ".env", ".env.local", "prod.env", "server.pem", "site.KEY", "me.pfx", "me.p12", "vault.kdbx", "home.ovpn", "box.ppk", "id_rsa", "id_ed25519")),
    *((n, False) for n in ("resume.pdf", "keynote.pptx", "secretary list.docx", "monkey.jpg", "tokenizer notes.txt", "environment.pdf", "blogins.txt", "backup.zip"))])
def test_a_file_for_passwords_or_keys_needs_your_yes_at_the_pc(name, needs):
    assert door.at_pc({"tool": "send_to_phone", "args": {"file": f"C:\\secret\\{name}"}}) == needs


@pytest.mark.parametrize("afar", [True, False])
def test_from_the_phone_nobody_reads_or_passes_on_a_file_with_passwords(monkeypatch, folders, afar):
    secret = folders / "Documents" / "passwords.txt"
    secret.write_text("bank: made-up")
    (folders / "Documents" / "menu.txt").write_text("soup")
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "what's in passwords", afar=afar), raising=False)
    monkeypatch.setattr(semantic, "available", lambda: True)
    monkeypatch.setattr(knowledge, "search", lambda query, where: [(0.9, {"path": str(secret), "text": "bank: made-up"})])

    def of(skill, **args):  # each skill finds its file itself, or in its prepare
        t = tools.TOOLS[skill]
        try:
            return str(t["prepare"](args) if t.get("prepare") else t["fn"](**args))
        except tools.ToolError as exc:
            return f"error: {exc}"

    assert "soup" in of("ask_file", file="menu.txt", question="?")
    assert ("made-up" in of("ask_file", file="passwords.txt", question="?")) != afar
    assert ("made-up" in of("ask_file", file=str(secret), question="?")) != afar
    assert ("made-up" in of("search_knowledge", query="bank")) != afar
    assert ("looks like it holds passwords" in of("convert_file", file="passwords.txt", to="pdf")) == afar
    if afar:  # at the PC it would go on and open WhatsApp
        assert "looks like it holds passwords" in of("send_file", file="passwords.txt", to="Sam")
    assert bool(tools.TOOLS["open_path"]["confirm"]({"path": str(secret)})) == afar  # and open_path always asks at the PC: door.AT_PC


def test_a_summary_of_a_folder_leaves_passwords_out(folders):
    (folders / "Documents" / "passwords.txt").write_text("bank: made-up")
    (folders / "Documents" / "menu.txt").write_text("soup")
    said = living._folder(str(folders / "Documents"), folders / "none")[1]
    assert "soup" in said and "made-up" not in said
