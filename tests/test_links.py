"""Smart links: the right page, already filled in. The browser is faked (see conftest)."""

from urllib.parse import parse_qs, urlsplit

import pytest

from toby import private, tools
from toby.connectors import links

TRICKY = "Hi & bye?\nनमस्ते 100% #1 + 🙂"


def opened(pc, **kwargs) -> tuple[str, dict]:
    links.compose(**kwargs)
    parts = urlsplit(pc.browser[-1])
    return f"{parts.scheme}://{parts.netloc}{parts.path}", {k: v[0] for k, v in parse_qs(parts.query).items()}


def test_exact_encoding(pc):
    links.compose("gmail", to="a@b.com", subject="Hi there", body="x & y\nz é")
    assert pc.browser == ["https://mail.google.com/mail/?view=cm&fs=1&to=a%40b.com&su=Hi%20there"
                          "&body=x%20%26%20y%0Az%20%C3%A9"]


@pytest.mark.parametrize("kwargs, page, query", [
    ({"target": "gmail", "to": "a@b.com", "subject": TRICKY, "body": TRICKY, "cc": "c@d.com", "bcc": "e@f.com"},
     "https://mail.google.com/mail/",
     {"view": "cm", "fs": "1", "to": "a@b.com", "su": TRICKY, "body": TRICKY, "cc": "c@d.com", "bcc": "e@f.com"}),
    ({"target": "outlook", "to": "a@b.com", "subject": TRICKY, "body": TRICKY},
     "https://outlook.office.com/mail/deeplink/compose", {"to": "a@b.com", "subject": TRICKY, "body": TRICKY}),
    ({"target": "whatsapp", "to": "+91 98765-43210", "body": TRICKY}, "https://wa.me/919876543210", {"text": TRICKY}),
    ({"target": "whatsapp", "body": TRICKY}, "https://wa.me/", {"text": TRICKY}),
    ({"target": "maps", "subject": TRICKY}, "https://www.google.com/maps/search/", {"api": "1", "query": TRICKY}),
    ({"target": "calendar", "subject": TRICKY, "start": "2026-12-24T15:00", "body": "bring cake", "location": "Home"},
     "https://calendar.google.com/calendar/render",
     {"action": "TEMPLATE", "text": TRICKY, "dates": "20261224T150000/20261224T160000", "details": "bring cake",
      "location": "Home"}),
])
def test_pages(pc, kwargs, page, query):
    assert opened(pc, **kwargs) == (page, query)


@pytest.mark.parametrize("start, end, dates", [
    ("2026-12-24T15:00:00", "2026-12-24T15:30:00", "20261224T150000/20261224T153000"),
    ("2026-12-24T23:30", "", "20261224T233000/20261225T003000"),
    ("2026-12-24", "", "20261224/20261225"),  # no time: the whole day
    ("2026-12-24", "2026-12-26", "20261224/20261227"),
])
def test_calendar_dates(pc, start, end, dates):
    assert opened(pc, target="calendar", subject="x", start=start, end=end)[1]["dates"] == dates


def test_times_with_a_timezone_become_local():
    import datetime as dt

    local = dt.datetime(2026, 12, 24, 15, 0)
    assert links.when(local.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")) == local


@pytest.mark.parametrize("kwargs, problem", [
    ({"target": "calendar", "start": "next friday"}, "isn't a date"),
    ({"target": "calendar", "start": "2026-12-24T15:00", "end": "2026-12-24T14:00"}, "before the start"),
    ({"target": "maps"}, "search for"),
])
def test_bad_input(pc, kwargs, problem):
    with pytest.raises(tools.ToolError, match=problem):
        links.compose(**kwargs)
    assert pc.browser == []


def test_spotify_app_then_website(pc, monkeypatch):
    links.compose("spotify", subject="lofi & chill")
    assert pc.launched == [("uri", "spotify:search:lofi%20%26%20chill")] and pc.browser == []

    def no_app(kind, target):
        raise OSError("no app for spotify:")

    monkeypatch.setattr(tools, "launch", no_app)
    links.compose("spotify", subject="lofi & chill")
    assert pc.browser == ["https://open.spotify.com/search/lofi%20%26%20chill"]


def test_page_that_does_not_open_is_an_error(monkeypatch):
    monkeypatch.setattr(private.webbrowser, "open", lambda url: False)
    with pytest.raises(tools.ToolError, match="didn't open"):
        links.compose("gmail", body="x")


def test_runs_without_asking_and_says_who_sends(assistant, events, pc):
    result = assistant.run_tool("compose", {"target": "gmail", "to": "a@b.com"})
    assert "the user must press Send" in result and "confirm" not in events.kinds()
    assert tools.TOOLS["compose"]["risk"] == "read"
