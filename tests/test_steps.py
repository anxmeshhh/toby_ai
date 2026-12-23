"""What each task did, step by step."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import threading

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import hud, steps, tasks, tools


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
