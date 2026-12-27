"""Timers by words: cancel, change, list, and reminders for another day. No AI: it would fail the test."""

import time

import pytest

from toby import buddy, core, orchestrator, reminders, tasks, timers, tools


@pytest.fixture
def say(cfg, events, monkeypatch):
    """say(text) -> Toby's answer. Timers never go off by themselves here."""
    monkeypatch.setattr(tools, "_timers", [])
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "(the AI)"
    yield lambda text: a.handle(text)[0]
    for t in tools.active_timers():
        t.cancel()


def left() -> dict[str, int]:
    """{label: minutes left}"""
    return {t.label: round((t.ends - time.time()) / 60) for t in tools.active_timers()}


def test_cancel_by_words_and_undo(say):
    tools.set_timer(10, "tea")
    assert say("Cancel the timer") == "Cancelled the tea timer." and not left()
    assert buddy.undo()[1] and left() == {"tea": 10}
    tools.set_timer(20, "call mom")
    said = say("stop the timer")
    assert said.startswith("Which one: the tea timer (10 minutes)") and len(left()) == 2  # never a guess
    assert say("cancel the reminder to call mom") == "Cancelled the call mom timer." and left() == {"tea": 10}
    assert say("cancel the pasta timer") == "There is no such timer, only the tea timer." and left() == {"tea": 10}
    tools.set_timer(5)
    assert say("cancel the 5 minute timer") == "Cancelled the 5-minute timer."
    tools.set_timer(5)
    say("stop all timers")
    assert not left() and say("cancel the timer") == "No timer is running."


@pytest.mark.parametrize("words, minutes", [
    ("add 5 minutes", 15), ("add five more minutes to the tea timer", 15), ("5 more minutes", 15), ("give me another 5 min", 15),
    ("extend the timer by an hour", 70), ("take 2 minutes off", 8), ("reduce the tea timer by 2 minutes", 8),
    ("remove 2 minutes from the timer", 8), ("make it 15 minutes", 15), ("change the timer to half an hour", 30)])
def test_change_by_words_and_undo(say, words, minutes):
    tools.set_timer(10, "tea")
    assert say(words).startswith("The tea timer now ends at ") and left() == {"tea": minutes}
    assert buddy.undo()[1] and left() == {"tea": 10}


def test_a_change_that_cannot_be_leaves_the_timer_alone(say):
    tools.set_timer(10, "tea")
    assert "has 10 minutes left" in say("take 20 minutes off") and left() == {"tea": 10}
    assert "24 hours" in say("add 30 hours") and left() == {"tea": 10}


def test_how_long_is_left(say):
    tools.set_timer(10, "tea")
    tools.set_timer(80, "cake")
    assert say("how long is left?") == "The tea timer: 10 minutes left. The cake timer: 1 hour 20 minutes left."
    assert say("how much time is left on the cake timer") == "The cake timer: 1 hour 20 minutes left."
    assert say("what timers are running?").startswith("The tea timer")


@pytest.mark.parametrize("words", ["add 5 minutes", "how long is left", "make it 15 minutes", "cancel the reminder to drink water"])
def test_without_a_timer_it_is_about_something_else(say, words):
    assert say(words) == "(the AI)"


@pytest.mark.parametrize("words", ["cancel the meeting", "stop the tea timer and open spotify", "remind me at 8 pm to call mom", "make that 15",
                                   "remind me to call mom at 8 in 2 days", "remind me to pay the rent in 3 days and open spotify"])
def test_what_the_ai_must_sort_out(say, words):
    tools.set_timer(10, "tea")
    assert timers.understand(words) is None


def test_another_day_is_kept_as_a_reminder(say):
    assert say("remind me in 3 days to pay the rent").startswith("Okay, reminder 'pay the rent' set for ")
    [kept] = reminders.saved()
    assert kept["text"] == "pay the rent" and kept["at"] == pytest.approx(time.time() + 3 * 86400, abs=5) and not left()
    assert say("what reminders do i have").startswith("The pay the rent reminder: ")
    tools.set_timer(10, "tea")
    assert say("cancel all timers") == "Cancelled the tea timer." and reminders.saved() == [kept]
    assert say("cancel the timer") == "There is no such timer, only the pay the rent reminder."
    assert say("cancel the rent reminder") == "Cancelled the pay the rent reminder." and not reminders.saved()
    assert buddy.undo()[1] and reminders.saved() == [kept]
    assert say("remind me to stretch in 10 minutes").startswith("Okay, timer 'stretch' set, ends at") and left() == {"stretch": 10}


def test_your_no_and_off_count(say, events, cfg):
    tools.set_timer(10, "tea")
    cfg["permissions"] = {"set_timer": "ask"}
    events.allow = False
    assert say("cancel the timer") == "Okay, I won't." and left() == {"tea": 10}
    cfg["permissions"] = {"set_timer": "off"}
    assert "You turned off set timer" in say("cancel the timer") and left() == {"tea": 10}


def test_the_ai_can_name_it_its_own_way():
    tools.set_timer(10, "tea")
    assert tools.set_timer(action="cancel", label="tea timer") == "Cancelled the tea timer."


def test_stop_the_timer_never_stops_a_job(cfg, events):
    runner = tasks.Runner(lambda text: (time.sleep(0.3), ("", True))[1], lambda t: None)
    runner.submit("set a timer and write about rain")
    assert orchestrator.route("cancel the timer", runner) == ("new", None)
    assert orchestrator.route("also add 5 minutes to the timer", runner) == ("new", None)


def test_make_it_15_minutes_is_the_timer_if_there_is_one(say):
    runner = tasks.Runner(lambda text: (time.sleep(0.5), ("", True))[1], lambda t: None)
    tools.set_timer(10, "tea")
    runner.submit("write a talk about rain")
    assert orchestrator.route("make it 15 minutes", runner) == ("new", None)
    assert orchestrator.route("make it shorter", runner)[0] == "redirect"
    say("cancel the timer")
    assert orchestrator.route("make it 15 minutes", runner)[0] == "redirect"  # the talk
