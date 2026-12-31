"""What Toby is in the middle of is saved before he does it (journal.py)."""

import sqlite3
import sys
from pathlib import Path
from subprocess import PIPE, Popen  # the real one: the `pc` fixture swaps subprocess.Popen

import pytest

from toby import chat, config, journal, tasks, tools

KEY = "gsk_" + "abcDEF123456" * 3


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    return tmp_path


@pytest.fixture
def task(monkeypatch):
    t = tasks.Task(1, "write a report")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)
    return t


def rows(table="step"):
    return journal._do(lambda db: db.execute(f"SELECT * FROM {table}").fetchall())


def states():
    return [(s[0], s[1]) for s in journal._do(lambda db: db.execute("SELECT tool, state FROM step ORDER BY id").fetchall())]


def everything() -> bytes:
    """All that is on the disk."""
    journal.close()
    return b"".join(f.read_bytes() for f in config.HOME.glob("journal*"))


def killed_at(folder: Path, spot: str, says: str = "HERE") -> None:
    """A small Toby of its own, stopped at that spot."""
    toby = Popen([sys.executable, str(Path(__file__).with_name("crash.py")), str(folder), spot], stdout=PIPE, text=True)
    try:
        assert toby.stdout.readline().strip() == says, f"it never came to {spot}"
    finally:
        toby.kill()
        toby.wait()
        toby.stdout.close()


def test_a_step_is_saved_before_it_runs(assistant, desktop, task, monkeypatch):
    seen = []
    make = tools.TOOLS["desktop_doc"]["fn"]
    monkeypatch.setitem(tools.TOOLS["desktop_doc"], "fn", lambda action, name, text: seen.append(states()) or make(action, name, text))
    monkeypatch.setattr(assistant.events, "confirm", lambda q: seen.append(states()) or True)
    assistant.run_tool("desktop_doc", {"action": "create", "name": "a.txt", "text": "hello"})
    assert seen == [[("desktop_doc", "asked")], [("desktop_doc", "doing")]] and states() == [("desktop_doc", "done")]


def test_how_a_step_ended(assistant, task, monkeypatch):
    def outcome(exc):
        def fn(action):
            raise exc
        monkeypatch.setitem(tools.TOOLS["power"], "fn", fn)
        assistant.run_tool("power", {"action": "sleep"})
        return states()[-1][1]

    assert outcome(tools.ToolError("Windows said no")) == "failed"
    assert outcome(tools.ToolError("lost the connection, so it may or may not have gone through")) == "unsure"
    assert outcome(TimeoutError()) == "unsure"  # it may have happened all the same
    monkeypatch.setitem(tools.TOOLS["notes"], "fn", lambda action, text: {}["gone"])
    assistant.run_tool("notes", {"action": "add", "text": "x"})
    assert states()[-1] == ("notes", "failed")  # only on this PC


def test_a_finished_task_leaves_nothing_but_an_unsure_step(assistant, task):
    for state, out in (("done", True), ("failed", True), ("unsure", False), ("unsure", True)):
        journal.over(journal.wants(task, "gmail_send", {}, state, out), state)
    journal.finish(task)
    assert states() == [("gmail_send", "unsure")] and rows("task") == []


@pytest.mark.parametrize("text, kept", [
    ("log in with password hunter2 and look", f"log in with password {journal.HIDE} and look"),
    (f"use {KEY} for it", f"use {journal.HIDE} for it"),
    ("pay with 4111 1111 1111 1111 today", f"pay with {journal.HIDE} today"),
    ("the code is 482913.", f"the code {journal.HIDE}."),
    ("write a report on 2026 with 15000 words", "write a report on 2026 with 15000 words"),
    ("reset my password on github", "reset my password on github")])
def test_secrets_are_left_out(text, kept):
    assert journal.clean(text) == kept


def test_nothing_secret_reaches_the_disk(assistant, desktop):
    t = tasks.Task(1, f"write {KEY} into a.txt")
    journal.begin(t)
    journal.wants(t, "type_into", {"text": KEY, "window": "Notepad"}, f"typing “{KEY}” into Notepad", True)
    t.changes = [{"kind": "add", "note": f"also {KEY}", "seen": False}]
    journal.changed(t)
    assert KEY.encode() not in everything()


def test_off_record_is_never_saved(monkeypatch):
    journal.begin(tasks.Task(1, chat.HIDDEN, secret="my secret plan"))
    chat.record("just between us")
    t = tasks.Task(2, "something else")
    journal.begin(t)
    assert journal.wants(t, "notes", {}, "saving a note", False) == 0
    assert rows("task") == [] and rows() == []


def test_what_cannot_be_saved_does_not_reach_the_outside(assistant, desktop, task, monkeypatch):
    ran = []
    monkeypatch.setitem(tools.TOOLS["power"], "fn", lambda action: ran.append(action) or "ok")
    monkeypatch.setattr(journal, "_do", lambda *a, **k: (_ for _ in ()).throw(sqlite3.OperationalError("disk is full")))
    assert "couldn't save" in assistant.run_tool("power", {"action": "sleep"}) and not ran
    assert assistant.run_tool("desktop_doc", {"action": "create", "name": "a.txt", "text": "x"}).startswith("created")  # only here: fine


def test_a_damaged_journal_is_set_aside(task):
    journal.close()
    for f in config.HOME.glob("journal*"):
        f.unlink()
    journal.FILE.write_bytes(b"not a database" * 500)
    journal.begin(task)
    assert len(rows("task")) == 1 and len(list(config.HOME.glob("journal.damaged-*"))) == 1


def test_steering_is_saved_too():
    import threading
    gate, inside = threading.Event(), threading.Event()

    def work(text):
        inside.set()
        gate.wait(5)
        return "ok", True

    r = tasks.Runner(work, lambda t: None)
    t = r.submit("write a report")
    assert inside.wait(5)
    r.redirect(t.id, "make it short")
    r.cancel(t.id)
    (row,) = rows("task")
    assert "cancelled" in row and "make it short" in str(row)
    gate.set()


@pytest.mark.parametrize("spot, step, state", [
    ("thinking", None, None), ("saved 1", "desktop_doc", "doing"), ("written", "desktop_doc", "doing"), ("noted 1", "desktop_doc", "done"),
    ("asking", "gmail_send", "asked"), ("saved 2", "gmail_send", "doing"), ("sent", "gmail_send", "doing"), ("noted 2", "gmail_send", "done")])
def test_after_a_kill_the_journal_says_where_he_was(tmp_path, monkeypatch, spot, step, state):
    killed_at(tmp_path, spot)
    monkeypatch.setattr(journal, "FILE", tmp_path / "home" / "journal.db")
    journal.close()
    (left,) = journal.left()
    assert left["text"] == "write a report and mail it to Sam" and left["status"] == "running"
    assert ([(s["tool"], s["state"]) for s in left["steps"]] or [(None, None)])[-1] == (step, state)
    journal.close()
