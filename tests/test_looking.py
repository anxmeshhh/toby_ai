"""Pictures of a window. Every picture here is made up; no real window is ever looked at."""

import io

import pytest
from PIL import Image

from toby import plans, tasks, tools, winapi

REPORT = winapi.Window(9, "Report - Excel", "EXCEL.EXE")
PIXELS = b"\xff\0\0\0" * 3000 + b"\0\0\xff\0" * 3000  # 100 x 60: the top half blue, the rest red


@pytest.fixture
def screen(monkeypatch, assistant):
    """You're in Excel. .sent: the (picture, question) pairs that went to Groq."""
    class Screen:
        win, pixels, minimized, forbidden = REPORT, PIXELS, False, False

    s = Screen()
    s.sent, s.taken = [], []

    def picture(hwnd):
        s.taken.append(hwnd)
        return 100, 60, s.pixels

    monkeypatch.setattr(winapi, "last_window", 9)
    monkeypatch.setattr(winapi, "window", lambda hwnd: s.win if s.win and hwnd == s.win.hwnd else None)
    monkeypatch.setattr(winapi, "windows", lambda: [s.win])
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: s.minimized)
    monkeypatch.setattr(winapi, "forbids_pictures", lambda hwnd: s.forbidden)
    monkeypatch.setattr(winapi, "picture", picture)
    monkeypatch.setattr(tools, "see", lambda jpeg, question: s.sent.append((jpeg, question)) or "A chart.")
    return s


ASK = {"question": "what's the trend?"}


def test_it_asks_then_sends_only_that_window(screen, assistant, events):
    assert assistant.run_tool("look_at_window", ASK) == "What the picture of “Report - Excel” shows:\nA chart."
    [question] = [e[1] for e in events.log if e[0] == "confirm"]
    assert "a picture of “Report - Excel” only" in question and "sending it to Groq" in question
    [(jpeg, asked)] = screen.sent
    assert screen.taken == [9] and asked == "what's the trend?"
    with Image.open(io.BytesIO(jpeg)) as p:
        r, g, b = p.convert("RGB").getpixel((50, 5))
        assert p.format == "JPEG" and p.size == (100, 60) and b > 200 > 60 > r


def test_no_means_no_picture_at_all(screen, assistant, events):
    events.allow = False
    assert "declined" in assistant.run_tool("look_at_window", ASK)
    assert screen.taken == [] and screen.sent == []


def test_it_asks_every_time_also_in_a_plan(screen, cfg):
    with pytest.raises(ValueError):
        tools.set_permission("look_at_window", "auto", cfg)
    assert tools.needs_ok("look_at_window", ASK, {**cfg, "write_actions": "auto"})
    plan = plans.build([{"tool": "look_at_window", "args": ASK}, {"tool": "system_status", "args": {}}], cfg)
    assert plan.find("look_at_window", ASK) == (plan.steps[0], False)  # the plan's yes doesn't cover it


def test_one_yes_per_window_in_a_task(screen, assistant, events, monkeypatch):
    task = tasks.Task(1, "x", status="running")
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    questions = lambda: events.kinds().count("confirm")  # noqa: E731
    assistant.run_tool("look_at_window", ASK)
    assistant.run_tool("look_at_window", {"question": "and the legend?"})
    assert questions() == 1 and len(screen.sent) == 2
    screen.win = REPORT._replace(title="Salaries - Excel")  # the same app, showing something else
    assistant.run_tool("look_at_window", ASK)
    assert questions() == 2
    task.take()
    task.inbox.append("only the first sheet")
    task.take()  # you changed the task: the yes was for the task as it was
    assistant.run_tool("look_at_window", ASK)
    assert questions() == 3


@pytest.mark.parametrize("title, exe", [("Bank - Google Chrome (Incognito)", "chrome.exe"), ("Vault", "Bitwarden.exe"),
                                        ("Runs as admin", "")])
def test_private_windows_are_refused_before_asking(screen, assistant, events, title, exe):
    screen.win = winapi.Window(9, title, exe)
    assert "private" in assistant.run_tool("look_at_window", ASK)
    assert screen.taken == [] and not [e for e in events.log if e[0] == "confirm"]


def test_windows_it_cannot_picture(screen, assistant):
    screen.minimized = True
    assert "minimized" in assistant.run_tool("look_at_window", ASK)
    screen.minimized, screen.forbidden = False, True
    assert "doesn't allow" in assistant.run_tool("look_at_window", ASK)
    screen.forbidden, screen.pixels = False, bytes(100 * 60 * 4)
    assert "blank" in assistant.run_tool("look_at_window", ASK)
    assert screen.sent == []


def test_another_page_since_you_said_yes_stops_it(screen, assistant, events, monkeypatch):
    def yes_but_switch_tabs(text, **kw):
        screen.win = REPORT._replace(title="My bank - Chrome")
        return True

    monkeypatch.setattr(events, "confirm", yes_but_switch_tabs)
    assert "something else now" in assistant.run_tool("look_at_window", ASK)
    assert screen.taken == [] and screen.sent == []
