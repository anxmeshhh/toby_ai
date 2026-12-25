"""What each task did, step by step."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import threading

import pytest
from test_overlay import drawn, hud_ov, ov  # noqa: F401  (fixtures)

from toby import hud, hud_pages, steps, tasks, tools


@pytest.fixture
def task(monkeypatch):
    """The test runs as if it were a task's worker thread."""
    t = tasks.Task(1, "tidy up", status="running", started=1.0)
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    return t


def test_a_step_keeps_how_it_ended(task, assistant, events, monkeypatch):
    assistant.cfg["write_actions"] = "ask"
    events.allow = False
    assistant.run_tool("close_app", {"name": "spotify"})
    assert task.steps == [["closing spotify", False, steps.SAID_NO]] and not steps.problems(task)


def test_a_step_that_could_not_start_is_listed(task, assistant):
    assert assistant.run_tool("type_into", {"window": "Word", "text": "hi"}).startswith("error")
    [[what, ok, why]] = task.steps
    assert "Word" in what and ok is False and why
    assert steps.problems(task) == task.steps


@pytest.mark.parametrize("name", [n for n, t in tools.TOOLS.items() if t.get("prepare")])
def test_every_step_that_prepares_can_be_named_before_it_did(name):
    needed = tools.TOOLS[name]["schema"]["function"]["parameters"]
    args = {k: [] if needed["properties"][k]["type"] == "array" else "x" for k in needed["required"]}
    assert tools.TOOLS[name]["describe"](args)


def test_the_bar_notes_why_a_step_failed(ov, monkeypatch):
    t = tasks.Task(1, "x")
    monkeypatch.setattr(tasks, "current", lambda: t)
    ov.action_end(ov.action_start("saving"), False, "the disk is full")
    ov.action_end(ov.action_start("opening"), True, "")
    assert t.steps == [["saving", False, "the disk is full"], ["opening", True, ""]]


def test_a_step_that_worked_the_second_time_is_no_problem():
    t = tasks.Task(1, "x", steps=[["a", False, "busy"], ["b", False, "gone"], ["a", True, ""], ["c", None]])
    assert steps.problems(t) == [["b", False, "gone"]]


def test_threads_outside_a_task_note_nothing():
    said = []
    threading.Thread(target=lambda: said.append(steps.never_ran(tasks.current(), "a", "b"))).start()
    steps.never_ran(None, "a", "b")


def test_a_problem_is_never_left_out():
    t = tasks.Task(1, "x", steps=[["bad", False, "gone"], *([f"s{n}", True, ""] for n in range(8)), ["now", None]])
    rows, more = steps.shown(t, 3)
    assert [r[0] for r in rows] == ["bad", "s7", "now"] and more == 7


def page(hud_ov):
    hud_ov.hud.set_page("tasks")
    hud_ov.hud._frame()
    c = hud_ov.hud.c
    return [c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text"]


def test_the_tasks_page_lists_the_steps(hud_ov):
    going = tasks.Task(1, "tidy up", status="running", started=1.0, steps=[
        ["one", True, ""], ["two", False, "gone"], ["three", False, steps.SAID_NO], ["four", None]])
    done = tasks.Task(2, "mail Sam", status="done", steps=[["five", True, ""], ["six", False, "no net"]])
    hud_ov.runner.tasks += [going, done]
    seen = page(hud_ov)
    assert [m for m in seen if m in ("✔", "✖", "⏳")].count("✖") == 3 and "✔" in seen and "⏳" in seen
    assert "one" in seen and "two: gone" in seen and "four" in seen
    assert "six: no net" in seen and "five" not in seen  # finished: only what didn't work


def test_the_small_views_say_it_too():
    t = tasks.Task(1, "x", status="done", reply="All set.", steps=[["a", False, "gone"]])
    assert hud.task_detail(t) == "1 step didn't work · All set."
    t.steps.append(["a", True, ""])
    assert hud.task_detail(t) == "All set."
    going = tasks.Task(2, "x", status="running", steps=[["opening it", None]])
    assert hud.task_detail(going) == "Opening it…"
    going.steps[0][1:] = [True, ""]
    assert hud.task_detail(going) == "Thinking…"  # not still "Opening it…" once that's over


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (2560, 1440)])
@pytest.mark.parametrize("status", ["running", "waiting", "done"])
def test_the_card_says_where_the_time_went(hud_ov, monkeypatch, size, status):
    h = hud_ov.hud
    slow = tasks.Task(1, "message Mom", status=status, started=1.0, finished=20.0 * (status == "done"))
    slow.steps = [["opening the chat", False, "no internet"]]
    slow.times = {"looking": 7.7, "AI thinking": 3.1, "understanding": 0.02, "waiting for the keyboard": 2.2, "typing": 1.0}
    quick = tasks.Task(2, "what time is it", status=status, started=1.0, finished=1.1 * (status == "done"))
    monkeypatch.setattr(hud_ov.runner, "tasks", [quick, slow] if status == "done" else [slow, quick])  # the newest is on top
    h.set_page("tasks")
    words = drawn(h, *size)
    lines = [t for t in words if "looking 7.7s" in t or "AI thinking 3.1s" in t]
    assert lines and lines[0].startswith("looking 7.7s") and not any("understanding" in t for t in words)
    boxes = [b for t, b in words.items() if t in lines]
    others = [b for t, b in words.items() if t not in lines]
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] + 6 < b[3] and b[1] + 6 < a[3] for a in boxes for b in others)
    left = min(b[0] for b in boxes)
    column = (size[0] * 0.98 - 28) / 5
    assert all(b[2] <= left + column for b in boxes)  # inside its card


def test_two_lines_of_time_at_most():
    h = type("H", (), {"measure": lambda self, t, size: 6 * len(t), "fit": lambda self, t, size, w: t[:w // 6]})()
    t = tasks.Task(1, "x")
    assert hud_pages.time_lines(h, t, 120) == []
    t.times = {"looking": 4.2, "typing": 3.0, "AI thinking": 2.0, "waiting for you": 1.0, "checking": 0.5}
    assert hud_pages.time_lines(h, t, 160) == ["looking 4.2s · typing 3.0s", "AI thinking 2.0s"]
