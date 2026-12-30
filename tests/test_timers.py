"""Timers by words: cancel, change, list, and reminders for another day. No AI: it would fail the test."""

import time

import pytest

from toby import buddy, core, orchestrator, reminders, tasks, timers, tools


@pytest.fixture
def say(cfg, events):
    """say(text) -> Toby's answer. Timers never go off by themselves here."""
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


# ---- snooze, change, cancel and undo: always the right one --------------------------------

@pytest.fixture
def rang():
    """rang("tea"): that timer goes off now."""
    said = []
    buddy.start(lambda m: said.append(m.text))

    def ring(*labels):
        for label in labels:
            tools.set_timer(5, label)
        for t in tools.active_timers():
            if t.label in labels:
                t.until = time.monotonic()
        reminders.tick()
        return said
    return ring


@pytest.mark.parametrize("words, minutes", [("snooze", 10), ("Snooze it for 5 minutes", 5), ("snooze the tea timer for 1 hour", 60),
                                            ("snooze 15 min", 15), ("remind me again in 20 minutes", 20)])
def test_snooze(say, rang, words, minutes):
    tools.set_timer(30, "cake")
    assert rang("tea") == ["Time's up: tea"] and left() == {"cake": 30}
    assert say(words).startswith("Okay, I'll say it again at ") and left() == {"cake": 30, "tea": minutes}
    assert buddy.undo()[1] and left() == {"cake": 30}


def test_snooze_is_about_the_last_one_and_never_a_guess(say, rang, monkeypatch):
    rang("eggs")
    monkeypatch.setattr(reminders, "_rang", [(at - 300, i) for at, i in reminders._rang])
    rang("tea")
    assert say("snooze").endswith(": tea.") and left() == {"tea": 10}
    rang("bread", "soup")
    assert say("snooze") == "Which one: the bread timer, or the soup timer." and left() == {"tea": 10}
    assert say("snooze the soup timer").endswith(": soup.") and set(left()) == {"tea", "soup"}


def test_snooze_without_anything_is_about_something_else(say):
    tools.set_timer(10, "tea")
    assert say("snooze") == "(the AI)" and left() == {"tea": 10}


def test_a_snoozed_reminder_stays_a_reminder(say, monkeypatch):
    said = []
    buddy.start(lambda m: said.append(m.text))
    reminders.put({"at": time.time() - 1, "text": "pay the rent"})
    reminders.tick()
    assert said == ["Reminder: pay the rent"] and not reminders.saved()
    assert say("snooze for 2 hours").endswith(": pay the rent.")
    [again] = reminders.saved()
    assert again["at"] == pytest.approx(time.time() + 7200, abs=5) and not left()


def test_twins_change_one_and_undo_that_one(say):
    tools.set_timer(10, "tea")
    tools.set_timer(10, "tea")
    say("add 5 minutes to the tea timer")
    ends = {t.id: round(t.total / 60) for t in tools.active_timers()}
    assert sorted(ends.values()) == [10, 15]
    assert buddy.undo()[1] and {t.id: round(t.total / 60) for t in tools.active_timers()} == dict.fromkeys(ends, 10)


def test_a_reminder_can_be_moved_and_put_back(say):
    say("remind me in 3 days to pay the rent")
    [kept] = reminders.saved()
    assert say("add 2 hours to the rent reminder").startswith("The pay the rent reminder now comes on ")
    [moved] = reminders.saved()
    assert moved == {**kept, "at": pytest.approx(kept["at"] + 7200)}
    assert buddy.undo()[1] and reminders.saved() == [kept]
    say("change the rent reminder to 5 days")
    assert reminders.saved()[0]["at"] == pytest.approx(time.time() + 5 * 86400, abs=5)
    assert "so I can't" in say("take 9 days off the rent reminder")


def test_undo_never_brings_back_what_already_went_off(say, rang):
    tools.set_timer(10, "tea")
    say("add 5 minutes")
    rang("tea")
    assert "already gone off" in buddy.undo()[0] and not left()


def test_undo_of_all_puts_back_those_still_running(say, rang):
    tools.set_timer(10, "tea")
    tools.set_timer(20, "cake")
    say("add 5 minutes to all timers")
    for t in tools.active_timers():
        t.until = time.monotonic() if t.label == "tea" else t.until
    reminders.tick()
    assert buddy.undo()[1] and left() == {"cake": 20}
