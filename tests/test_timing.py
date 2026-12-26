"""Where a task's time goes, on a pretend clock: sleeping only moves the clock on."""

import logging
import time

import pytest

from toby import core, driving, limits, tasks, timing, winapi


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    for name in ("time", "monotonic"):
        monkeypatch.setattr(time, name, c)
    monkeypatch.setattr(time, "sleep", c.sleep)
    return c


@pytest.fixture
def task(monkeypatch):
    t = tasks.Task(7, "message Mom that I'm ill")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    return t


def test_a_second_counts_once(clock, task, caplog):
    caplog.set_level(logging.INFO, "toby.timing")
    with timing.part("working", "message_contact"):
        clock.sleep(1)
        with timing.part("looking"):
            clock.sleep(2)
        with timing.part("looking"):
            clock.sleep(0.5)
    with timing.part("AI thinking"):
        clock.sleep(3)
    assert task.times == {"looking": 2.5, "working": 1.0, "AI thinking": 3.0}
    assert timing.words(task) == "AI thinking 3.0s · looking 2.5s · working 1.0s"
    assert "task 7: working (message_contact) 1.00s" in caplog.messages and "ill" not in caplog.text


def test_a_part_that_fails_is_counted_too(clock, task):
    with pytest.raises(ValueError), timing.part("looking"):
        clock.sleep(2)
        raise ValueError
    with timing.part("working"):
        clock.sleep(1)
    assert task.times == {"looking": 2.0, "working": 1.0}


def test_outside_a_task_nothing_is_kept(clock, caplog):
    caplog.set_level(logging.INFO, "toby.timing")
    with timing.part("looking"):
        clock.sleep(2)
    assert not caplog.messages


def test_holding_still_is_not_the_same_as_waiting_for_your_ok(clock, task, monkeypatch):
    task.started = clock.now
    with limits.your_turn(task):
        clock.sleep(4)
    busy_until = clock.now + 2
    monkeypatch.setattr(winapi, "idle_seconds", lambda: max(0.0, clock.now - busy_until))
    with driving.hands("typing"):
        driving._hold_still(driving.now(), "typed nothing")
    assert task.times["waiting for you"] == pytest.approx(4)
    assert task.times["holding still"] == pytest.approx(2 + driving.QUIET, abs=0.1)
    assert limits.worked(task) == pytest.approx(0, abs=0.1)  # neither counts as Toby's own time


def test_a_finished_task_says_where_its_time_went(caplog):
    caplog.set_level(logging.INFO, "toby.timing")

    def work(text):
        with timing.part("looking"):
            time.sleep(0.12)
        return "ok", True

    over = []
    runner = tasks.Runner(work, over.append)
    runner.submit("message Mom that I'm ill")
    end = time.time() + 5
    while not over and time.time() < end:
        time.sleep(0.01)
    said = [m for m in caplog.messages if " took " in m]
    assert len(said) == 1 and "looking 0.1s" in said[0] and "ill" not in caplog.text


def test_looking_goes_by_the_clock_but_at_least_twice(clock):
    def count(cost):
        n = 0
        for _ in timing.looks(5, 0.25):
            clock.sleep(cost)
            n += 1
        return n

    assert count(0) == 20 and count(1) == 4 and count(8) == 2


def test_a_request_counts_understanding_and_remembering(assistant, task, monkeypatch):
    kept = []
    monkeypatch.setattr(assistant, "quick_intent", lambda text: time.sleep(0.02))
    monkeypatch.setattr(core.memory, "remember_chat", lambda text, reply, others: time.sleep(0.02) or kept.append(reply))
    monkeypatch.setattr(assistant.brain, "ask", lambda *a, **k: "It rains.")
    assert assistant.handle("will it rain in Pune") == ("It rains.", True)
    assert kept == ["It rains."] and {"understanding", "remembering"} <= task.times.keys()
