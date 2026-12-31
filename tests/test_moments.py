"""When Toby is quiet: the microphone, the window in front and the clock are all pretend."""

import datetime as dt
import time
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, chat, config, moments, tasks, winapi


@pytest.fixture
def scene(monkeypatch):
    """scene(call=…, full=…): what is going on at the PC."""
    def use(call=False, full=False):
        monkeypatch.setattr(winapi, "mic_in_use", lambda: call)
        monkeypatch.setattr(winapi, "front_window", lambda: SimpleNamespace(hwnd=1, exe="game.exe", full_screen=full))
    use()
    return use


@pytest.fixture
def at(monkeypatch):
    """at(14, 0) sets the time of day; the date stays 5 March 2030."""
    class Clock(dt.datetime):
        hm = (14, 0)

        @classmethod
        def now(cls, tz=None):
            return cls(2030, 3, 5, *cls.hm)

    monkeypatch.setattr(moments.dt, "datetime", Clock)
    return lambda *hm: setattr(Clock, "hm", hm)


@pytest.mark.parametrize("text, hour, wanted", [
    ("don't disturb me until 5", 14, (5, 17, 0)), ("do not disturb me until 5 am", 23, (6, 5, 0)), ("please don't disturb me until 4:30 pm", 14, (5, 16, 30)),
    ("don't disturb me until 9", 8, (5, 9, 0)), ("don't disturb me until 9", 20, (5, 21, 0)), ("leave me alone until 1", 23, (6, 1, 0)),
    ("don't disturb me", 14, (5, 15, 0)), ("i'm in a meeting", 14, (5, 15, 0)), ("be quiet for half an hour", 14, (5, 14, 30)),
    ("i'm in a call for 20 minutes", 14, (5, 14, 20)), ("don't disturb me for 2 hours", 14, (5, 16, 0))])
def test_until_when(text, hour, wanted, at, cfg):
    at(hour, 0)
    assert moments.understand(text, cfg).startswith("Okay, I'm quiet until")
    assert cfg["quiet_by_hand"] == ["quiet", dt.datetime(2030, 3, *wanted).timestamp()]


@pytest.mark.parametrize("text", ["leave me alone", "be quiet", "i'm in a good mood", "disturb me", "remind me in a meeting", "you can speak english"])
def test_not_about_this(text, cfg):
    assert moments.understand(text, cfg) is None and cfg["quiet_by_hand"] == []


def test_a_time_he_cant_read_changes_nothing(cfg):
    assert "Until when?" in moments.understand("don't disturb me until later", cfg) and cfg["quiet_by_hand"] == []
    assert "Until when?" in moments.understand("don't disturb me for 900 hours", cfg)


def test_a_call_a_game_and_nothing(scene, cfg):
    for what, heard, answered in ({}, True, True), ({"call": True}, False, False), ({"full": True}, False, True), \
            ({"call": True, "full": True}, False, False):
        scene(**what)
        assert (not moments.silent(cfg), not moments.silent(cfg, called=True)) == (heard, answered), what


def test_a_meeting_in_the_calendar_counts_too(scene, cfg, monkeypatch):
    monkeypatch.setattr(chat, "in_meeting", lambda: True)
    assert moments.why(cfg) == "call"
    cfg["quiet_in_calls"] = False
    assert moments.why(cfg) == ""


def test_what_you_say_always_wins(scene, cfg, assistant):
    scene(call=True)
    assert assistant.handle("you can talk again")[0] == "Okay, I'll talk again."
    assert not moments.why(assistant.cfg) and config.load()["quiet_by_hand"][0] == "talk"
    scene()
    assistant.handle("Don't disturb me for an hour")
    assert moments.silent(assistant.cfg, called=True)
    assistant.cfg["quiet_by_hand"][1] -= 3700  # the hour is over
    assert not moments.why(assistant.cfg)


def test_messages_wait_for_the_end_of_the_call(scene, cfg):
    shown = []
    buddy.start(shown.append, cfg)
    scene(call=True)
    assert not buddy.notify("Your page changed.", "watch", asked=True)
    buddy.notify("Time's up: tea.", "timer", asked=True, urgent=True)
    buddy.pump(natural_break=True)
    assert [m.kind for m in shown] == ["timer"]
    scene()
    buddy.pump(natural_break=True)
    assert [m.kind for m in shown] == ["timer", "watch"]


def test_late_at_night_he_suggests_nothing(scene, cfg, monkeypatch):
    shown = []
    buddy.start(shown.append, cfg)
    monkeypatch.setattr(buddy, "_late", lambda: True)
    buddy.notify("Shall I tidy your downloads?", "tidy")
    buddy.notify("Your page changed.", "watch", asked=True)
    assert [m.kind for m in shown] == ["watch"]
    monkeypatch.setattr(buddy, "_late", lambda: False)
    buddy.pump(natural_break=True)
    assert [m.kind for m in shown] == ["watch", "tidy"]


def test_what_is_really_said_aloud(hud_ov, scene):  # noqa: F811
    said = []
    hud_ov.voice = SimpleNamespace(say=lambda text, **k: said.append(text), stop=lambda: None, talking=lambda: False)
    hud_ov.muted = False
    del hud_ov.speak  # the real one, not the fixture's

    def all_of_it():
        said.clear()
        hud_ov._on_notify("Time's up: tea.")
        for spoken in (False, True):
            hud_ov._on_task_done(tasks.Task(1, "battery", spoken, reply=f"80 percent, {spoken}", ok=True, status="done", started=time.time()))
        return said

    assert len(all_of_it()) == 3
    scene(full=True)
    assert all_of_it() == ["Time's up: tea.", "80 percent, True"]
    scene(call=True)
    assert all_of_it() == []


def test_settings(hud_ov):  # noqa: F811
    hud_ov._show_settings("In calls")
    hud_ov._toggle_calls()
    assert config.load()["quiet_in_calls"] is False
