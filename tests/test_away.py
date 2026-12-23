"""While you were away."""

import time
from types import SimpleNamespace as NS

import pytest

from toby import away, buddy, chat, tasks, winapi


@pytest.fixture
def you(monkeypatch):
    """you.idle: seconds since you touched the PC; you.tasks: Toby's tasks."""
    y = NS(idle=0.0, tasks=[])
    monkeypatch.setattr(winapi, "idle_seconds", lambda: y.idle)
    monkeypatch.setattr(away, "_since", 0.0)
    monkeypatch.setattr(tasks.watches, "all", [])
    y.look = lambda: away.look(NS(tasks=y.tasks))
    return y


def task(text, status="done", ago=60, **more):
    return tasks.Task(1, text, status=status, finished=0.0 if status in ("waiting", "running") else time.time() - ago, **more)


def test_a_short_break_or_nothing_new_says_nothing(you):
    you.tasks = [task("sort my bills")]
    you.idle = 300
    assert you.look() is None
    you.idle = 1
    assert you.look() is None  # five minutes isn't away
    you.tasks = [task("before you left", ago=5000), task("still going", "running")]
    you.idle = 900
    assert you.look() is None
    you.idle = 1
    assert you.look() is None


def test_what_happened_is_told_once(you, monkeypatch):
    you.tasks = [task("sort my bills"), task("mail Sam", "failed"), task("tidy up", "waiting"), task(chat.HIDDEN),
                 task("save a draft", steps=[["a", True, "", None]]), task("stopped", "cancelled"), task("old", ago=5000)]
    tasks.watches.all.append(tasks.Watch(1, "x", None, 5, None, status="done", said="Download finished: a.zip.", finished=time.time()))
    buddy.record("updating bills.md", tool="living_doc", changed=False)
    buddy.record("updating bills.md", tool="living_doc", changed=False)
    you.idle = 1500
    assert you.look() is None and you.look() is None  # not while you're away
    you.idle = 0.5
    report = you.look()
    assert report.lines == [("Needs your OK", "tidy up"), ("Didn't work", "mail Sam"),
                            ("You wanted to know", "Download finished: a.zip"), ("Done", "sort my bills"),
                            ("Done, but not confirmed", "save a draft"), ("Updated", "bills.md")]
    assert 1490 < report.back - report.since < 1510
    assert you.look() is None
