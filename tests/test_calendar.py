"""Google Calendar, with a fake HTTP layer."""

import datetime as dt
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from toby import connectors, tools, verify
from toby.connectors import calendar as cal
from toby.connectors import company, oauth

DAY = "2030-03-04"  # a Monday, safely in the future


def at(clock: str, day: str = DAY) -> dict:
    return {"dateTime": dt.datetime.fromisoformat(f"{day}T{clock}").astimezone(dt.timezone.utc).isoformat()}


def event(title, start, end, **extra) -> dict:
    return {"summary": title, "start": at(start), "end": at(end), **extra}


@pytest.fixture
def http(monkeypatch, vault):
    vault["toby", "calendar"] = json.dumps({"refresh_token": "r", "scopes": [cal.EVENTS]})
    connectors.refresh()
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "t")

    class Http:
        def __init__(self):
            self.pages, self.calls = [], []

    h = Http()

    def fetch(method, url, headers, data=None, safe=True):
        query = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        h.calls.append((method, query, json.loads(data) if data else None, safe))
        return h.pages.pop(0) if h.pages else {}

    monkeypatch.setattr(oauth, "fetch", fetch)
    return h


def test_agenda(http):
    http.pages = [{"items": [{"summary": "Holiday", "start": {"date": DAY}, "end": {"date": "2030-03-05"}},
                             event("Standup", "09:00", "09:15", location="Room 2")], "nextPageToken": "more"},
                  {"items": [event("Skipped", "10:00", "11:00",
                                   attendees=[{"self": True, "responseStatus": "declined"}]),
                             {"start": at("12:00"), "end": at("13:00")}]}]
    assert cal.calendar_agenda(DAY).splitlines() == [
        "Mon 4 Mar all day Holiday", "Mon 4 Mar 09:00-09:15 Standup @ Room 2", "Mon 4 Mar 12:00-13:00 (no title)"]
    q = http.calls[0][1]
    assert dt.datetime.fromisoformat(q["timeMin"]) == dt.datetime(2030, 3, 4).astimezone()
    assert dt.datetime.fromisoformat(q["timeMax"]) == dt.datetime(2030, 3, 5).astimezone()
    assert q["singleEvents"] == "true" and http.calls[1][1]["pageToken"] == "more"


def test_empty_agenda(http):
    assert cal.calendar_agenda(DAY) == "nothing on Mon 4 Mar"
    assert cal.calendar_agenda(DAY, 7) == "nothing on Mon 4 Mar to Sun 10 Mar"


@pytest.mark.parametrize("events, kwargs, expected", [
    ([], {}, "free on Mon 4 Mar: 09:00-18:00"),
    ([event("a", "10:00", "11:00"), event("b", "10:30", "12:00"), event("c", "12:20", "17:45")], {},
     "free on Mon 4 Mar: 09:00-10:00"),  # overlaps merge, and gaps of 20 and 15 minutes are too short
    ([event("a", "10:00", "11:00"), event("b", "11:20", "18:30")], {"minutes": 20},
     "free on Mon 4 Mar: 09:00-10:00, 11:00-11:20"),
    ([event("early", "08:00", "09:30"), event("late", "17:00", "19:00")], {}, "free on Mon 4 Mar: 09:30-17:00"),
    ([event("focus", "09:00", "18:00", transparency="transparent")], {}, "free on Mon 4 Mar: 09:00-18:00"),
    ([{"summary": "Out", "start": {"date": DAY}, "end": {"date": "2030-03-05"}}], {},
     "no free 30 minutes on Mon 4 Mar between 09:00 and 18:00"),
    ([], {"earliest": "18:00", "latest": "20:30"}, "free on Mon 4 Mar: 18:00-20:30"),
])
def test_free_time(http, events, kwargs, expected):
    http.pages = [{"items": events}]
    assert cal.calendar_free(DAY, **kwargs) == expected


def test_free_time_in_the_past_or_unreadable(http):
    assert "already over" in cal.calendar_free("2020-01-01")
    with pytest.raises(tools.ToolError, match="09:00"):
        cal.calendar_free(DAY, earliest="morning")
    with pytest.raises(tools.ToolError, match="isn't a date"):
        cal.calendar_agenda("tomorrow")
    assert http.calls == []


def test_add_asks_first(http, assistant, events):
    args = {"title": "Dentist", "start": f"{DAY}T15:00", "location": "Main St"}
    events.allow = False
    assert "declined" in assistant.run_tool("calendar_add", args) and http.calls == []
    assert 'add "Dentist" to your calendar on Mon 4 Mar 15:00-16:00, at Main St' in events.log[-1][1]
    events.allow = True
    assert assistant.run_tool("calendar_add", args) == "added 'Dentist' on Mon 4 Mar 15:00-16:00"
    method, _, body, safe = http.calls[0]
    assert method == "POST" and safe is False and body["location"] == "Main St" and "description" not in body
    start = dt.datetime.fromisoformat(body["start"]["dateTime"])
    assert start.tzinfo and start == dt.datetime(2030, 3, 4, 15).astimezone()


def test_add_all_day_and_bad_dates(http, assistant):
    assert cal.calendar_add("Trip", DAY, "2030-03-06") == "added 'Trip' on Mon 4 Mar to Wed 6 Mar, all day"
    body = http.calls[0][2]
    assert body["start"] == {"date": DAY} and body["end"] == {"date": "2030-03-07"}  # Google's end day is not included
    assert "isn't a date" in assistant.run_tool("calendar_add", {"title": "x", "start": "soon"})
    assert len(http.calls) == 1


def test_everything_connected_still_fits_the_ai_request(http, vault):
    from toby.connectors import gmail

    vault["toby", "gmail"] = json.dumps({"refresh_token": "r", "scopes": list(gmail.CONNECTOR.scopes)})
    connectors.refresh()
    assert {"gmail_send", "calendar_add"} <= tools.TOOLS.keys()
    for request in ("add an event to my calendar", "send an email from my gmail"):
        assert sum(map(tools._tokens, tools.relevant({}, request))) <= tools.REQUEST_TOKENS


def test_undo_deletes_the_event_it_added(http, assistant, monkeypatch):
    from toby import buddy

    http.pages = [{"id": "ev1"}]
    urls, fetch = [], oauth.fetch
    monkeypatch.setattr(oauth, "fetch", lambda method, url, *a, **k: urls.append((method, url)) or fetch(
        method, url, *a, **k))
    assistant.run_tool("calendar_add", {"title": "Dentist", "start": f"{DAY}T15:00"})
    assert buddy.undo()[1] and urls[-1] == ("DELETE", f"{cal.API}/ev1")


@pytest.mark.parametrize("answer, there", [({"id": "e1", "status": "confirmed"}, True), ({"status": "cancelled"}, False)])
def test_a_new_event_is_looked_up_again(http, answer, there):
    http.pages = [{"id": "e1"}, answer]
    cal.calendar_add("Dentist", f"{DAY}T15:00")
    assert verify.run() == [there] and http.calls[-1][0] == "GET"
