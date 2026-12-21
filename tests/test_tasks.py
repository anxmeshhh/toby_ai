"""The task runner: parallel slots, queue order, cancel, and which task a thread is on."""

import threading
import time

from toby import tasks


def wait(cond, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_runs_three_at_once_and_queues_the_rest():
    gate, done, seen = threading.Event(), [], []

    def work(text):
        seen.append((text, tasks.current().text))
        gate.wait(3)
        return text.upper(), True

    r = tasks.Runner(work, done.append)
    for name in "abcd":
        r.submit(name)
    assert wait(lambda: len(seen) == 3)
    assert [t.status for t in r.tasks] == ["running", "running", "running", "queued"]
    gate.set()
    assert wait(lambda: len(done) == 4)
    assert all(t.status == "done" for t in r.tasks) and r.tasks[3].reply == "D"
    assert all(text == current for text, current in seen)  # each thread knew its own task
    assert tasks.current() is None


def test_cancel_queued_and_running():
    gate, done = threading.Event(), []
    r = tasks.Runner(lambda text: (gate.wait(3), ("ok", True))[1], done.append)
    first = r.submit("a")
    for name in "bcd":
        r.submit(name)
    queued = r.tasks[3]
    r.cancel(queued.id)
    assert queued.status == "cancelled" and queued in done
    r.cancel(first.id)
    gate.set()
    assert wait(lambda: len(done) == 4)
    assert first.status == "cancelled" and r.tasks[1].status == "done"


def test_failures_and_crashes():
    def work(text):
        if text == "boom":
            raise RuntimeError("x")
        return "nope", False

    done = []
    r = tasks.Runner(work, done.append)
    r.submit("boom")
    r.submit("bad")
    assert wait(lambda: len(done) == 2)
    assert {t.status for t in r.tasks} == {"failed"}
    assert "toby logs" in r.tasks[0].reply


def test_cancelled_task_cannot_run_tools(assistant, events):
    task = tasks.Task(1, "x")
    task.cancelled.set()
    tasks._local.task = task
    try:
        assert "cancelled" in assistant.run_tool("open_app", {"name": "notepad"})
    finally:
        tasks._local.task = None
