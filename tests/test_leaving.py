"""Before you go: fake windows, downloads, mail and tasks."""

import time
from types import SimpleNamespace

import pytest

from toby import leaving, tasks, tools, winapi
from toby.connectors import gmail


def window(title, exe="notepad.exe"):
    return winapi.Window(1, title, exe)


@pytest.fixture
def pc_state(monkeypatch, tmp_path):
    """A PC where nothing is unfinished; tests add to it."""
    state = SimpleNamespace(windows=[], drafts=[], downloads=tmp_path)
    monkeypatch.setattr(winapi, "windows", lambda: state.windows)
    monkeypatch.setattr(leaving, "_folder", lambda: tmp_path)
    monkeypatch.setattr(gmail, "look", lambda query, limit: state.drafts)
    return state


@pytest.mark.parametrize("title, exe, name", [
    ("*notes.txt - Notepad", "notepad.exe", "notes.txt"),
    ("● app.py - toby_ai - Visual Studio Code", "Code.exe", "app.py"),
    ("*C:\\work\\plan.md - Notepad++", "notepad++.exe", "plan.md"),
    ("photo.psd @ 100% (RGB/8) *", "Photoshop.exe", "photo.psd"),
])
def test_unsaved_titles(pc_state, title, exe, name):
    pc_state.windows = [window(title, exe)]
    assert leaving.before_you_go() == f"Before you go: {name} looks unsaved."


@pytest.mark.parametrize("title, exe", [
    ("notes.txt - Notepad", "notepad.exe"), ("● LIVE: match - YouTube - Google Chrome", "chrome.exe"),
    ("5 * 3 = 15 - Calculator", "calc.exe"), ("Song • Artist", "Spotify.exe"), ("*", "x.exe"),
])
def test_ordinary_titles_say_nothing(pc_state, title, exe):
    pc_state.windows = [window(title, exe)]
    assert leaving.before_you_go() == ""


def test_everything_in_one_line(pc_state):
    pc_state.windows = [window(f"*{n}.txt - Notepad") for n in "aabcd"]
    (pc_state.downloads / "x.crdownload").write_text("half")
    pc_state.drafts = [{"id": "1"}, {"id": "2"}]
    runner = SimpleNamespace(active=lambda: [tasks.Task(1, "write my essay"), tasks.Task(2, "tidy up")])
    assert leaving.before_you_go(runner) == (
        "Before you go: a.txt, b.txt and 2 more look unsaved, a download is still running, 2 mails you started today "
        "aren't sent, and I'm still working on \"write my essay\" and 1 more.")


def test_the_task_that_asks_is_not_unfinished_work(pc_state, monkeypatch):
    me = tasks.Task(1, "shut down my pc")
    monkeypatch.setattr(tasks, "current", lambda: me)
    assert leaving.before_you_go(SimpleNamespace(active=lambda: [me])) == ""


def test_broken_or_slow_checks_never_hold_you_up(pc_state, monkeypatch):
    monkeypatch.setattr(leaving, "WAIT", 0.2)
    monkeypatch.setattr(winapi, "windows", lambda: time.sleep(2) or [window("*late.txt - Notepad")])
    monkeypatch.setattr(gmail, "look", lambda *a: (_ for _ in ()).throw(ConnectionError("offline")))
    (pc_state.downloads / "x.part").write_text("half")
    start = time.time()
    assert leaving.before_you_go() == "Before you go: a download is still running."
    assert time.time() - start < 1.5


def test_shutdown_asks_once_with_the_news(pc_state, assistant, events, pc):
    pc_state.windows = [window("*notes.txt - Notepad")]
    events.allow = False
    assert "declined" in assistant.run_tool("power", {"action": "shutdown"}) and pc.popen == []
    asked = [e[1] for e in events.log if e[0] == "confirm"]
    assert asked == ["Toby wants to: shutdown. I can't undo this. Before you go: notes.txt looks unsaved. Still shut down?"]


@pytest.mark.parametrize("action, unsaved", [("shutdown", False), ("sleep", True)])
def test_the_usual_question_when_nothing_is_lost(pc_state, assistant, events, action, unsaved):
    pc_state.windows = [window("*notes.txt - Notepad")] if unsaved else []
    assistant.run_tool("power", {"action": action})
    assert ("confirm", f"Toby wants to: {action}. I can't undo this. Allow?") in events.log


@pytest.mark.parametrize("said", ["good night", "Goodnight Toby!", "hey toby, good night"])
def test_good_night(pc_state, assistant, said):
    assert assistant.handle(said) == ("Good night, Tester.", True)
    pc_state.windows = [window("*notes.txt - Notepad")]
    assert assistant.handle(said)[0] == "Good night, Tester. Before you go: notes.txt looks unsaved."


def test_mail_is_only_read_when_search_is_on_auto(vault):
    with pytest.raises(tools.ToolError, match="isn't connected"):
        gmail.look("in:draft")
