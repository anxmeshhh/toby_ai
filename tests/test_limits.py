"""What a task costs, and stopping it at a limit."""

import time
from types import SimpleNamespace as NS

import pytest

from toby import limits, tasks


@pytest.fixture
def task(monkeypatch):
    t = tasks.Task(1, "x", status="running", started=time.time())
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    return t


@pytest.fixture
def clock(monkeypatch):
    """clock[0] is the time, for limits."""
    now = [time.time()]
    monkeypatch.setattr(limits, "time", NS(time=lambda: now[0]))
    return now


def test_only_tobys_own_time_counts(task, clock, assistant, events, monkeypatch):
    def slowly(question):
        clock[0] += 500  # you were getting coffee
        return True

    monkeypatch.setattr(events, "confirm", slowly)
    clock[0] = task.started + 20
    assistant.run_tool("close_app", {"name": "spotify"})
    assert limits.worked(task) == pytest.approx(20)
    task.finished = task.started + 530
    clock[0] += 9999
    assert limits.worked(task) == pytest.approx(30)
    assert limits.worked(tasks.Task(2, "queued")) == 0


def test_ai_usage_is_counted_for_the_task_that_asked(task, cfg, events):
    from toby import brain

    b = brain.Brain(cfg, None, events)
    choice = NS(message=NS(content="hi", tool_calls=None), finish_reason="stop")
    b._call = lambda *a, **k: NS(usage=NS(total_tokens=120), choices=[choice])
    b.ask("hello")
    b.aside("x", {}, 10)
    assert task.tokens == 240
    limits.count(None, 5)  # outside a task: only the daily count
