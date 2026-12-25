"""Speak automations (#57), with pretend windows, battery and clock."""

import datetime as dt
from types import SimpleNamespace

import pytest

from toby import automations, buddy, config, core, tasks, tools, winapi

LOFI = {"tool": "open_web", "args": {"query": "lofi", "site": "youtube"}}
CLOSE = {"tool": "close_app", "args": {"name": "discord"}}
NOON = dt.datetime(2026, 12, 23, 12, 0).timestamp()


@pytest.fixture
def world(monkeypatch):
    """What's open, and the battery. world.ran: the rules that were started."""
    w = SimpleNamespace(apps=[], battery=SimpleNamespace(percent=80, power_plugged=False), ran=[], now=NOON - 5)
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(i, t, e) for i, (t, e) in enumerate(w.apps, 1)])
    monkeypatch.setattr(automations.psutil, "sensors_battery", lambda: w.battery)
    monkeypatch.setattr(automations, "_run", w.ran.append)

    def look(after=5):
        w.now += after
        before = len(w.ran)
        automations.tick(w.now)
        return len(w.ran) - before

    w.look = look
    return w


@pytest.fixture
def toby(cfg, events):
    config.save(cfg)  # a rule reads the saved settings: "ask" here
    return core.Assistant(cfg, events)


def add(toby, trigger, value="", *steps):
    return toby.run_tool("automation", {"action": "add", "trigger": trigger, "value": value, "steps": list(steps) or [LOFI]})


def test_a_rule_is_shown_in_words_and_saved_only_after_yes(toby, world, events):
    events.allow = False
    assert "declined" in add(toby, "app_opens", "VS Code", LOFI, CLOSE) and automations.rules() == []
    asked = events.log[-1][1]
    for part in ("whenever VS Code opens", "1) ", "lofi", "2) closing discord (I'll ask each time)"):
        assert part in asked
    events.allow = True
    assert add(toby, "app_opens", "VS Code", LOFI, CLOSE).startswith("saved")
    automations._rules = None  # as after a restart
    assert automations.rules()[0]["steps"] == [LOFI, CLOSE]


def test_adding_asks_even_when_set_to_auto(toby, world, events):
    toby.cfg["write_actions"] = "auto"
    tools.set_permission("automation", "auto", toby.cfg)
    add(toby, "time", "9:00")
    assert events.kinds().count("confirm") == 1


@pytest.mark.parametrize("trigger, value, steps, says", [
    ("time", "25:00", [LOFI], "21:30"), ("app_opens", "", [LOFI], "which app"), ("battery_low", "0", [LOFI], "1 to 99"),
    ("time", "9:00", [{"tool": "teleport"}], "no tool called"), ("time", "9:00", [{"tool": "open_app"}], "give everything"),
    ("time", "9:00", [{"tool": "automation", "args": {"action": "list"}}], "can't make"),
    ("time", "9:00", [{"tool": "run_command", "args": {"command": "x" * 700}}], "too long"),
])
def test_bad_rules_never_ask(toby, world, events, trigger, value, steps, says):
    assert says in add(toby, trigger, value, *steps) and not events.log


@pytest.mark.parametrize("app, window", [
    ("VS Code", ("main.py", "Code.exe")), ("OBS", ("OBS 31", "obs64.exe")), ("whatsapp", ("WhatsApp", "WhatsApp.Root.exe")),
    ("calculator", ("Calculator", "ApplicationFrameHost.exe")),
])
def test_app_opens_and_closes(toby, world, app, window):
    add(toby, "app_opens", app)
    add(toby, "app_closes", app)
    world.apps = [window]
    assert world.look() == 0  # it was open already when Toby first looked
    world.apps = [("Notes - Obsidian", "obsidian.exe")]
    assert world.look() == 1 and world.ran[-1]["trigger"] == "app_closes"
    assert world.look() == 0
    world.apps.append(window)
    assert world.look() == 1 and world.ran[-1]["trigger"] == "app_opens"


def test_rules_that_trigger_each_other_rest_in_between(toby, world):
    add(toby, "app_opens", "spotify")
    world.look()
    ran = 0
    for _ in range(3):
        world.apps = [("Spotify", "Spotify.exe")]
        ran += world.look()
        world.apps = []
        world.look()
    assert ran == 1


def test_time_of_day_runs_once_a_day_and_not_late(toby, world):
    add(toby, "time", "12:00")
    assert [world.look(0), world.look(), world.look()] == [0, 1, 0]
    assert world.look(24 * 3600 - 5) == 1
    assert world.look(25 * 3600) == 0  # asleep at noon, awake an hour later


def test_battery_low_runs_once_until_it_recovers(toby, world):
    add(toby, "battery_low")
    assert world.look() == 0
    world.battery.percent = 20
    assert [world.look(), world.look()] == [1, 0]
    world.battery.power_plugged = True
    world.look()
    world.battery.power_plugged = False
    assert world.look() == 1


def test_a_watch_going_off_starts_its_rule(toby, world):
    add(toby, "watch", "sam")
    said = []
    for what in ("mail from Sam", "mail from Kim"):
        tasks.watches.add(what, lambda: "it happened", 5, said.append)
    tasks.watches.tick(tasks.time.time() + 10)
    assert len(said) == 2 and world.look() == 1 and world.look() == 0


def test_a_rule_that_asks_waits_until_you_stop_typing(toby, world, monkeypatch):
    add(toby, "time", "12:00", CLOSE)
    add(toby, "time", "12:00", LOFI)
    monkeypatch.setattr(buddy, "is_busy", lambda: True)
    world.look(0)
    assert world.look() == 1 and world.ran[0]["steps"] == [LOFI]
    monkeypatch.setattr(buddy, "is_busy", lambda: False)
    assert world.look() == 1 and world.ran[1]["steps"] == [CLOSE]


def test_pause_resume_delete_and_undo(toby, world, events):
    add(toby, "time", "12:00")
    add(toby, "battery_low")
    world.look(0)

    def ask(action, value):
        return toby.run_tool("automation", {"action": action, "value": value})

    assert "which one" in ask("delete", "") and "no rule like" in ask("pause", "spotify")
    assert ask("pause", "12:00") == "paused 1 rule" and world.look() == 0
    assert "[paused]" in ask("list", "")
    assert ask("resume", "12:00") == "resumed 1 rule" and not automations.rules()[0]["paused"]
    assert ask("delete", "all") == "deleted 2 rules" and automations.rules() == []
    assert buddy.undo()[1] and len(automations.rules()) == 2


def test_steps_go_through_permissions_and_stop_at_a_problem(toby, world, events, pc):
    add(toby, "time", "12:00", LOFI, CLOSE, LOFI)
    rule = automations.rules()[0]
    tools.set_permission("open_web", "off", toby.cfg)
    reply, ok = automations.perform(rule, toby.run_tool)
    assert not ok and "turned off open web" in reply and not pc.browser
    tools.set_permission("open_web", "auto", toby.cfg)
    events.allow = False
    assert automations.perform(rule, toby.run_tool) == ("Okay, I won't.", True) and len(pc.browser) == 1
