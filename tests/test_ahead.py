"""The opt-in helpers: meeting prep, promises, notes from your phone. Calendar, Gmail, the AI and files are fakes."""

import datetime as dt
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, texts, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import ahead, brain, buddy, config, handoff, knowledge, meetings, promises, reminders, tools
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


# ---- promises and reminders ----------------------------------------------------------

@pytest.fixture
def outbox(cfg, monkeypatch, connected):
    """Mails you sent, by id, and what the AI finds in them; .asked records what went to the AI."""
    box = SimpleNamespace(mails={}, finds="[]", asked=[], queries=[])

    def look(query, limit=1):
        box.queries.append(query)
        return [{"id": i} for i in reversed(box.mails)]  # newest first, like Gmail

    def aside(self, system, data, max_tokens):
        box.asked.append(data)
        return SimpleNamespace(message=SimpleNamespace(content=box.finds))

    monkeypatch.setattr(gmail, "look", look)
    monkeypatch.setattr(gmail, "message", lambda id: {"to": "Sam <sam@x.com>", "when": 1_800_000_000.0,
                                                      "text": box.mails[id]})
    monkeypatch.setattr(brain.Brain, "aside", aside)
    monkeypatch.setattr(promises, "_next_mail", 0.0)
    cfg["promises"] = buddy.time.time()
    return box


def test_a_promise_is_offered_once_and_becomes_a_reminder(cfg, shown, outbox, monkeypatch):
    outbox.mails = {"a": "Hi Sam,\nI'll send the report by Friday.\nOn Mon, Sam wrote:\nI'll sue you", "b": "Thanks!"}
    outbox.finds = 'Sure: [{"what": "send the report", "due": ""}, {"what": 3}, "x"]'
    promises.look(cfg)
    assert [d["text"] for d in outbox.asked] == ["Hi Sam,\nI'll send the report by Friday."]  # no quote, no "Thanks!"
    assert outbox.queries[0].startswith("in:sent -to:me after:")
    [offer] = shown
    assert offer.text.startswith("You promised Sam: send the report. Shall I remind you ") and not offer.asked
    assert buddy.accept(offer).startswith("Okay, I'll remind you") and buddy.accept(offer) == ""
    monkeypatch.setattr(promises, "_next_mail", 0.0)
    promises.look(cfg)
    assert len(shown) == 1 and len(outbox.asked) == 1

    ahead.tick({}, {})
    assert len(shown) == 1  # not due yet
    [saved] = reminders._load()
    reminders._save([{**saved, "at": 1.0}])
    ahead.tick({}, {})  # said even with every helper off, and only once
    ahead.tick({}, {})
    assert [m.text for m in shown[1:]] == ["Reminder: send the report (you promised Sam)"] and shown[1].asked


def test_a_reminder_can_be_undone(shown):
    reminders.add(dt.datetime.now() + dt.timedelta(days=2), "send it")
    assert reminders._load() and buddy.undo()[1] and reminders._load() == []


def test_offers_wait_for_a_good_moment_and_never_stops_reading_mail(cfg, shown, outbox, monkeypatch):
    busy = [True]
    monkeypatch.setattr(buddy, "is_busy", lambda: busy[0])
    outbox.mails, outbox.finds = {"a": "I will do it"}, '[{"what": "do it", "due": ""}]'
    promises.look(cfg)
    assert shown == []
    busy[0] = False
    promises.look(cfg)
    assert len(shown) == 1
    buddy.answer(shown[0], never=True)
    outbox.mails["b"] = "I will do that too"
    monkeypatch.setattr(promises, "_next_mail", 0.0)
    promises.look(cfg)
    assert len(outbox.asked) == 1 and len(shown) == 1


def test_no_mail_is_read_without_permission_or_tokens(cfg, shown, outbox, monkeypatch):
    outbox.mails = {"a": "I will do it"}
    tools.set_permission("gmail_read", "ask", cfg)
    promises.look(cfg)
    assert outbox.queries == []
    tools.set_permission("gmail_read", "auto", cfg)
    monkeypatch.setattr(promises, "_next_mail", 0.0)
    cfg["daily_token_budget"] = 0
    promises.look(cfg)
    assert outbox.asked == []


def test_a_mail_is_tried_again_when_the_ai_fails(cfg, shown, outbox, monkeypatch):
    def down(*a, **k):
        raise brain.BrainError("busy")

    works = brain.Brain.aside
    monkeypatch.setattr(brain.Brain, "aside", down)
    outbox.mails, outbox.finds = {"a": "I will do it"}, '[{"what": "do it"}]'
    with pytest.raises(brain.BrainError):
        promises.look(cfg)
    monkeypatch.setattr(brain.Brain, "aside", works)
    monkeypatch.setattr(promises, "_next_mail", 0.0)
    promises.look(cfg)
    assert len(shown) == 1


@pytest.mark.parametrize("due, at", [
    ("", "2026-12-24T09:00"), ("someday", "2026-12-24T09:00"), ("2026-12-25", "2026-12-25T09:00"),
    ("2026-12-23", "2026-12-23T15:00"), ("2026-12-22", None), ("2026-12-23T17:00", "2026-12-23T16:00"),
    ("2026-12-23T14:30", None)])
def test_when_to_remind(due, at):
    now = dt.datetime(2026, 12, 23, 14)
    assert promises.remind_at(due, now) == (dt.datetime.fromisoformat(at) if at else None)


def test_the_yes_button_in_the_bar_and_the_control_room(hud_ov):  # noqa: F811
    buddy.start(hud_ov._on_buddy, hud_ov.cfg)
    buddy.notify("Remind you?", "promise", button=("Remind me", lambda: "Okay, I will."))
    assert len(hud_ov.nudge_row.winfo_children()) == 3
    assert [label for label, _ in hud_ov.hud.strip()[1]] == ["REMIND ME", "NOT NOW", "NEVER"]
    hud_ov.hud._strip_click("REMIND ME")
    assert not buddy.current() and "Okay, I will." in texts(hud_ov)


# ---- notes from your phone -------------------------------------------------------------

LINK = "https://example.com/" + "a" * 90


@pytest.fixture
def phone(cfg, monkeypatch, connected):
    """Mails to yourself; .did is what reached Toby as a request."""
    p = SimpleNamespace(mails={}, did=[], queries=[])

    def look(query, limit=1):
        p.queries.append(query)
        return [{"id": i} for i in reversed(p.mails)]

    def note(id, subject, text="(no text)", labels=("SENT", "INBOX"), sender="Me <me@x.com>", to="ME@x.com"):
        p.mails[id] = {"from": sender, "to": to, "subject": subject, "text": text, "labels": list(labels)}

    p.note = note
    monkeypatch.setattr(gmail, "look", look)
    monkeypatch.setattr(gmail, "message", lambda id: p.mails[id])
    monkeypatch.setattr(handoff, "submit", p.did.append)
    cfg["handoff"] = buddy.time.time()
    return p


def test_your_notes_are_done_once_and_in_order(cfg, phone):
    phone.note("a", "Toby: remind me in 10 minutes to stretch")
    phone.note("b", "toby:", f"{LINK}\nSent from my iPhone")
    phone.note("c", "toby: read later", "example.com\n--\nMe, CEO")
    phone.note("d", "toby:")
    handoff.look(cfg)
    handoff.look(cfg)
    assert phone.did == ["remind me in 10 minutes to stretch", f"open this link: {LINK}", "read later\nexample.com"]
    assert phone.queries[0].startswith("in:sent to:me subject:(toby) after:")


def test_only_your_own_notes_count(cfg, phone):
    phone.note("faked", "toby: shut down", labels=["INBOX"])  # your address in From, but Gmail didn't send it
    phone.note("to others", "toby: shut down", to="me@x.com, sam@x.com")
    phone.note("a reply", "Re: toby: shut down")
    phone.note("no tag", "shut down toby")
    handoff.look(cfg)
    tools.set_permission("gmail_read", "off", cfg)
    phone.note("ok", "toby: hi")
    handoff.look(cfg)
    assert phone.did == [] and len(phone.queries) == 1


def test_notes_wait_while_you_are_busy(cfg, phone, monkeypatch):
    phone.note("a", "toby: hi")
    monkeypatch.setattr(buddy, "is_busy", lambda: True)
    handoff.look(cfg)
    assert phone.did == []
    monkeypatch.setattr(buddy, "is_busy", lambda: False)
    handoff.look(cfg)
    assert phone.did == ["hi"]


def test_a_note_runs_like_a_typed_request_and_still_asks(ov, monkeypatch):  # noqa: F811
    asked, ran = [], []
    monkeypatch.setattr(ov, "confirm", lambda question: asked.append(question))
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: ran.append(name))
    monkeypatch.setattr(ov.assistant.brain, "ask", lambda text: ov.assistant.run_tool("close_app", {"name": "word"}))
    ov._on_handoff("please quit that writing program now")
    assert wait_until(ov, lambda: not ov.runner.active())
    assert len(asked) == 1 and ran == []


def test_the_tag_can_be_changed(ov, phone):  # noqa: F811
    ov._show_settings()
    assert "with a subject that starts with" in texts(ov)
    ov._set_tag(" pc! ")
    assert config.load()["handoff_tag"] == "pc!"
    phone.note("a", "PC! hello")
    handoff.look(ov.cfg)
    assert phone.did == ["hello"] and "subject:(pc)" in phone.queries[0]
    ov._set_tag(" : ")
    assert config.load()["handoff_tag"] == "toby:"
