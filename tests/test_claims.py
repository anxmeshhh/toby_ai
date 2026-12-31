"""Two tasks never use the same window, file or account at once (claims.py)."""

import threading
import time

import pytest

from toby import claims, core, driving, orchestrator, tasks, tools, winapi
from toby.connectors import calendar, gmail


@pytest.fixture(autouse=True)
def nothing_held(monkeypatch, tmp_path):
    for name, fresh in (("_line", []), ("_held", {}), ("_kept", {})):
        monkeypatch.setattr(claims, name, fresh)
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(7, "notes.txt - Notepad", "notepad.exe"), winapi.Window(8, "WhatsApp", "WhatsApp.exe")])


def until(true, seconds=5):
    end = time.time() + seconds
    while not true() and time.time() < end:
        time.sleep(0.005)
    return true()


@pytest.mark.parametrize("one, other, clash", [
    (("type_into", {"window": "notepad"}), ("click_button", {"window": "notes.txt"}), True),
    (("type_into", {"window": "notepad"}), ("message_contact", {"to": "Sam"}), False),
    (("message_contact", {"to": "Sam"}), ("send_file", {"to": "Kim", "file": "a.pdf"}), True),
    (("message_contact", {"to": "Sam", "app": "Telegram"}), ("message_contact", {"to": "Sam"}), False),
    (("desktop_doc", {"name": "a.docx"}), ("send_file", {"to": "Kim", "file": "a.docx"}), True),
    (("desktop_doc", {"name": "a.docx"}), ("tidy_folder", {"folder": "Desktop"}), True),
    (("desktop_doc", {"name": "a.docx"}), ("tidy_folder", {"folder": "downloads"}), False),
    (("gmail_send", {}), ("gmail_draft", {}), True), (("gmail_send", {}), ("calendar_add", {}), False),
    (("gmail_send", {}), ("gmail_search", {}), False), (("play_song", {}), ("play_song", {}), True),
    (("find_files", {"name": "a"}), ("find_files", {"name": "a"}), False), (("web_answer", {}), ("web_answer", {}), False)])
def test_what_needs_the_same_thing(monkeypatch, one, other, clash):
    for found in (gmail, calendar):
        for name, spec in found.CONNECTOR.tools.items():
            monkeypatch.setitem(tools.TOOLS, name, spec)
    assert bool(claims.of(*one) & claims.of(*other)) == clash


class Job:
    """A task on a thread of its own that holds something until told."""

    def __init__(self, n, name, args, steered=lambda: None):
        self.task = tasks.Task(n, f"job {n}", status="running", started=time.time())
        self.go, self.inside, self.stop = threading.Event(), False, "never"
        self.again = threading.Event()

        def work():
            for _ in range(2):
                with claims.hold(name, args, self.task, steered) as self.stop:
                    self.inside = not self.stop
                    self.go.wait(5)
                self.inside = False
                if not self.again.wait(0):
                    break
                self.go.clear()
                self.again.clear()

        self.thread = threading.Thread(target=work, daemon=True)
        self.thread.start()


TYPE = "type_into", {"window": "notepad"}
SEND = "message_contact", {"to": "Sam"}


def test_the_second_waits_and_a_third_goes_on():
    a = Job(1, *SEND)
    assert until(lambda: a.inside)
    b, c = Job(2, *SEND), Job(3, *TYPE)
    assert until(lambda: c.inside) and until(lambda: b.task.behind == 1) and not b.inside
    time.sleep(0.05)  # the clock's steps can be 16 ms
    a.go.set()
    assert until(lambda: b.inside) and not b.task.behind and 0 < b.task.waited < 5
    b.go.set(), c.go.set()


def test_first_come_first_served():
    a = Job(1, *SEND)
    until(lambda: a.inside)
    b = Job(2, *SEND)
    until(lambda: b.task.behind)
    c = Job(3, *SEND)
    assert until(lambda: c.task.behind == 2 or c.task.behind == 1)
    a.go.set()
    assert until(lambda: b.inside) and not c.inside
    b.go.set()
    assert until(lambda: c.inside)
    c.go.set()


def test_stopping_the_one_that_waits_ends_the_wait():
    a = Job(1, *SEND)
    until(lambda: a.inside)
    b = Job(2, *SEND, steered=lambda: "cancelled" if b.task.cancelled.is_set() else None)
    until(lambda: b.task.behind)
    b.task.cancelled.set()
    b.go.set()
    b.thread.join(2)
    assert b.stop == "cancelled" and not b.inside and claims._line == [] and all(who is a.task for who in claims._held.values())
    a.go.set()


def test_typing_keeps_the_window_until_the_task_is_done():
    a = Job(1, *TYPE)
    until(lambda: a.inside)
    a.go.set()
    a.thread.join(2)  # that step is over, the task goes on thinking
    b = Job(2, *TYPE)
    assert until(lambda: b.task.behind == 1) and not b.inside
    closing = Job(3, "close_app", {"name": "notepad"})  # you ask for that yourself: it needn't wait for a whole task
    assert until(lambda: closing.inside)
    closing.go.set()
    a.task.status = "done"
    assert until(lambda: b.inside)
    b.go.set()


@pytest.mark.parametrize("status", ["waiting", "paused"])
def test_a_task_that_waits_for_you_keeps_nobody_out(status):
    a = Job(1, *TYPE)
    until(lambda: a.inside)
    a.go.set()
    a.thread.join(2)
    a.task.status = status
    b = Job(2, *TYPE)
    assert until(lambda: b.inside)
    b.go.set()


def test_two_tasks_that_want_each_others_window_both_end():
    a, b = tasks.Task(1, "a", status="running"), tasks.Task(2, "b", status="running")
    both, ended = threading.Barrier(2), []

    def work(task, first, second):
        with claims.hold(*first, task, lambda: None):
            pass
        both.wait(5)
        with claims.hold(*second, task, lambda: None):
            ended.append(task.id)
        task.status = "done"

    whats = "type_into", {"window": "WhatsApp"}
    for args in ((a, TYPE, whats), (b, whats, TYPE)):
        threading.Thread(target=work, args=args, daemon=True).start()
    assert until(lambda: len(ended) == 2)


def test_a_step_that_breaks_gives_it_back():
    task = tasks.Task(1, "a")
    with pytest.raises(ValueError), claims.hold(*SEND, task, lambda: None):
        raise ValueError
    assert claims._held == {} and claims._line == []


def test_two_tasks_adding_to_one_file(cfg, events, monkeypatch):
    """Through the whole of run_tool: never two at once, and nothing is lost."""
    cfg["write_actions"] = "auto"
    a = core.Assistant(cfg, events)
    a.run_tool("desktop_doc", {"action": "create", "name": "a.txt", "text": "start"})
    write, inside, most = tools.TOOLS["desktop_doc"]["fn"], [], []

    def slow(action, name, text):
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.03)
        try:
            return write(action, name, text)
        finally:
            inside.pop()

    monkeypatch.setitem(tools.TOOLS["desktop_doc"], "fn", slow)
    done = []
    runner = tasks.Runner(lambda text: (a.run_tool("desktop_doc", {"action": "append", "name": "a.txt", "text": text}), True), done.append)
    for n in range(3):
        runner.submit(f"line {n}")
    assert until(lambda: len(done) == 3) and max(most) == 1
    assert sorted((tools.known_folder("desktop") / "a.txt").read_text().split("\n")) == ["", "line 0", "line 1", "line 2", "start"]


def test_the_clipboard_waits_for_a_job_that_pastes(monkeypatch):
    now, copied = {"text": "yours"}, threading.Event()
    monkeypatch.setattr(winapi, "get_clipboard", lambda: now["text"])
    monkeypatch.setattr(winapi, "set_clipboard", lambda text: now.update(text=text))

    def copy():
        tools.clipboard("write", "from another task")
        copied.set()

    with driving.lock:
        threading.Thread(target=copy, daemon=True).start()
        assert not copied.wait(0.1) and now["text"] == "yours"
    assert copied.wait(5) and now["text"] == "from another task"


def test_he_says_what_he_waits_for():
    a, b = tasks.Task(1, "write to Sam", status="running"), tasks.Task(2, "write to Kim", status="running", behind=1)
    assert "task 2, write to Kim (waiting for task 1)" in orchestrator.status([a, b])
