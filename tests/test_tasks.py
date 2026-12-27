"""The task runner: parallel slots, queue order, cancel, and which task a thread is on."""

import threading
import time

from toby import orchestrator, tasks, tools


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


def ahead(monkeypatch, done, most=1):
    """A runner whose work asks the AI, unless the request says "quick". .asked: what reached the AI; .gate lets it answer."""
    monkeypatch.setattr(tasks, "MAX_PARALLEL", most)

    def work(text):
        if "quick" not in text:
            tasks.need_ai()
            r.asked.append(text)
            r.gate.wait(3)
        return "ok", True

    r = tasks.Runner(work, done.append, ahead=True)
    r.asked, r.gate = [], threading.Event()
    return r


def test_only_what_needs_the_ai_waits_in_line(monkeypatch):
    done = []
    r = ahead(monkeypatch, done, most=2)
    for name in ("a", "b", "c", "d", "e"):
        r.submit(name)
    assert wait(lambda: len(r.asked) == 2 and [t.text for t in r.line()] == ["c", "d", "e"])
    quick = r.submit("quick one")
    assert wait(lambda: done == [quick]) and quick.status == "done"
    assert sorted(r.asked) == ["a", "b"] and [t.status for t in r.tasks[2:5]] == ["queued"] * 3
    assert r.move(5, 3)  # the line can still be changed
    r.gate.set()
    assert wait(lambda: len(done) == 6) and len(r.asked) == 5 and r.asked[2] != "d"
    assert not r.active()


def test_a_cancelled_task_makes_room_at_once(monkeypatch):
    done = []
    r = ahead(monkeypatch, done)
    a, b, c = (r.submit(name) for name in "abc")
    assert wait(lambda: [t.text for t in r.line()] == ["b", "c"])
    r.cancel(b.id)  # it waits in line: over at once, and it says so once
    r.cancel(a.id)  # it waits for the AI, which can't be interrupted
    assert wait(lambda: r.asked == ["a", "c"]) and a.active and not a.takes_slot
    r.gate.set()
    assert wait(lambda: len(done) == 3) and sorted(t.text for t in done) == ["a", "b", "c"]
    assert [a.status, b.status, c.status] == ["cancelled", "cancelled", "done"]


def test_stop_everything_starts_nothing_new(monkeypatch):
    r = ahead(monkeypatch, [])
    for name in "abc":
        r.submit(name)
    assert wait(lambda: r.asked == ["a"] and len(r.line()) == 2)
    assert orchestrator.route("stop everything", r)[1] == "Cancelled task 1, a; task 2, b; task 3, c."
    r.gate.set()
    assert wait(lambda: not r.active()) and r.asked == ["a"]


def test_a_simple_command_does_not_wait_for_the_ai(assistant, monkeypatch):
    gate, asked = threading.Event(), []
    assistant.brain.ask = lambda text: (asked.append(text), gate.wait(3), "Done with that.")[2]
    r = tasks.Runner(assistant.handle, lambda task: None, ahead=True)
    for n in range(4):
        r.submit(f"research topic number {n} for me")
    assert wait(lambda: len(asked) == 3 and len(r.line()) == 1)
    quick = r.submit("what time is it")
    assert wait(lambda: quick.status == "done") and quick.reply.startswith("It's") and len(asked) == 3
    gate.set()
    assert wait(lambda: not r.active()) and len(asked) == 4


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


# ---- v2: steering a task while it runs --------------------------------------------

def test_higher_priority_leaves_the_queue_first(monkeypatch):
    monkeypatch.setattr(tasks, "MAX_PARALLEL", 1)
    gate, order = threading.Event(), []
    r = tasks.Runner(lambda text: (order.append(text), gate.wait(3), ("ok", True))[2], lambda t: None)
    r.submit("first")
    r.submit("low")
    r.submit("urgent", priority=5)
    assert wait(lambda: order == ["first"])
    gate.set()
    assert wait(lambda: len(order) == 3)
    assert order == ["first", "urgent", "low"]


def test_pause_and_resume_a_queued_task(monkeypatch):
    monkeypatch.setattr(tasks, "MAX_PARALLEL", 1)
    gate, done = threading.Event(), []
    r = tasks.Runner(lambda text: (gate.wait(3), ("ok", True))[1], done.append)
    r.submit("a")
    b = r.submit("b")
    assert r.pause(b.id) and b.status == "paused" and not b.holds_slot
    gate.set()
    assert wait(lambda: len(done) == 1)
    time.sleep(0.05)
    assert b.status == "paused"  # a free slot doesn't start a paused task
    assert r.resume(b.id)
    assert wait(lambda: len(done) == 2) and b.status == "done"


def test_pause_running_task_waits_at_its_next_step():
    steps, done = [], []

    def work(text):
        task = tasks.current()
        for i in range(3):
            task.checkpoint()
            steps.append(i)
            time.sleep(0.05)
        return "ok", True

    r = tasks.Runner(work, done.append)
    t = r.submit("x")
    assert wait(lambda: steps)
    r.pause(t.id)
    assert wait(lambda: t.status == "paused") and t.holds_slot
    held = len(steps)
    time.sleep(0.2)
    assert len(steps) == held  # stuck at the checkpoint
    r.resume(t.id)
    assert wait(lambda: done) and t.status == "done" and steps == [0, 1, 2]


def test_a_paused_task_gives_its_place_to_the_next(monkeypatch):
    monkeypatch.setattr(tasks, "MAX_PARALLEL", 1)
    gate, done = threading.Event(), []

    def work(text):
        gate.wait(3)
        tasks.current().checkpoint()
        return "ok", True

    r = tasks.Runner(work, done.append)
    a, b = r.submit("a"), r.submit("b")
    r.pause(a.id)
    assert b.status == "queued"  # a still works until its next step
    gate.set()
    assert wait(lambda: done == [b]) and a.status == "paused"  # nothing had to be resumed for b to run
    r.resume(a.id)
    assert wait(lambda: done == [b, a]) and a.status == "done"


def test_cancel_ends_a_pause():
    gate, done = threading.Event(), []
    r = tasks.Runner(lambda text: (gate.wait(3), tasks.current().checkpoint(), ("ok", True))[2], done.append)
    t = r.submit("x")
    r.pause(t.id)  # paused before its first step
    gate.set()
    assert wait(lambda: t.status == "paused")
    r.cancel(t.id)
    assert wait(lambda: done) and t.status == "cancelled"


def test_steering_unknown_or_finished_tasks_is_refused():
    r = tasks.Runner(lambda text: ("ok", True), lambda t: None)
    t = r.submit("x")
    assert wait(lambda: t.status == "done")
    assert not any([r.cancel(t.id), r.pause(t.id), r.resume(t.id), r.redirect(t.id, "n"),
                    r.prioritise(t.id, 1), r.cancel(99)])


def test_redirect_skips_the_next_tool_and_tells_the_ai(assistant, pc):
    task = tasks.Task(1, "read my mail and reply")
    task.inbox.append("don't answer them")
    tasks._local.task = task
    try:
        out = assistant.run_tool("open_app", {"name": "notepad"})
        assert "don't answer them" in out and "not run" in out and not pc.launched
        assistant.run_tool("open_app", {"name": "notepad"})  # the note is read once
        assert pc.launched
    finally:
        tasks._local.task = None


def test_the_ai_gets_every_change_each_time(assistant, pc):
    r = tasks.Runner(lambda text: ("ok", True), lambda t: None)
    task = tasks.Task(1, "mail the report to Kim")
    r.tasks.append(task)
    tasks._local.task = task
    try:
        r.redirect(1, "also CC Sam", "add")
        first = assistant.run_tool("open_app", {"name": "notepad"})
        r.redirect(1, "skip the PDF", "drop")
        second = assistant.run_tool("open_app", {"name": "notepad"})
    finally:
        tasks._local.task = None
    assert first.startswith(tasks.CHANGED) and "do this too" in first and "PDF" not in first
    assert '1. "also CC Sam" (an extra' in second and '2. "skip the PDF" (leave this out' in second
    assert all(c["seen"] for c in task.changes) and not pc.launched


def late_change(answers, note="also CC Sam"):
    """A task that you change while it writes its answer. Returns it, and what the AI was asked after that."""
    asked, done = [], []

    def work(text):
        r.redirect(1, note, "add")
        return "Sent to Kim.", True

    r = tasks.Runner(work, done.append, again=lambda text: (asked.append(text), answers.pop(0))[1])
    r.submit("mail Kim")
    assert wait(lambda: done)
    return done[0], asked


def test_a_change_during_the_last_answer_is_not_lost():
    task, asked = late_change([("Sent to Kim, and Sam too.", True)])
    assert (task.status, task.reply) == ("done", "Sent to Kim, and Sam too.")
    assert len(asked) == 1 and "Sent to Kim." in asked[0] and "also CC Sam" in asked[0]
    assert task.changes[0]["seen"]


def test_a_late_change_that_fails_still_says_what_was_done():
    task, _ = late_change([("I can't reach Groq.", False)])
    assert task.status == "failed" and task.reply.startswith("Sent to Kim.") and "can't reach Groq" in task.reply


def test_go_on_is_never_taken_for_a_command(assistant, monkeypatch):
    monkeypatch.setattr(assistant.brain, "ask", lambda text: "asked the AI")
    before = assistant.last_request
    assert assistant.go_on("open notepad") == ("asked the AI", True) and assistant.last_request == before


def test_network_errors_are_retried_but_never_for_steps_that_ask(assistant, monkeypatch):
    from toby import core
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    calls = []

    def flaky(**kw):
        calls.append(1)
        if len(calls) < 3:
            raise ConnectionError("reset")
        return "status ok"

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", flaky)
    task = tasks.Task(1, "x")
    tasks._local.task = task
    try:
        assert assistant.run_tool("system_status", {}) == "status ok"
        assert len(calls) == 3 and task.retries == 2
        calls.clear()
        monkeypatch.setitem(tools.TOOLS["run_command"], "fn", lambda command: flaky())
        out = assistant.run_tool("run_command", {"command": "dir"})
        assert out.startswith("error"), out
        assert len(calls) == 1  # asked first, so tried once
    finally:
        tasks._local.task = None
