"""End-of-day wrap: the clock, the calendar and the desktop are all pretend."""

import datetime as dt

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, config, tools, wrap
from toby.tasks import Runner


@pytest.fixture
def at(monkeypatch):
    """at(18, 5) sets the time of day; the date stays 5 March 2030."""
    class Clock(dt.datetime):
        hm = (9, 0)

        @classmethod
        def now(cls, tz=None):
            return cls(2030, 3, 5, *cls.hm)

    class Day(dt.date):
        @classmethod
        def today(cls):
            return cls(2030, 3, 5)

    monkeypatch.setattr(wrap.dt, "datetime", Clock)
    monkeypatch.setattr(wrap.dt, "date", Day)
    return lambda *hm: setattr(Clock, "hm", hm)


@pytest.fixture
def agenda(monkeypatch):
    def use(answer, risk="read"):
        def fn(day):
            if isinstance(answer, Exception):
                raise answer
            assert day == (dt.date.today() + dt.timedelta(days=1)).isoformat()
            return answer

        spec = {**tools.TOOLS["system_status"], "fn": fn, "risk": risk}
        monkeypatch.setitem(tools.TOOLS, "calendar_agenda", spec)
    return use


def test_off_until_you_turn_it_on(at, cfg):
    at(23, 0)
    assert cfg["day_wrap"] == "" and not wrap.due(cfg)


def test_once_a_day_after_the_time_you_chose(at, cfg):
    assert "every day" in wrap.set_time(cfg, "18:00")
    at(17, 59)
    assert not wrap.due(cfg)
    at(18, 20)  # Toby was busy, or only just started
    assert wrap.due(cfg) and not wrap.due(cfg)
    assert "starting tomorrow" in wrap.set_time(cfg, "17:00") and not wrap.due(cfg)
    wrap.set_time(cfg, "")
    assert not wrap.due(cfg)


def test_three_lines(cfg, agenda):
    agenda("Wed 6 Mar all day Holiday\nWed 6 Mar 09:00-09:15 Standup @ Room 2\nWed 6 Mar 12:00-13:00 Lunch")
    for what, extra in (("reading notes", {"changed": False}), ("creating 'a'", {}), ("creating 'a'", {}),
                        ("adding to 'b'", {}), ("running x", {"ok": False})):
        buddy.record(what, **extra)
    runner = Runner(None, None)
    tools.set_timer(5, "tea")
    try:
        said = wrap.lines(cfg, wrap.still_open(runner) + ["task 3, my mail"])
    finally:
        buddy.take_undo()()
    assert said.splitlines() == [
        "Done today: creating 'a', adding to 'b'. 4 things in all.",
        "Still open: the tea timer; task 3, my mail.",
        "Tomorrow starts with: 09:00-09:15 Standup @ Room 2."]


def test_calendar_problems_do_not_spoil_it(cfg, agenda):
    assert wrap.lines(cfg, []) == "A quiet day: nothing done by me today.\nNothing left open."  # not connected
    agenda("nothing on Wed 6 Mar")
    assert wrap.tomorrow(cfg) == "Nothing in your calendar tomorrow."
    agenda(OSError("offline"))
    assert "couldn't reach" in wrap.tomorrow(cfg)
    cfg["permissions"] = {"calendar_agenda": "ask"}  # nobody is there to ask
    assert wrap.tomorrow(cfg) == ""


@pytest.mark.parametrize("text, wanted", [
    ("wrap up my day", ("now", "")), ("wrap up my day at 6 pm", ("on", "18:00")),
    ("wrap up my day every day at 6", ("on", "18:00")), ("turn on the end-of-day wrap", ("on", "18:00")),
    ("set my day wrap to 21:30", ("on", "21:30")), ("wrap up my day at noonish", ("ask", "")),
    ("turn off the day wrap", ("off", "")), ("show me my day", None), ("wrap up this essay", None)])
def test_what_you_say(text, wanted):
    assert wrap.understand(text) == wanted


@pytest.mark.parametrize("text, time", [
    ("6:30pm", "18:30"), ("6 am", "06:00"), ("12 am", "23:59"), ("12pm", "12:00"), ("06:30", "06:30"),
    ("9 o'clock", "21:00"), ("25", ""), ("6:75", ""), ("later", "")])
def test_times(text, time):
    assert wrap.clock(text) == time


def test_turning_it_on_by_talking_is_saved(assistant, at):
    assert "at 18:00" in assistant.handle("Wrap up my day at 6 pm")[0]
    assert config.load()["day_wrap"] == "18:00"
    assert "quiet day" in assistant.handle("wrap up my day")[0].lower()
    assistant.handle("turn off the day wrap")
    assert config.load()["day_wrap"] == ""


def test_it_arrives_as_one_message(hud_ov, monkeypatch):  # noqa: F811
    shown = []
    buddy.start(shown.append, hud_ov.cfg)
    hud_ov.cfg["day_wrap"] = "00:01"
    hud_ov._pump_buddy()
    assert wait_until(hud_ov, lambda: shown)
    hud_ov._pump_buddy()
    assert len(shown) == 1 and shown[0].asked and "Nothing left open." in shown[0].text


def test_settings(hud_ov):  # noqa: F811
    hud_ov._set_wrap(wrap.DEFAULT)
    hud_ov._move_wrap(30)
    assert hud_ov.cfg["day_wrap"] == "18:30"
    for _ in range(20):
        hud_ov._move_wrap(30)
    assert hud_ov.cfg["day_wrap"] == "23:30"  # never past midnight
