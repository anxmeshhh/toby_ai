"""Six honest outcomes: a step that did nothing is never shown, said, logged or learned as a success."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import json
import time

import pytest
from test_overlay import ov  # noqa: F401  (fixture)

from toby import away, buddy, recipes, tasks, tools, verify
from toby.core import Assistant


@pytest.fixture
def note(monkeypatch):
    """note(found): the skill "notes" runs fine, and its check then finds `found` ("none": it leaves no check)."""
    ran = []

    def set_up(found):
        def fn(action, text="", to="", others=False):
            ran.append(text)
            if found != "none":
                verify.later(found if callable(found) else lambda: found)
            return "saved"

        monkeypatch.setitem(tools.TOOLS, "notes", {**tools.TOOLS["notes"], "fn": fn})
        return ran

    return set_up


def broken():
    raise OSError("offline")


OUTCOMES = [(True, verify.VERIFIED), (False, verify.CHECK_FAILED), (None, verify.UNVERIFIED), ("none", verify.UNVERIFIED), (broken, verify.UNVERIFIED)]


@pytest.mark.parametrize("found, outcome", OUTCOMES)
def test_what_a_step_came_to(ov, note, monkeypatch, found, outcome):
    task, ran = tasks.Task(1, "note milk", started=time.time()), note(found)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    said = ov.assistant.run_tool("notes", {"action": "add", "text": "milk"})
    assert verify.outcome(task.steps[-1]) == outcome and len(ran) == 1
    assert said.startswith("error") == (outcome == verify.CHECK_FAILED)
    logged = buddy.actions()[-1]
    assert logged["ok"] == (outcome != verify.CHECK_FAILED)
    assert buddy.unsure(logged) == (found is None or found is broken)
    assert (logged in buddy.done_today()) == (outcome != verify.CHECK_FAILED)


@pytest.mark.parametrize("step, outcome", [
    (["x", None, ""], ""), (["x", True, ""], verify.UNVERIFIED), (["x", True, "", True], verify.VERIFIED), (["x", True, "", False], verify.CHECK_FAILED),
    (["x", False, "no such window"], verify.FAILED), (["x", False, "you said no"], verify.CANCELLED), (["x", False, "you stopped me; I did nothing"], verify.CANCELLED),
    (["x", True], verify.UNVERIFIED), (["x", False], verify.FAILED)])
def test_steps_saved_by_an_older_toby_have_an_outcome_too(step, outcome):
    assert verify.outcome(step) == outcome


GOOD, BAD, GONE, NO = ["a", True, "", True], ["b", False, "no such window"], ["c", False, "", False], ["d", False, "you said no"]


@pytest.mark.parametrize("steps, status, result", [
    ([], "done", ""), ([GOOD], "done", verify.VERIFIED), ([GOOD, BAD], "done", verify.PARTLY), ([GOOD, GONE], "failed", verify.PARTLY),
    ([GONE], "failed", verify.CHECK_FAILED), ([BAD], "done", verify.FAILED), ([GOOD, NO], "done", verify.VERIFIED), ([GOOD], "cancelled", verify.CANCELLED),
    ([GONE, ["c", True, "", True]], "done", verify.VERIFIED), ([], "failed", verify.FAILED), ([["e", True, "", None]], "done", verify.UNVERIFIED)])
def test_what_a_task_came_to(steps, status, result):
    assert verify.result(tasks.Task(1, "x", status=status, ok=status != "failed", steps=steps)) == result


@pytest.mark.parametrize("claim", ["Done.", "I added milk to your notes.", "All set!"])
def test_the_ai_cannot_claim_what_is_not_there(cfg, events, note, monkeypatch, claim):
    note(False)
    a = Assistant(cfg, events)
    monkeypatch.setattr(a.brain, "ask", lambda text: (a._ai_step("notes", {"action": "add", "text": "milk"}), claim)[1])
    task = tasks.Task(1, "note milk", started=time.time())
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    said = a._ask_ai("note milk")
    assert claim not in said and "didn't work" in said


def test_a_quick_command_says_it_and_the_ai_does_not_do_it_again(cfg, events, note, monkeypatch):
    a = Assistant(cfg, events)
    ran = note(False)
    monkeypatch.setattr(a.brain, "ask", lambda text: pytest.fail("the AI would do it a second time"))
    assert "didn't work" in a._said(a.run_tool("notes", {"action": "add", "text": "milk"}), "Saved.") and len(ran) == 1


def test_a_learned_job_stops_there_and_does_not_do_it_again(cfg, events, note, monkeypatch):
    a, ran = Assistant(cfg, events), note(False)
    monkeypatch.setattr(recipes, "find", lambda text, repeat: ("key", {"steps": [["notes", {"action": "add", "text": "milk"}]], "done": ""}))
    counted = []
    monkeypatch.setattr(recipes, "count", lambda key, ok: counted.append(ok))
    said, left = a._from_recipe("note milk", False)
    assert "didn't work" in said and not left and len(ran) == 1 and counted == [False]


def test_the_task_the_day_and_the_welcome_back_say_it_too(ov, note, monkeypatch):
    note(False)
    ov.runner.work = lambda text: ov.assistant.handle(text)
    monkeypatch.setattr(ov.assistant, "_handle", lambda text: (ov.assistant.run_tool("notes", {"action": "add", "text": "milk"}) and "Saved your note.", True))
    task = ov.runner.submit("note milk")
    for _ in range(300):
        if not task.active:
            break
        time.sleep(0.01)
    assert task.status == "failed" and not task.ok
    said = buddy.finished(task)
    assert verify.MISSED in said and "That's done" not in said
    assert "1 thing didn't work" in buddy.today()
    monkeypatch.setattr(ov.runner, "tasks", [task])
    assert [kind for kind, _ in away.happened(0, ov.runner)][0] == "Didn't work"


def test_undo_is_still_there_when_it_may_have_half_happened(cfg, events, monkeypatch):
    back = []

    def fn(action, text="", to="", others=False):
        buddy.can_undo(lambda: back.append(1))
        verify.later(lambda: False)
        return "saved"

    monkeypatch.setitem(tools.TOOLS, "notes", {**tools.TOOLS["notes"], "fn": fn})
    Assistant(cfg, events).run_tool("notes", {"action": "add", "text": "milk"})
    buddy.undo(buddy.actions()[-1]["id"])
    assert back == [1]


def test_a_log_from_before_still_reads():
    old = {"id": "1", "when": time.time(), "what": "saving a note", "tool": "notes", "changed": True, "allowed": "", "task": "", "ok": True, "undone": False}
    assert not buddy.unsure(json.loads(json.dumps(old)))
