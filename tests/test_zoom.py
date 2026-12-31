"""Zoom: a pretend Zoom, no network, no real account."""

import datetime as dt
import json

import pytest
from test_connectors import browser, fake_google  # noqa: F401  (fixtures)

from toby import connectors, tools
from toby.connectors import company, oauth, zoom

APP = "abcDEF_123-ghiJKL456"
START_AS_YOU = "https://zoom.example/s/1?zak=secret"


def stamp(hours):
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def meeting(id, topic, hours=None, **more):
    return {"id": id, "topic": topic, "duration": 30, "join_url": f"https://zoom.example/j/{id}", **({"start_time": stamp(hours)} if hours is not None else {}), **more}


@pytest.fixture
def web(monkeypatch, vault):
    """answers by "METHOD path"; calls: (method, path, body, safe)."""
    vault["toby", "zoom"] = json.dumps({"refresh_token": "r", "scopes": list(zoom.CONNECTOR.scopes), "id": "one"})
    connectors.refresh()
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "secret-token")

    class Web:
        answers: dict = {}
        calls: list = []

    w = Web()
    w.calls, w.answers = [], {}

    def fetch(method, url, headers, data=None, safe=True):
        path = url.removeprefix(zoom.API)
        w.calls.append((method, path, json.loads(data) if data else None, safe))
        answer = w.answers.get(f"{method} {path.split('?')[0]}", {})
        return answer.pop(0) if isinstance(answer, list) else answer

    monkeypatch.setattr(oauth, "fetch", fetch)
    return w


def test_connect_and_disconnect(browser, fake_google, vault):  # noqa: F811
    with pytest.raises(tools.ToolError, match="toby connect zoom"):
        connectors.connect("zoom")
    zoom.ZOOM.save_client(APP)
    fake_google.scopes = " ".join(zoom.CONNECTOR.scopes)
    assert "Zoom is connected" in connectors.connect("zoom") and "zoom_make" in tools.TOOLS
    assert browser.asked["redirect_uri"].startswith("http://127.0.0.1:") and browser.asked["code_challenge_method"] == "S256"
    assert "client_secret" not in fake_google.asked[0]
    assert connectors.disconnect("zoom") == "Zoom is disconnected." and "zoom_make" not in tools.TOOLS
    renewed, ended = fake_google.asked[1:]
    assert ended == {"url": zoom.ZOOM.revoke_url, "token": f"access-{len(fake_google.asked) - 1}", "client_id": APP} and renewed["refresh_token"] == "refresh-1"


def test_the_rights_are_only_for_your_own_account():
    assert not any(s.endswith((":admin", ":master")) for s in zoom.CONNECTOR.scopes)


def test_the_next_meetings_and_their_links(web, assistant, events):
    first = meeting(1, "Standup", 2)
    web.answers["GET meetings"] = [{"meetings": [meeting(2, "Review", 30), first], "next_page_token": "p2"},
                                   {"meetings": [meeting(3, "Far away", 24 * 30), meeting(4, "My room"), meeting(5, "Over", -3)]}]
    web.answers["GET upcoming_meetings"] = {"meetings": [first, meeting(6, "Trip", 5, is_host=False)]}
    lines = assistant.run_tool("zoom_meetings", {}).splitlines()
    assert [line.split(" | ")[1] for line in lines] == ["Standup", "Trip", "Review", "My room"]
    assert lines[1].endswith("| invited | https://zoom.example/j/6") and lines[3].startswith("any time")
    assert "type=upcoming" in web.calls[0][1] and "next_page_token=p2" in web.calls[1][1] and "confirm" not in events.kinds()


def test_without_the_right_for_invitations(web, assistant, vault):
    vault["toby", "zoom"] = json.dumps({"refresh_token": "r", "scopes": [zoom.LIST]})
    connectors.refresh()
    assert assistant.run_tool("zoom_meetings", {}) == "no Zoom meetings coming up" and len(web.calls) == 1 and "zoom_make" not in tools.TOOLS


def test_make_a_meeting_after_a_yes(web, assistant, events):
    begin = (dt.datetime.now() + dt.timedelta(days=1)).replace(hour=15, minute=0, second=0, microsecond=0)
    args = {"title": "Trip", "start": f"{begin:%Y-%m-%dT%H:%M}"}
    assistant.cfg.update(write_actions="auto", permissions={"zoom_make": "auto"})
    events.allow = False
    assert "declined" in assistant.run_tool("zoom_make", args) and web.calls == []
    assert f'make the Zoom meeting "Trip" on {begin:%a} {begin.day} {begin:%b} 15:00, 30 minutes' in events.log[-1][1]
    events.allow = True
    web.answers["POST meetings"] = {"id": 7, "join_url": "https://zoom.example/j/7", "start_url": START_AS_YOU, "password": "x"}
    said = assistant.run_tool("zoom_make", args)
    assert "https://zoom.example/j/7" in said and "zak" not in said and not said.startswith("error")  # not in the list yet is no failure
    method, path, body, safe = web.calls[0]
    assert (method, path, safe) == ("POST", "meetings", False)
    assert body == {"topic": "Trip", "type": 2, "duration": 30, "start_time": begin.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


@pytest.mark.parametrize("more, why", [({"start": "2020-01-31T15:00"}, "already over"), ({"start": "2099-01-31"}, "needs a time"),
                                       ({"start": "soon"}, "isn't a date"), ({"start": "2099-01-31T15:00", "minutes": 5000}, "1 to 1440")])
def test_a_time_that_cannot_be(web, assistant, more, why):
    assert why in assistant.run_tool("zoom_make", {"title": "Trip", **more}) and web.calls == []


def test_nothing_is_made_twice(web, assistant, monkeypatch):
    calls = []

    def lost(method, *a, **k):
        calls.append(method)
        raise tools.ToolError("it may or may not have gone through")

    monkeypatch.setattr(oauth, "fetch", lost)
    assert "may or may not" in assistant.run_tool("zoom_make", {"title": "Trip", "start": "2099-01-31T15:00"}) and calls == ["POST"]
