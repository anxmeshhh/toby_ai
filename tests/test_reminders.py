"""Saved reminders and timers: none is lost, none is said twice. The clock, the bar and the person are fakes."""

import json
import time
from types import SimpleNamespace

import pytest

from toby import buddy, config, reminders, tools, winapi


def twins(*items):
    """A file as Toby saved it before reminders had numbers."""
    config.ensure_home()
    reminders.FILE.write_text(json.dumps(list(items)), "utf-8")
    return reminders.FILE.read_bytes()


# ---- each has its own number -------------------------------------------------------------

def test_deleting_one_of_two_identical_reminders_leaves_its_twin():
    same = {"at": 9e9, "text": "pay the rent"}
    reminders.put(dict(same))
    back = reminders.put(dict(same))
    first, second = reminders.saved()
    assert first["id"] != second["id"]
    back()
    assert reminders.saved() == [first]


def test_cancel_by_words_takes_one_twin_and_undo_brings_that_one_back():
    for _ in range(2):
        reminders.put({"at": 9e9, "text": "pay the rent"})
    before = reminders.saved()
    tools.set_timer(action="cancel", label="rent reminder")
    [left] = reminders.saved()
    buddy.take_undo()()
    assert left in before and sorted(i["id"] for i in reminders.saved()) == sorted(i["id"] for i in before)


def test_an_old_file_is_converted_once_and_kept():
    old = twins({"at": 9e9, "text": "a"}, {"at": 9e9, "text": "a"}, {"at": 8e9, "text": "naïve"})
    found = reminders.saved()
    assert [(i["at"], i["text"]) for i in found] == [(9e9, "a"), (9e9, "a"), (8e9, "naïve")]
    assert len({i["id"] for i in found}) == 3
    copy = config.HOME / "reminders.before-ids.json"
    assert copy.read_bytes() == old
    converted = reminders.FILE.read_bytes()
    assert reminders.saved() == found and reminders.FILE.read_bytes() == converted and copy.read_bytes() == old


def test_a_file_that_cannot_be_read_now_is_not_emptied(monkeypatch):
    reminders.put({"at": 9e9, "text": "one"})

    def locked(path, kind):
        raise PermissionError(path)

    with monkeypatch.context() as m:
        m.setattr(config, "_saved", locked)
        with pytest.raises(OSError):
            reminders.put({"at": 9e9, "text": "two"})
    assert [i["text"] for i in reminders.saved()] == ["one"]


def test_an_old_file_on_a_full_disk_keeps_the_same_numbers(monkeypatch):
    twins({"at": 9e9, "text": "a"}, {"at": 9e9, "text": "a"})
    with monkeypatch.context() as m:
        m.setattr(config, "write_file", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        assert reminders.saved() == reminders.saved() and len({i["id"] for i in reminders.saved()}) == 2


# ---- only gone once you have seen it -----------------------------------------------------

@pytest.fixture
def bar(monkeypatch):
    """A pretend bar with somebody at the keyboard. later(s) lets time go by; restart() is a new Toby on the same files."""
    class Bar:
        now, clock, idle, full, draws = 1000.0, 1.8e9, 0.0, False, True  # now: the steady clock; clock: the one you can set

        def __init__(self):
            self.said = []
            self.restart()

        def restart(self):
            reminders.reset()
            buddy.start(self.show)

        def show(self, message):
            self.said.append(message.text)
            message.drawn = self.now if self.draws else 0.0

        def later(self, seconds):
            self.now, self.clock = self.now + seconds, self.clock + seconds
            reminders.tick()
            buddy.pump()

    b = Bar.__new__(Bar)
    clock = SimpleNamespace(**{k: getattr(time, k) for k in dir(time) if not k.startswith("_")})
    clock.time, clock.monotonic = lambda: b.clock, lambda: b.now
    monkeypatch.setattr(reminders, "time", clock)
    monkeypatch.setattr(buddy, "time", clock)
    monkeypatch.setattr(reminders.threading, "Timer", FakeTimer)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: b.idle)
    monkeypatch.setattr(winapi, "front_window", lambda: winapi.Front(1, "game.exe", True) if b.full else None)
    b.__init__()
    return b


class FakeTimer:
    """threading.Timer that never goes off by itself: the test moves the clock."""

    def __init__(self, seconds, do):
        pass

    def start(self):
        pass

    cancel = start


AGAIN = "Reminder: call Sam. I'm not sure you saw this one, so here it is again."


def due(bar, text="call Sam"):
    reminders.put({"at": bar.clock + 60, "text": text})


def test_it_is_said_once_and_gone_once_seen(bar):
    due(bar)
    bar.later(30)
    assert bar.said == []
    bar.later(31)
    assert bar.said == ["Reminder: call Sam"] and json.loads(reminders.FILE.read_text("utf-8"))  # too soon to say you saw it
    bar.later(5)
    assert json.loads(reminders.FILE.read_text("utf-8")) == []
    bar.restart()
    bar.later(500)
    assert bar.said == ["Reminder: call Sam"]


def test_one_that_is_held_back_survives_a_restart(bar):
    due(bar)
    bar.full = True
    bar.later(61)
    bar.later(3600)
    assert bar.said == []
    bar.restart()
    bar.full = False
    bar.later(5)
    bar.later(5)
    bar.later(100)
    assert bar.said == ["Reminder: call Sam"]  # nobody saw it before, so nothing about "again"


def test_twins_that_are_due_together_are_both_said(bar):
    due(bar)
    due(bar)
    bar.later(61)
    bar.later(5)
    bar.later(100)
    assert bar.said == ["Reminder: call Sam"] * 2 and reminders._load() == []


def test_when_nobody_was_there_it_comes_once_more(bar):
    due(bar)
    bar.idle = 900
    bar.later(61)
    for _ in range(200):
        bar.later(5)
    assert bar.said == ["Reminder: call Sam"]  # not over and over to an empty room
    bar.idle = 1
    bar.later(5)
    bar.later(5)
    bar.later(100)
    assert bar.said == ["Reminder: call Sam", AGAIN] and reminders._load() == []


def test_a_locked_pc_is_nobody_there(bar, monkeypatch):
    due(bar)
    monkeypatch.setattr(winapi, "locked", lambda: True)
    bar.later(61)
    bar.later(5)
    assert reminders._load()
    bar.later(60)
    monkeypatch.setattr(winapi, "locked", lambda: False)
    bar.later(5)
    assert bar.said == ["Reminder: call Sam", AGAIN]


def test_one_that_never_got_on_the_screen_is_said_again(bar):
    due(bar)
    bar.draws = False
    bar.later(61)
    bar.later(5)
    bar.draws = True
    bar.later(60)
    assert bar.said == ["Reminder: call Sam", AGAIN]


def test_one_you_cancel_while_it_waits_is_not_said(bar):
    due(bar)
    bar.full = True
    bar.later(61)
    [waiting] = reminders.saved()
    reminders.drop(waiting["id"])
    bar.full = False
    bar.later(5)
    assert bar.said == []


def test_a_full_disk_loses_nothing_and_says_nothing_twice(bar, monkeypatch):
    due(bar)
    with monkeypatch.context() as m:
        m.setattr(config, "write_file", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        bar.later(61)
        for _ in range(30):
            bar.later(5)
    bar.later(5)
    assert bar.said == ["Reminder: call Sam"] and reminders._load() == []


def test_going_to_sleep_says_the_waiting_ones_and_keeps_them_while_others_look(bar, monkeypatch):
    due(bar)
    bar.full = True
    bar.later(61)
    monkeypatch.setattr(buddy, "sharing_screen", lambda: True)
    assert buddy.goodbye() == []
    bar.restart()
    bar.later(5)
    monkeypatch.setattr(buddy, "sharing_screen", lambda: False)
    assert buddy.goodbye() == ["Reminder: call Sam"]
    bar.now += 6
    reminders.settle()
    assert reminders._load() == []
