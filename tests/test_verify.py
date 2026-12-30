"""Did it really happen? Toby looks again after a change."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import os
import time

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import buddy, hud, tasks, tools, verify


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path if name in ("desktop", "documents", "downloads") else None)
    return tmp_path


@pytest.fixture
def did(ov, monkeypatch):
    """did(tool, args) runs a step in a task of the real bar; returns the task's last step."""
    task = tasks.Task(1, "x", status="running", started=1.0)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    monkeypatch.setattr(ov, "confirm", lambda question: True)

    def run(name, /, **args):
        ov.assistant.run_tool(name, args)
        return task.steps[-1]

    run.task = task
    return run


@pytest.mark.parametrize("found, outcome", [(True, [True]), (False, [False]), (None, [None])])
def test_three_outcomes_and_only_once(found, outcome):
    verify.later(lambda: found)
    assert verify.run() == outcome and verify.run() == []


def test_a_check_that_breaks_cannot_tell():
    verify.later(lambda: 1 / 0)
    assert verify.run() == [None]


def test_documents_and_notes_are_looked_at_again(did, desktop):
    assert did("desktop_doc", action="create", name="ideas", text="a lamp\n\nand  a rug")[1:] == [True, "", True]
    assert did("desktop_doc", action="append", name="ideas", text="two\r\nlines")[3] is True
    assert did("desktop_doc", action="replace", name="ideas", text="new")[3] is True
    assert did("notes", action="add", text="buy milk")[3] is True
    assert len(did("notes", action="read")) == 3  # nothing changed, nothing to check


def test_a_file_that_vanished_is_noticed(did, desktop, monkeypatch):
    real = tools._undo_file

    def gone(path, before):  # e.g. a sync program or virus scanner took it away
        real(path, before)
        path.unlink()

    monkeypatch.setattr(tools, "_undo_file", gone)
    assert did("desktop_doc", action="create", name="ideas", text="a lamp")[3] is False


def test_a_picture_and_a_tidied_folder(did, desktop, monkeypatch):
    from PIL import Image

    Image.new("RGB", (4, 4)).save(desktop / "cat.png")
    step = did("convert_file", file=str(desktop / "cat.png"), to="jpg")
    assert step[1:] == [True, "", True], step
    for f in desktop.iterdir():
        os.utime(f, (1e9, 1e9))  # it leaves fresh files alone
    step = did("tidy_folder", folder=str(desktop), by="type")
    assert step[1:] == [True, "", True], step


def test_a_failed_step_leaves_no_check_for_the_next(did, desktop, monkeypatch):
    def broken():
        verify.later(lambda: True)
        raise tools.ToolError("no")

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", broken)
    assert did("system_status")[1] is False
    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", lambda: "fine")
    assert len(did("system_status")) == 3


def test_toby_says_it_with_the_answer(did, desktop, monkeypatch):
    t = did.task
    t.reply, t.started = "I made it.", time.time()
    assert buddy.finished(t) == "I made it."
    did("desktop_doc", action="create", name="ideas.txt", text="a lamp")
    assert buddy.finished(t) == "I made it. Checked: it worked."
    did("notes", action="add", text="milk")
    assert buddy.finished(t) == "I made it. Checked: all 2 worked."
    monkeypatch.setattr(verify, "file_is", lambda path, new, before: False)
    did("desktop_doc", action="append", name="ideas.txt", text="more")
    assert buddy.finished(t) == "I looked again, and it didn't work: adding to 'ideas.txt' on your Desktop."
    t.steps[-1][3] = None  # someone else wrote in it since, so he can't tell
    assert buddy.finished(t) == "I made it. I couldn't confirm this: adding to 'ideas.txt' on your Desktop."


def test_the_ai_hears_when_it_is_not_sure(did, ov, desktop, monkeypatch):
    note = {"action": "add", "text": "milk"}
    for found, heard in ((True, "saved" + verify.SEEN), (False, verify.not_there("saving a note")), (None, "saved" + verify.NOT_SURE)):
        monkeypatch.setattr(verify, "file_is", lambda path, new, before, found=found: found)
        assert ov.assistant._ai_step("notes", note) == heard
    monkeypatch.setattr(verify, "file_is", lambda path, new, before: True)
    assert ov.assistant.run_tool("notes", note) == "saved"  # these words are only for the AI


def test_the_ai_hears_when_nobody_looked(ov, desktop, pc, monkeypatch):
    step = ov.assistant._ai_step
    monkeypatch.setattr(ov, "confirm", lambda question: True)
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: "asked it to close")
    assert step("close_app", {"name": "notepad"}) == "asked it to close" + verify.UNSEEN
    assert "note:" not in step("media_keys", {"action": "volume_up"})  # you hear that yourself
    assert "note:" not in step("notes", {"action": "read"})
    assert "note:" not in step("open_path", {"path": "nowhere"})  # an error says enough


def test_the_badge_on_finished_tasks(hud_ov):
    def seen(*outcomes, status="done"):
        hud_ov.runner.tasks[:] = [tasks.Task(1, "x", status=status, steps=[["a", True, "", o] for o in outcomes])]
        hud_ov.hud.set_page("tasks")
        hud_ov.hud._frame()
        c = hud_ov.hud.c
        words = [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]
        return [w for w in ("CHECKED", "NOT CONFIRMED", "PARTLY DONE", "DIDN'T WORK") if hud.spaced(w) in words]

    assert seen(True, True) == ["CHECKED"]
    assert seen(None) == seen(True, None) == ["NOT CONFIRMED"]
    assert seen(True, False) == ["PARTLY DONE"] and seen(False) == ["DIDN'T WORK"]
    assert seen() == seen(True, status="running") == []


PLAY = [("media_keys", {}, "pressed play/pause")]
CLICK = [("click_button", {}, "Clicked “Export” in Excel.")]


@pytest.mark.parametrize("reply, steps, unseen, added", [
    ("Song should be playing now.", PLAY, False, "can't tell if it's playing"),  # what the owner heard on 2026-12-26
    ("Playing Straight Up on YouTube.", [("open_web", {}, "opened it")], False, "can't tell if it's playing"),
    ("Your report is exported.", CLICK, True, "couldn't check that it worked"),
    ("All sent!", [("reply_here", {}, "error: another chat is open")], False, "last step didn't work"),
    ("I pressed Export in Excel.", CLICK, True, ""),  # true, whatever came of it
    ("I pressed play, but I can't see what's playing.", PLAY, False, ""),
    ("I pressed play, but can’t see what’s playing.", PLAY, False, ""),  # AIs like curly apostrophes
    ("Which chat do you mean?", [("message_contact", {}, "error: several chats")], False, ""),
    ("Spotify is opening.", [("open_app", {}, "asked Windows")], False, ""),
    ("Now playing in cinemas: Dune.", [("web_answer", {}, "Dune")], False, ""),
    ("Nothing to it.", [], False, ""),
])
def test_toby_adds_a_word_when_the_ai_claims_too_much(reply, steps, unseen, added):
    said = verify.guard(reply, steps, unseen)
    assert said.startswith(reply) and (added in said if added else said == reply)


def test_the_guard_listens_to_every_answer_of_the_ai(ov, pc, monkeypatch):
    toby = ov.assistant

    def ask(text):
        toby.brain.run_tool("close_app", {"name": "notepad"})
        return "Notepad is closed."

    monkeypatch.setattr(ov, "confirm", lambda question: True)
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: "asked it to close")
    monkeypatch.setattr(toby.brain, "ask", ask)
    assert "couldn't check that it worked" in toby.go_on("and close notepad")[0]
    monkeypatch.setattr(toby.brain, "ask", lambda text: "It's a fox.")  # no step this time
    assert toby.go_on("what is it") == ("It's a fox.", True)
