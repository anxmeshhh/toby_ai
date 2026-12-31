""""Get everything ready for the meeting", on a pretend calendar, with pretend apps and folders."""

import datetime as dt

import pytest

from toby import config, focus, get_ready, meetings, private, tools, winapi
from toby.apps import spotify
from toby.connectors import calendar as cal

MEET = "https://meet.google.com/abc-defg-hij"


def event(title, minutes=5, **more):
    start = (dt.datetime.now() + dt.timedelta(minutes=minutes)).astimezone()
    return {"id": title, "summary": title, "start": {"dateTime": start.isoformat()}, "end": {"dateTime": (start + dt.timedelta(hours=1)).isoformat()}, **more}


@pytest.fixture
def day(pc, monkeypatch, tmp_path):
    """.events, and .did: what was opened or pressed, in order."""
    class Day:
        events, did, song = [], [], spotify.Song("Halo", "Beyoncé")
    it = Day()
    it.events, it.did = [], []
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    it.desktop = desktop
    monkeypatch.setitem(tools.TOOLS, "calendar_agenda", {**tools.TOOLS["find_files"], "fn": cal.calendar_agenda})
    monkeypatch.setattr(cal, "_events", lambda start, end: it.events)
    monkeypatch.setattr(meetings, "_mails", lambda guests: [f"{g['displayName']}, \"Q3 numbers\"" for g in guests])
    monkeypatch.setattr(tools, "known_folder", lambda name: desktop if name == "desktop" else None)
    monkeypatch.setattr(tools, "way_to", lambda name, score=70: (name, "web", "https://notion.so") if name == "notion" else None)
    monkeypatch.setattr(winapi, "windows", lambda *a: [])
    monkeypatch.setattr(spotify, "window", lambda: object())
    monkeypatch.setattr(spotify, "playing", lambda win: it.song)
    for name, key in (("open_web", "url"), ("open_path", "path"), ("media_keys", "action"), ("vscode_open", "target")):
        def fn(it=it, name=name, key=key, **args):
            it.did.append((name, args[key]))
            return "ok"
        monkeypatch.setitem(tools.TOOLS[name], "fn", fn)
    monkeypatch.setattr(tools, "clean_args", lambda name, args: args)
    return it


@pytest.mark.parametrize("said, what", [
    ("get everything ready for the meeting", ("ready", {"kind": "meeting", "name": ""})), ("get all things ready for the meeting", ("ready", {"kind": "meeting", "name": ""})),
    ("get me ready for my next meeting", ("ready", {"kind": "meeting", "name": ""})), ("prepare for the budget review meeting", ("ready", {"kind": "meeting", "name": "budget review"})),
    ("get everything ready for class", ("ready", {"kind": "class", "name": ""})), ("get ready for work", ("ready", {"kind": "work", "name": ""})),
    ("meeting ke liye sab ready karo", ("ready", {"kind": "meeting", "name": ""})), ("join the meeting", ("join", {"kind": "meeting", "name": ""})),
    ("for meetings also open notion and slack", ("teach", {"kind": "meeting", "open": ["notion", "slack"]})),
    ("for meetings, leave the music on", ("teach", {"kind": "meeting", "music": True})), ("for classes don’t open notion", ("teach", {"kind": "class", "not": ["notion"]})),
    ("get everything ready for dinner", None), ("get me ready for tomorrow's meeting", None), ("get ready for the meeting and message Sam", None),
    ("start a call with mom", None), ("write a report for the meeting", None), ("set a timer for work", None), ("remind me about the meeting", None)])
def test_what_you_mean(said, what):
    assert get_ready.understand(said) == what


def test_one_sentence_and_it_is_all_there(assistant, day):
    (day.desktop / "Budget Q3.pdf").write_text("x")
    (day.desktop / "budget.exe").write_text("x")
    (day.desktop / "holiday.pdf").write_text("x")
    config.NOTES_FILE.write_text("- 2026-12-30 10:00 budget: ask about travel\n- 2026-12-30 11:00 buy milk\n", "utf-8")
    day.events = [event("Budget review with Sam", hangoutLink=MEET, attendees=[{"displayName": "Sam", "email": "sam@example.com"}, {"self": True}],
                       attachments=[{"title": "Agenda", "fileUrl": "https://docs.google.com/document/d/1"}])]
    reply, ok = assistant.handle("get everything ready for the meeting")
    assert ok and day.did == [("media_keys", "pause"), ("open_path", str(day.desktop / "Budget Q3.pdf")), ("open_web", "https://docs.google.com/document/d/1"), ("open_web", MEET)]
    assert "Budget review with Sam starts" in reply and "with Sam." in reply and "Q3 numbers" in reply and "ask about travel" in reply and "paused the music" in reply
    assert "milk" not in reply


@pytest.mark.parametrize("url", ["https://meet.google.com.evil.example/x", "https://evil.example/meet.google.com", "http://meet.google.com/x", "https://meet.google.com@evil.example/x",
                                 "https://zoom.us.evil.example", "https://notzoom.us/j/1", "file:///c:/x.exe", "https://zoom.us:99999/"])
def test_a_link_to_somewhere_else_is_never_opened(assistant, day, url):
    day.events = [event("Planning", location=url, description=url, hangoutLink=url, attachments=[{"title": "x", "fileUrl": url}])]
    reply, _ = assistant.handle("get everything ready for the meeting")
    assert not [d for d in day.did if d[0] == "open_web"] and "no meeting link that I know" in reply


def test_a_zoom_link_in_the_text(day):
    assert get_ready.link(event("x", description="Join: <a href=\"https://us02web.zoom.us/j/12?pwd=a\">")) == "https://us02web.zoom.us/j/12?pwd=a"


def test_too_early_for_the_page_and_join_later(assistant, day):
    day.events = [event("Planning", 180, hangoutLink=MEET)]
    assert "too early" in assistant.handle("get everything ready for the meeting")[0] and ("open_web", MEET) not in day.did
    assert assistant.handle("join the meeting")[0] == "Opening the page of Planning." and day.did[-1] == ("open_web", MEET)


def test_two_at_the_same_time_is_a_question(assistant, day):
    one, two = event("Planning"), event("Standup")
    two["start"] = one["start"]
    day.events = [one, two]
    assert assistant.handle("get everything ready for the meeting")[0] == "Which one: Planning or Standup?" and day.did == []
    assert "Standup starts" in assistant.handle("get everything ready for the standup meeting")[0]


def test_without_a_calendar_he_says_so(assistant, day, monkeypatch):
    monkeypatch.delitem(tools.TOOLS, "calendar_agenda")
    (day.desktop / "budget.pdf").write_text("x")
    reply, _ = assistant.handle("get everything ready for the budget meeting")
    assert "connect Google Calendar" in reply and ("open_path", str(day.desktop / "budget.pdf")) in day.did


def test_what_fails_is_said(assistant, day, monkeypatch):
    def broken(url):
        raise tools.ToolError("the browser didn't start")
    monkeypatch.setitem(tools.TOOLS["open_web"], "fn", broken)
    day.events = [event("Planning", hangoutLink=MEET)]
    reply, _ = assistant.handle("get everything ready for the meeting")
    assert "This didn't open: the meeting's page (the browser didn't start)." in reply and "Opening" not in reply


def test_silent_music_stays_silent(assistant, day):
    day.song, day.events = None, [event("Planning")]
    assert "paused" not in assistant.handle("get everything ready for the meeting")[0] and day.did == []


def test_he_learns_yours_and_it_can_be_undone(assistant, day):
    day.events = [event("Planning")]
    assert "from now on" in assistant.handle("for meetings also open notion")[0]
    assistant.handle("for meetings leave the music on")
    assistant.handle("get everything ready for the meeting")
    assert day.did == [("open_web", "notion")]
    assert "can't find" in assistant.handle("for meetings also open blorp")[0]
    day.did.clear()
    assistant.handle("for meetings don't open notion")
    assistant.handle("get everything ready for the meeting")
    assert day.did == []


def test_class_and_work(assistant, day, tmp_path, monkeypatch):
    day.events = [event("Planning"), event("Physics lecture", 10)]
    assert "Physics lecture starts" in assistant.handle("get ready for class")[0]
    monkeypatch.setattr(tools, "last_project", lambda: tmp_path)
    assistant.handle("get ready for work")
    assert day.did[-1] == ("vscode_open", str(tmp_path))


def test_nothing_in_private_mode(assistant, day):
    day.events = [event("Planning", hangoutLink=MEET)]
    private.go()
    assert assistant.handle("get everything ready for the meeting")[0] == private.NO and day.did == []


def test_the_usual_distractions_go_away(assistant, day, monkeypatch):
    day.song, day.events = None, [event("Planning")]
    monkeypatch.setattr(focus, "usual", lambda: ["discord"])
    monkeypatch.setattr(focus, "put_away", lambda names, going: names)
    assert "I put discord away." in assistant.handle("get everything ready for the meeting")[0]
