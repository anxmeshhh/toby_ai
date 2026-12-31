"""How long it takes from Esc until everything has stopped. Real threads and the real clock, but pretend keys and windows.
`python -m pytest -s tests/test_stop_speed.py` prints the numbers."""

import math
import random
import threading
import time

import pytest
from test_hands import CHAT, desk  # noqa: F401
from test_overlay import ov, pump  # noqa: F401

from toby import driving, tasks, tools, uia, winapi

SLEEP, CLOCK = time.sleep, time.monotonic
RUNS, TARGET = 12, 0.150  # runs per kind of work; seconds for 95 of 100


@pytest.fixture
def keys(desk, monkeypatch):  # noqa: F811
    """Esc, and when a key was pressed in the pretend window."""
    monkeypatch.setattr(time, "sleep", SLEEP)  # desk only moves the clock on
    monkeypatch.setattr(time, "monotonic", CLOCK)
    monkeypatch.setattr(winapi, "escape_pressed", lambda: (desk.esc.is_set(), desk.esc.clear())[0])
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 999.0)
    monkeypatch.setattr(uia, "cursor", lambda: None)
    monkeypatch.setattr(driving, "watch_typing", True)
    desk.esc, desk.typed = threading.Event(), []
    desk.on_type = lambda: desk.typed.append(CLOCK())
    return desk


def typing(o):
    tools.type_text(winapi.window(CHAT), "on my way, see you at the station at eight", message=True)


def countdown(o):
    driving.last_chance("sending to Mom", "on my way")


def last_moment(o):
    with driving.hands("sending to Mom"):
        driving.last_moment()
        driving.check("sent nothing")


def question(o):
    if o.assistant._ask_you("Toby wants to: send it. Allow?", "", {}):
        raise AssertionError("nobody said yes")


def next_try(o):
    o.assistant.run_tool("system_status", {})


def measure(o, keys, work):
    """Seconds from Esc to the end of `work`. Another job holds the keyboard when `work` doesn't, or Esc would be yours."""
    task, ended, ready = tasks.Task(1, "x", status="running"), [], threading.Event()

    def run():
        tasks._local.task = task
        ready.set()
        try:
            work(o)
        except tools.ToolError:
            pass
        ended.append(CLOCK())

    def other():
        with driving.hands("typing elsewhere") as drive:
            drive.stopped.wait(5)

    jobs = [threading.Thread(target=run, daemon=True)]
    if work in (question, next_try):
        jobs.append(threading.Thread(target=other, daemon=True))
    for job in jobs:
        job.start()
    ready.wait(5)
    pump(o, 0.12 + random.random() * 0.1)
    keys.typed.clear()
    assert not ended, f"{work.__name__} was over before Esc"
    began = CLOCK()
    keys.esc.set()
    while not ended and CLOCK() - began < 5:
        pump(o)
        SLEEP(0.002)
    for job in jobs:
        job.join(5)
    assert task.cancelled.is_set() and driving.now() is None and not driving._held
    assert not [t for t in keys.typed if t > ended[0]]
    return ended[0] - began


def test_esc_stops_everything_fast(ov, keys, monkeypatch):  # noqa: F811
    def broken():
        raise ConnectionError("no internet")

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", broken)
    monkeypatch.setattr("toby.limits.RETRIES", 6)
    for _ in range(2):  # a busy PC gets a second go
        took = {work.__name__: sorted(measure(ov, keys, work) for _ in range(RUNS))
                for work in (typing, countdown, last_moment, question, next_try)}
        every = sorted(t for times in took.values() for t in times)
        p95 = every[math.ceil(0.95 * len(every)) - 1]
        print(f"\nEsc to stopped, {len(every)} runs: p95 {p95 * 1000:.0f} ms, worst {every[-1] * 1000:.0f} ms;",
              ", ".join(f"{name} worst {times[-1] * 1000:.0f}" for name, times in took.items()))
        if p95 < TARGET:
            break
    assert p95 < TARGET
