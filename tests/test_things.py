"""What "it" is: files of one job, of two at once, and versions of a file. Word is pretend."""

import os
import sys
import time
from types import SimpleNamespace as NS

import pytest
from test_filework import docs  # noqa: F401  (a fixture)
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import brain, buddy, config, filework, private, tasks, things, tools, winapi, work


@pytest.fixture(autouse=True)
def nothing_yet(monkeypatch):
    monkeypatch.setattr(things, "_things", [])


@pytest.fixture
def job(monkeypatch):
    """job(3, began) makes this thread work for that task."""
    def use(n, began=0.0, text="x"):
        task = tasks.Task(n, text, started=began or time.time())
        monkeypatch.setattr(tasks._local, "task", task, raising=False)
        return task
    return use


@pytest.fixture
def resumes(docs, monkeypatch):  # noqa: F811
    for name, age in (("resume_2024.docx", 900), ("resume_new.docx", 5), ("resume_2025.docx", 400)):
        (docs / name).write_bytes(b"x")
        os.utime(docs / name, (time.time() - age * 86400,) * 2)
    return docs


def test_the_latest_comes_first_with_its_day(resumes, assistant):
    said = assistant.run_tool("find_files", {"name": "resume"}).splitlines()
    assert [os.path.basename(p) for p in said[:3]] == ["resume_new.docx", "resume_2025.docx", "resume_2024.docx"]
    assert said[3].startswith("(newest first, changed: ") and len(said) == 4
    with pytest.raises(tools.ToolError, match="several files match"):
        filework.find("resume")  # the last line isn't taken for a file


def test_the_whole_resume_talk(resumes, assistant, monkeypatch, job):
    monkeypatch.setattr(filework, "_by_word", lambda path, target: target.write_bytes(b"%PDF-1.7"))
    job(1, text="find my latest resume")
    assistant.run_tool("find_files", {"name": "resume"})
    job(2, text="make it a pdf")
    assert "resume_new.docx (changed" in things.for_prompt()
    assistant.cfg["write_actions"] = "auto"
    assert "resume_new.pdf" in assistant.run_tool("convert_file", {"file": str(resumes / "resume_new.docx"), "to": "pdf"})
    assert buddy.actions()[-1]["checked"] is True
    job(3, text="no, use the previous version")
    said = things.for_prompt()
    assert said.index("the versions before it: ") < said.index("made ") and "before, for “make it a pdf”: made" in said
    assert "resume_2025.docx" in said and "Two jobs" not in said
    assert buddy.undo()[1] and not (resumes / "resume_new.pdf").exists()


def test_two_jobs_at_once_never_see_each_others_things(job, monkeypatch):
    now = time.time()
    for at, n, name in ((-50, 1, "tax.pdf"), (-40, 2, "song.docx"), (-30, 1, "tax2.pdf")):
        things._things.append(things.Thing(now + at, n, f"job {n}", f"opened C:\\x\\{name}"))
    job(1, now - 60)
    assert "tax2.pdf" in things.for_prompt() and "song" not in things.for_prompt()
    job(2, now - 45)
    assert "song.docx" in things.for_prompt() and "tax2" not in things.for_prompt()
    job(3, now)
    assert "could be a thing of either, ask which one" in things.for_prompt()


def test_old_and_private_things_are_not_used(job, monkeypatch):
    things._things.append(things.Thing(time.time() - things.WHILE - 1, 1, "x", "opened C:\\x\\a.pdf"))
    assert things.for_prompt() == ""
    private.go()
    things.note("open_path", {}, "asked Windows to open C:\\x\\b.pdf")
    assert len(things._things) == 1 and things.for_prompt() == ""


def test_what_am_i_working_on(monkeypatch, assistant):
    monkeypatch.setattr(tools, "current_window", lambda: winapi.Window(1, "*report.docx - Word", "WINWORD.EXE"))
    monkeypatch.setattr(work, "_session", work.Session("C:/x/band", goal="finish the demo"))
    assert assistant.handle("What am I working on?")[0].endswith("report.docx. Project: band, goal: finish the demo.")


def test_the_file_in_front_goes_to_the_ai_only_when_you_allow_it(monkeypatch, cfg):
    monkeypatch.setattr(tools, "current_window", lambda: winapi.Window(1, "report.docx - Word", "WINWORD.EXE"))
    assert "report" not in brain.in_front(cfg)
    assert "It shows the file “report.docx”" in brain.in_front({**cfg, "context": True})
    monkeypatch.setattr(tools, "current_window", lambda: winapi.Window(1, "My bank - Google Chrome", "chrome.exe"))
    assert "bank" not in brain.in_front({**cfg, "context": True})


def word(monkeypatch, **is_):
    doc = NS(ExportAsFixedFormat=lambda out, kind: open(out, "wb").write(b"%PDF-1"), Close=lambda save: None)
    app = NS(Visible=False, Documents=NS(Count=0, Open=lambda *a: did.append(a) or doc), Quit=lambda save: did.append("quit"))
    vars(app).update(is_)
    did = []
    monkeypatch.setitem(sys.modules, "comtypes.client", NS(CreateObject=lambda name, dynamic: app))
    return did, app


def test_word_makes_the_pdf_unseen_and_yours_is_left_alone(resumes, monkeypatch):
    did, app = word(monkeypatch)
    said = filework.convert_file("resume_new", "pdf")
    assert (resumes / "resume_new.pdf").read_bytes() == b"%PDF-1" and "untouched" in said
    assert did == [(str(resumes / "resume_new.docx"), False, True, False), "quit"] and app.AutomationSecurity == 3
    did, app = word(monkeypatch, Visible=True)
    with pytest.raises(tools.ToolError, match="Word is busy"):
        filework.convert_file("resume_2025", "pdf")
    assert did == [] and not (resumes / "resume_2025.pdf").exists()


def test_settings(hud_ov):  # noqa: F811
    hud_ov._show_settings("Context")
    hud_ov._set_context(True)
    assert config.load()["context"] is True
