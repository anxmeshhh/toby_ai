"""Focus guardian (#59), with pretend windows."""

import time

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, core, focus, winapi, work

DISCORD = winapi.Window(1, "general - Discord", "Discord.exe")
YOUTUBE = winapi.Window(2, "(3) Lofi beats - YouTube - Google Chrome", "chrome.exe")
WORK = winapi.Window(3, "main.py - app - Visual Studio Code", "Code.exe")
START = {"action": "start", "minutes": 45, "block": ["Discord", "youtube.com"]}


@pytest.fixture
def away(monkeypatch):
    """The windows Toby minimized."""
    put = []
    monkeypatch.setattr(winapi, "windows", lambda: [DISCORD, YOUTUBE, WORK])
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: hwnd in put)
    monkeypatch.setattr(winapi, "show", lambda hwnd, how: put.append(hwnd))
    return put


@pytest.fixture
def said():
    out = []
    buddy.start(lambda m: out.append(m.text))
    return out


@pytest.fixture
def toby(cfg, events):
    return core.Assistant(cfg, events)


def test_asks_first_and_names_what_it_blocks(toby, away, events):
    toby.cfg["write_actions"], events.allow = "auto", False
    assert "declined" in toby.run_tool("focus", START) and not focus.current()
    asked = events.log[-1][1]
    assert "45 minutes" in asked and "minimize Discord, youtube.com" in asked and "can't undo" not in asked


def test_puts_blocked_windows_away_and_says_so_once(toby, away, said):
    toby.run_tool("focus", START)
    focus.tick(focus.current())
    assert away == [1, 2] and len(said) == 2 and "Discord" in said[0]
    away.clear()  # you brought them back
    focus.tick(focus.current())
    assert away == [1, 2] and len(said) == 2


def test_holds_messages_until_the_break(toby, away, said):
    toby.run_tool("focus", {**START, "block": []})
    assert not buddy.notify("Sam wrote", "watch", asked=True)
    buddy.pump(natural_break=True)
    assert said == [] and buddy.notify("Time's up", "timer", asked=True, urgent=True)
    session = focus.current()
    session.ends = time.time() - 1
    focus.tick(session)
    buddy.pump()
    assert focus.current() is None and said == ["Time's up", "That's 45 minutes of focus done. Time for a break.", "Sam wrote"]
    focus.tick(session)  # an old look can't end it twice
    assert len(said) == 3


def test_simple_requests_work_without_the_ai(assistant, away, events):
    assert "Focusing for 45 minutes" in assistant.handle("focus 45 minutes")[0]
    assert events.kinds().count("confirm") == 0  # nothing to block yet
    assert "Already focusing" in assistant.handle("focus for 1 hour")[0]
    assert assistant.handle("stop focus")[0] == "Okay, focus is over." and not focus.current()
    assistant.run_tool("focus", START)
    assistant.handle("stop focus")
    assistant.handle("focus for 1 hour")  # your usual ones, asked about again
    assert focus.current().block == START["block"] and events.kinds().count("confirm") == 2
    assert buddy.undo()[1] and not focus.current()


@pytest.mark.parametrize("change, says", [({"minutes": 0.2}, "1 to 240"), ({"minutes": 999}, "1 to 240"),
                                          ({"block": ["x" * 400]}, "too long")])
def test_bad_requests_never_ask(toby, events, change, says):
    assert says in toby.run_tool("focus", {**START, **change}) and not events.log


@pytest.mark.parametrize("title, site, yes", [
    ("Home / X - Google Chrome", "x.com", True), ("X-ray basics - Wikipedia - Mozilla Firefox", "x.com", False),
    ("youtube downloader - Google Search - Google Chrome", "youtube", False),
    ("Sam (@sam) • Instagram photos and videos - Brave", "https://www.instagram.com/sam", True),
    ("Lofi - YouTube and 3 more pages - Personal - Microsoft Edge", "youtube", True),
])
def test_sites_are_known_by_their_title(title, site, yes):
    assert bool(focus.blocked(winapi.Window(1, title, "chrome.exe"), [site])) == yes
    assert not focus.blocked(winapi.Window(1, title, "notepad.exe"), [site])


def test_the_hud_counts_down_and_stops(hud_ov, monkeypatch):  # noqa: F811
    h = hud_ov.hud
    monkeypatch.setattr(focus, "_session", focus.Session(45, [], time.time() + 45 * 60))
    text, buttons = h.strip()
    assert text.startswith("Focus: 4") and buttons[0][0] == "STOP"
    h._frame()
    h._strip_click("STOP")
    assert focus.current() is None and h.strip() is None


def test_the_hud_shows_what_you_work_on_and_ends_it(hud_ov, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(work, "_session", work.Session("C:/x/my_app", goal="fix the menu"))
    monkeypatch.setattr(hud_ov, "_submit", asked.append)
    text, buttons = hud_ov.hud.strip()
    assert text == "Working on my_app: fix the menu" and [b[0] for b in buttons] == ["DONE"]
    hud_ov.hud._strip_click("DONE")
    assert asked == ["stop working"]
