"""Saved reminders and timers: none is lost, none is said twice. The clock, the bar and the person are fakes."""

import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from test_overlay import ov, stub_window_manager, texts  # noqa: F401  (ov: a fixture)

from toby import buddy, config, reminders, shield, tools, winapi

REAL = subprocess.run, subprocess.Popen  # the other tests start no programs (conftest)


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
    monkeypatch.setattr(tools, "time", clock)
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


# ---- timers: a restart, sleep and a changed clock ----------------------------------------

def test_a_timer_goes_on_after_a_restart(bar):
    tools.set_timer(10, "tea")
    bar.later(240)
    bar.restart()
    bar.later(0)
    [tea] = tools.active_timers()
    assert (tea.label, tea.total) == ("tea", 600) and tea.ends - bar.clock == pytest.approx(360)
    bar.later(355)
    assert bar.said == [] and tools.active_timers()
    bar.later(5)
    bar.later(5)
    assert bar.said == ["Time's up: tea"] and not tools.active_timers()
    bar.restart()
    bar.later(100)
    assert bar.said == ["Time's up: tea"]


def test_a_timer_that_ended_while_toby_was_off_is_told_when_he_starts(bar):
    tools.set_timer(10, "tea")
    ended = reminders.clock(bar.clock + 600)
    bar.restart()
    bar.now, bar.clock = 5.0, bar.clock + 5000  # the PC was off too: the steady clock begins again
    bar.later(0)
    bar.later(5)
    bar.later(100)
    assert bar.said == [f"Time's up: tea. It ended at {ended}."]


def test_a_timer_that_ends_while_the_pc_sleeps_is_told_when_it_wakes(bar):
    tools.set_timer(10, "tea")
    ended = reminders.clock(bar.clock + 600)
    bar.later(4000)
    assert bar.said == [f"Time's up: tea. It ended at {ended}."]


@pytest.mark.parametrize("moved", [3600, -3600])
def test_a_changed_clock_does_not_change_how_long_a_timer_takes(bar, moved):
    tools.set_timer(10, "tea")
    bar.later(60)
    bar.clock += moved
    bar.later(5)
    [tea] = tools.active_timers()
    assert tea.ends - bar.clock == pytest.approx(535)
    bar.restart()  # and what is saved is right again too
    bar.later(530)
    assert bar.said == []
    bar.later(5)
    assert bar.said == ["Time's up: tea"]


def test_a_clock_put_back_while_toby_was_off_makes_no_timer_longer_than_it_was(bar):
    tools.set_timer(10, "tea")
    bar.restart()
    bar.clock -= 86400
    bar.later(0)
    assert tools.active_timers()[0].ends - bar.clock == pytest.approx(600)


def test_a_timer_waits_for_nothing_and_comes_again_if_nobody_was_there(bar):
    tools.set_timer(1, "tea")
    bar.full, bar.idle = True, 900
    bar.later(60)
    assert bar.said == ["Time's up: tea"]  # over a full screen too
    bar.later(300)
    bar.idle = 1
    bar.later(5)
    assert bar.said[1:] == [f"Time's up: tea. It ended at {reminders.clock(bar.clock - 305)}. "
                            "I'm not sure you saw this one, so here it is again."]


def test_a_full_disk_does_not_nag_an_empty_room(bar, monkeypatch):
    tools.set_timer(1, "tea")
    bar.idle = 900
    monkeypatch.setattr(config, "write_file", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    for _ in range(100):
        bar.later(5)
    assert bar.said == ["Time's up: tea"]


def test_a_cancelled_timer_stays_away_after_a_restart(bar):
    tools.set_timer(10, "tea")
    tools.set_timer(action="cancel", label="tea")
    bar.restart()
    bar.later(5000)
    assert bar.said == [] and not tools.active_timers()


def test_the_real_bell_rings_on_time_and_once():
    said = []
    buddy.start(lambda m: said.append(m.text))
    tools.set_timer(0.0005, "tea")  # 30 ms
    time.sleep(0.4)
    reminders.tick()
    assert said == ["Time's up: tea"]


def test_two_timers_at_once_are_both_on_the_screen(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "_come_by", lambda: None)
    messages = [buddy.Message(f"Time's up: {what}", "timer", True) for what in ("tea", "eggs")]
    for m in messages:
        ov._on_buddy(m)
    assert "Time's up: tea" in texts(ov) and "Time's up: eggs" in texts(ov) and all(m.drawn for m in messages)


def test_a_timer_while_you_share_your_screen_keeps_its_name_for_later(ov, monkeypatch):  # noqa: F811
    sharing = [True]
    monkeypatch.setattr(buddy, "sharing_screen", lambda: sharing[0])
    shown = []
    buddy.start(shown.append)
    tools.set_timer(0.0005, "the clinic")
    time.sleep(0.4)
    [ring] = shown
    ov._on_buddy(ring)
    assert "Time's up." in texts(ov) and "clinic" not in texts(ov) and not ring.drawn
    sharing[0] = False
    shield.reset()
    buddy.pump()
    assert shown == [ring, ring]
    ov._on_buddy(ring)
    assert "Time's up: the clinic" in texts(ov) and ring.drawn


def test_snoozing_one_that_was_said_again_makes_it_new(bar):
    due(bar)
    bar.idle = 900
    bar.later(61)
    bar.later(100)
    bar.idle = 1
    bar.later(5)
    assert bar.said == ["Reminder: call Sam", AGAIN]
    tools.set_timer(10, action="snooze")
    bar.idle = 900
    bar.later(601)
    assert bar.said[2:] == ["Reminder: call Sam"]


# ---- a crash at the worst moment ---------------------------------------------------------
# A real process with a pretend bar, stopped at exactly that point; then a new one on the same files.

TOBY = """
import os, sys, time
from toby import buddy, reminders, winapi

stop, kind = sys.argv[1:]
winapi.locked, winapi.idle_seconds, winapi.window_names = lambda: False, lambda: 0.0, lambda: []
winapi.front_window = lambda: winapi.Front(1, "game.exe", True) if stop == "while it waits" else None
crash = lambda *a: os._exit(9)

def show(message):
    if stop == "right before":
        crash()
    print(message.text, flush=True)
    message.drawn = time.monotonic()
    if stop == "right after":
        crash()

buddy.start(show)
reminders.GLANCE = 0.05
if stop == "before it is noted":
    reminders._showing = crash
if kind == "reminder":
    reminders.put({"at": time.time() - 1, "text": "call Sam"})
elif kind == "timer":
    reminders.timer("call Sam", 0.01)
    time.sleep(0.02)
reminders.tick()
time.sleep(0.1)
reminders.settle()
crash()
"""


@pytest.fixture
def one_run(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", REAL[1])
    return lambda stop, kind="": _run(tmp_path, stop, kind)


def _run(home, stop, kind):
    env = {**os.environ, "TOBY_HOME": str(home), "PYTHONPATH": os.getcwd()}
    done = REAL[0]([sys.executable, "-c", TOBY, stop, kind], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 9, done.stderr
    return done.stdout.splitlines()


@pytest.mark.parametrize("kind, words", [("reminder", "Reminder: call Sam"), ("timer", "Time's up: call Sam")])
@pytest.mark.parametrize("stop, first, then", [
    ("before it is noted", 0, "plain"), ("right before", 0, "again"), ("right after", 1, "again"), ("later", 1, "")])
def test_a_crash_loses_nothing(one_run, kind, words, stop, first, then):
    assert one_run(stop, kind) == [words] * first
    again = f"{words}. I'm not sure you saw this one, so here it is again."
    assert one_run("later") == {"plain": [words], "again": [again], "": []}[then]
    assert one_run("later") == []


def test_a_crash_while_it_waits_for_a_good_moment(one_run):
    assert one_run("while it waits", "reminder") == []
    assert one_run("later") == ["Reminder: call Sam"]
    assert one_run("later") == []


def test_the_real_bar_says_when_it_was_on_the_screen(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 0.0)
    buddy.start(ov._on_buddy)
    reminders.put({"at": time.time() - 1, "text": "call Sam"})
    reminders.tick()
    assert "Reminder: call Sam" in texts(ov) and "shown" in reminders._load()[0]
    monkeypatch.setattr(reminders, "GLANCE", 0)
    monkeypatch.setattr(ov, "_fade", lambda *a: None)
    ov._asleep()
    assert reminders._load() == []
