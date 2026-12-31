"""The third day you ask for the same thing at about the same time, Toby offers to do it by himself."""

import datetime as dt

import pytest
from test_hands import toby  # noqa: F401  (a fixture)

from toby import automations, buddy, config, habits, tasks

NOW = dt.datetime.now().replace(hour=9, minute=12, second=0, microsecond=0)  # today, so never close to midnight


@pytest.fixture
def days(toby, cfg, pc, monkeypatch):  # noqa: F811
    """ask(days ago, "9:05", what you said): the clock says so, and Toby does it. Returns what he offers then."""
    config.save(cfg)
    shown = []
    buddy.start(shown.append, cfg)

    def ask(ago, clock, said="open spotify"):
        hour, minute = map(int, clock.split(":"))
        at = (NOW - dt.timedelta(days=ago)).replace(hour=hour, minute=minute).timestamp()
        with monkeypatch.context() as m:
            m.setattr(habits.time, "time", lambda: at)  # the same module everywhere, so also in the log
            m.setattr(tasks, "current", lambda task=tasks.Task(1, said): task)
            assert toby.handle(said)[1]
        out, shown[:] = [m for m in shown if m.kind == habits.KIND], []
        for m in out:
            m.shown = habits.time.time()  # you see it now
        return out
    return ask


def test_the_third_time_he_offers_and_your_yes_makes_a_rule(toby, days):  # noqa: F811
    assert not days(4, "9:05") and not days(2, "9:20")
    offer = days(0, "9:12")[0]
    assert "3 days" in offer.text and "every day at 09:05: " in offer.text and "spotify" in offer.text.lower()
    assert not automations.rules()
    reply, ok = toby.handle("yes please")
    assert ok and "every day at 09:05" in reply
    rule = automations.rules()[0]
    assert rule["trigger"] == "time" and rule["value"] == "09:05" and rule["steps"][0]["tool"] == "open_app"
    assert buddy.undo()[1] and not automations.rules()


def test_he_offers_the_same_thing_only_once(toby, days):  # noqa: F811
    days(3, "9:00"), days(2, "9:00")
    assert days(1, "9:00")
    assert toby.handle("no thanks") == ("Okay, not today.", True)
    assert not days(0, "9:00") and not automations.rules()


@pytest.mark.parametrize("before", [
    [(2, "9:00")],  # twice
    [(0, "8:50"), (0, "9:00")],  # three times on one day
    [(2, "9:00"), (1, "15:00")],  # at other times
    [(16, "9:00"), (15, "9:00")],  # long ago
])
def test_no_offer_when_it_is_no_habit(days, before):
    for ago, clock in before:
        days(ago, clock)
    assert not days(0, "9:12")


def test_no_offer_when_learning_is_off(days, cfg):
    cfg["learn"] = False
    days(2, "9:00"), days(1, "9:00")
    assert not days(0, "9:00")


def test_only_what_needs_nobody(toby, days, monkeypatch):  # noqa: F811
    monkeypatch.setattr(habits, "usual", lambda whats, now: "09:00")
    one = ("open_app", {"name": "spotify"}, "opening spotify")
    for did in ([("message_contact", {"to": "Sam", "text": "hi"}, "x")], [one, ("read_window", {}, "x")], [("media_keys", {"action": "next"}, "x")], []):
        habits.look(did, toby.cfg)
        assert buddy.current() is None
    task = tasks.Task(1, "open spotify", afar=True)
    monkeypatch.setattr(tasks, "current", lambda: task)
    habits.look([one], toby.cfg)
    assert buddy.current() is None
    monkeypatch.setattr(tasks, "current", lambda: None)
    habits.look([one], toby.cfg)
    assert buddy.current().kind == habits.KIND


def test_a_rule_that_is_there_already_is_not_offered(toby, days):  # noqa: F811
    automations._add({"id": "1", "trigger": "app_opens", "value": "word", "does": "", "paused": False,
                      "steps": [{"tool": "open_app", "args": {"name": "spotify"}}]})
    days(2, "9:00"), days(1, "9:00")
    assert not days(0, "9:00")


def test_a_full_disk_does_not_spoil_the_job(toby, days, monkeypatch):  # noqa: F811
    def full(*a):
        raise OSError("no space left")

    days(3, "9:00"), days(2, "9:00")
    with monkeypatch.context() as m:
        m.setattr(habits, "look", full)
        assert toby.handle("open spotify")[1]
    assert days(1, "9:00")
    monkeypatch.setattr(automations, "_add", full)
    assert not toby.handle("yes")[1] and not automations.rules()
