"""The opt-in helpers: meeting prep. Calendar, Gmail and files are fakes."""

import datetime as dt
from types import SimpleNamespace

import pytest
from test_overlay import ov, texts  # noqa: F401  (ov: a fixture)

from toby import ahead, buddy, config, knowledge, meetings, tools
from toby.connectors import calendar, gmail


@pytest.fixture
def shown(cfg):
    out = []
    buddy.start(out.append, cfg)
    return out


@pytest.fixture
def connected(monkeypatch):
    """Gmail and Calendar skills are there, as after connecting."""
    monkeypatch.setattr(tools, "TOOLS", {**tools.TOOLS, **gmail.CONNECTOR.tools, **calendar.CONNECTOR.tools})


def test_helpers_run_only_when_on_and_due_and_survive_errors(cfg, monkeypatch):
    ran = []

    def look(c):
        ran.append(1)
        raise ConnectionError("offline")

    monkeypatch.setattr(ahead, "HELPERS", {"x": (look, 60, "", "")})
    due = {}
    ahead.tick(cfg, due)
    assert not ran
    cfg["x"] = 1
    ahead.tick(cfg, due)
    ahead.tick(cfg, due)
    assert len(ran) == 1
    due["x"] = 0
    ahead.tick(cfg, due)
    assert len(ran) == 2


def test_every_helper_is_off_at_first_and_has_a_switch(ov):  # noqa: F811
    ov._show_settings()
    for key, (_, _, label, _) in ahead.HELPERS.items():
        assert config.DEFAULTS[key] == 0 and label in texts(ov)
        ov._toggle_helper(key)
        assert config.load()[key] > 0
        ov._toggle_helper(key)
        assert config.load()[key] == 0


# ---- meeting prep ---------------------------------------------------------------------

def meeting(minutes, **extra):
    start = dt.datetime.now().astimezone() + dt.timedelta(minutes=minutes)
    return {"id": "e1", "summary": "Budget planning", "start": {"dateTime": start.isoformat()},
            "end": {"dateTime": (start + dt.timedelta(hours=1)).isoformat()}, **extra}


@pytest.fixture
def day(monkeypatch, connected, tmp_path):
    events = []
    monkeypatch.setattr(calendar, "_events", lambda a, b: list(events))
    monkeypatch.setattr(meetings, "_seen", set())
    monkeypatch.setattr(gmail, "look", lambda query, limit=1: [{"id": query}])
    monkeypatch.setattr(gmail, "subject", lambda id: f"about {id}")
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    monkeypatch.setattr(knowledge, "search", lambda q, *a, **k: [(0.9, {"path": "D:\\docs\\costs.md"}),
                                                                 (0.5, {"path": "D:\\docs\\cats.md"})])
    (tmp_path / "budget_2026.xlsx").write_text("x")
    (tmp_path / "planet.txt").write_text("x")
    return events


def test_one_silent_card_with_people_mails_and_files(cfg, shown, day):
    day.append(meeting(9, attendees=[{"self": True, "email": "me@x.com"}, {"email": "room@x.com", "resource": True},
                                     {"email": "sam@x.com", "displayName": "Sam"}, {"email": "a b} in:trash"}]))
    meetings.look(cfg)
    meetings.look(cfg)
    [card] = shown
    assert card.quiet and card.asked
    assert "Budget planning starts at" in card.text and "with Sam, a b} in:trash." in card.text
    assert 'Sam, "about {from:sam@x.com to:sam@x.com}"' in card.text and "about {from:a b" not in card.text
    assert card.text.endswith("Maybe useful: budget_2026.xlsx, costs.md.")


def test_no_card_for_all_day_started_or_unpermitted(cfg, shown, day):
    today = {"date": dt.date.today().isoformat()}
    day += [meeting(-5), meeting(5, start=today, end=today)]
    meetings.look(cfg)
    day.append(meeting(5))
    tools.set_permission("calendar_agenda", "ask", cfg)
    meetings.look(cfg)
    assert shown == []


def test_a_card_works_without_gmail_and_files(cfg, shown, day, monkeypatch):
    def refuse(query, limit=1):
        raise tools.ToolError("Gmail isn't connected")

    monkeypatch.setattr(gmail, "look", refuse)
    for skill in ("find_files", "search_knowledge"):
        tools.set_permission(skill, "off", cfg)
    day.append(meeting(5, attendees=[{"email": "sam@x.com"}]))
    meetings.look(cfg)
    assert shown[0].text.endswith("with sam@x.com.")


def test_a_held_card_is_dropped_once_the_meeting_started(cfg, shown, day, monkeypatch):
    busy = [True]
    monkeypatch.setattr(buddy, "is_busy", lambda: busy[0])
    day.append(meeting(5))
    meetings.look(cfg)
    now = buddy.time.time()
    monkeypatch.setattr(buddy, "time", SimpleNamespace(time=lambda: now + 600, monotonic=lambda: 0.0))
    busy[0] = False
    buddy.pump()
    assert shown == []


def test_the_card_makes_no_sound(ov):  # noqa: F811
    ov._on_buddy(buddy.Message("Budget at 15:00", "meeting", True, quiet=True))
    assert "Budget at 15:00" in texts(ov) and ov.spoken == []
    ov._on_buddy(buddy.Message("Sam wrote", "watch", True))
    assert ov.spoken == ["Sam wrote"]


def test_it_is_offered_after_a_calendar_question(ov, monkeypatch):  # noqa: F811
    tips = []
    monkeypatch.setattr(buddy, "tip", lambda key, text: tips.append(key))
    task = ov.runner.submit("time")
    task.started = 0
    monkeypatch.setattr(ov.runner, "active", lambda: [])
    ov._on_result("calendar_agenda", {}, "nothing")
    ov._offer_tip(task)
    ov.cfg["meeting_prep"] = 1
    ov._offer_tip(task)
    assert tips == ["meeting_prep"]
