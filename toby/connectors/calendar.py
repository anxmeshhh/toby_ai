"""Google Calendar through its official API. Scope: events on calendars you own.
Works on your main calendar, in this PC's timezone."""

from __future__ import annotations

import datetime as dt
from functools import partial

from .. import buddy, tools, verify
from . import Connector, google, oauth, spec
from .links import span, when

EVENTS = "https://www.googleapis.com/auth/calendar.events.owned"
API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def _midnight(day: str) -> dt.datetime:
    return dt.datetime.combine(when(day) if day else dt.datetime.now(), dt.time())


def _events(start: dt.datetime, end: dt.datetime) -> list[dict]:
    """Events between two local times, in order, without the ones you declined."""
    params = {"timeMin": start.astimezone().isoformat(), "timeMax": end.astimezone().isoformat(),
              "singleEvents": "true", "orderBy": "startTime", "maxResults": 250}  # singleEvents: repeats as real days
    out = []
    while True:
        page = google.api("calendar", "GET", API, params)
        out += page.get("items", [])
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
    return [e for e in out if not any(a.get("self") and a.get("responseStatus") == "declined"
                                      for a in e.get("attendees", []))]


def _times(e: dict) -> tuple[dt.datetime, dt.datetime, bool]:
    """(start, end, all_day) in local time."""
    a, b = e["start"], e["end"]
    return when(a.get("dateTime") or a["date"]), when(b.get("dateTime") or b["date"]), "date" in a


def _day(t: dt.datetime) -> str:
    return f"{t:%a} {t.day} {t:%b}"


def agenda(events, day: str, days: int) -> str:
    """The lines of some days. events(start, end) gets them from Google or Outlook."""
    start = _midnight(day)
    end = start + dt.timedelta(days=max(1, min(31, days)))
    lines = []
    for e in events(start, end):
        a, b, all_day = _times(e)
        clock = "all day" if all_day else f"{a:%H:%M}-{b:%H:%M}"
        place = f" @ {e['location'][:60]}" if e.get("location") else ""
        lines.append(f"{_day(max(a, start))} {clock} {e.get('summary', '(no title)')[:80]}{place}")
    last = end - dt.timedelta(days=1)
    return "\n".join(lines) or f"nothing on {_day(start)}{'' if last == start else ' to ' + _day(last)}"


def calendar_agenda(day: str = "", days: int = 1) -> str:
    return agenda(_events, day, days)


def calendar_free(day: str = "", minutes: int = 30, earliest: str = "09:00", latest: str = "18:00") -> str:
    midnight = _midnight(day)
    try:
        start, end = (dt.datetime.combine(midnight, dt.time.fromisoformat(t)) for t in (earliest, latest))
    except ValueError:
        raise tools.ToolError("earliest and latest must look like 09:00") from None
    now = dt.datetime.now().replace(second=0, microsecond=0)
    at, free, need = max(start, now), [], dt.timedelta(minutes=max(1, minutes))
    if at >= end:
        return f"{_day(midnight)} between {earliest} and {latest} is already over"
    busy = [_times(e)[:2] for e in _events(at, end) if e.get("transparency") != "transparent"]  # that means "free"
    for a, b in sorted(busy) + [(end, end)]:
        if min(a, end) - at >= need:
            free.append(f"{at:%H:%M}-{min(a, end):%H:%M}")
        at = max(at, b)
    return f"free on {_day(midnight)}: {', '.join(free)}" if free else \
        f"no free {minutes} minutes on {_day(midnight)} between {earliest} and {latest}"


def _label(start: str, end: str) -> str:
    a, b, all_day = span(start, end)
    if all_day:
        last = b - dt.timedelta(days=1)
        return f"{_day(a)}{'' if last == a else ' to ' + _day(last)}, all day"
    return f"{_day(a)} {a:%H:%M}-{'' if a.date() == b.date() else _day(b) + ' '}{b:%H:%M}"


def _is_there(event: str) -> bool:
    try:
        return google.api("calendar", "GET", f"{API}/{event}").get("status") != "cancelled"
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell


def take_out(event: str) -> None:
    google.api("calendar", "DELETE", f"{API}/{event}")


def calendar_add(title: str, start: str, end: str = "", location: str = "", details: str = "") -> str:
    a, b, all_day = span(start, end)
    event = {"summary": title, "location": location, "description": details}
    for key, t in (("start", a), ("end", b)):
        event[key] = {"date": f"{t:%Y-%m-%d}"} if all_day else {"dateTime": t.astimezone().isoformat()}
    made = google.api("calendar", "POST", API, body={k: v for k, v in event.items() if v})
    if made.get("id"):
        buddy.can_undo(partial(take_out, made["id"]))
        verify.later(lambda: _is_there(made["id"]))
    return f"added '{title}' on {_label(start, end)}"


def _describe_add(a: dict, where: str = "calendar") -> str:
    try:
        label = _label(str(a.get("start", "")), str(a.get("end") or ""))
    except tools.ToolError:  # the tool itself will explain what's wrong
        label = a.get("start")
    place = f", at {a['location']}" if a.get("location") else ""
    return f"add \"{a.get('title')}\" to your {where} on {label}{place}"


_TEXT = {"type": "string"}
_DAY = {**_TEXT, "description": "YYYY-MM-DD; default today"}
CONNECTOR = Connector(
    "calendar", "Google Calendar", {EVENTS: "see your events, and add new ones"},
    {"calendar_agenda": spec(calendar_agenda, "The user's Google Calendar events for a day or several.",
                             {"day": _DAY, "days": {"type": "integer"}}, [], "read",
                             lambda a: "checking your calendar", EVENTS),
     "calendar_free": spec(calendar_free, "Free time in the user's calendar on a day.",
                           {"day": _DAY, "minutes": {"type": "integer", "description": "Shortest gap; default 30"},
                            "earliest": {**_TEXT, "description": "HH:MM; default 09:00"},
                            "latest": {**_TEXT, "description": "HH:MM; default 18:00"}}, [], "read",
                           lambda a: "looking for free time", EVENTS),
     "calendar_add": spec(calendar_add, "Add an event to the user's Google Calendar.",
                          {"title": _TEXT, "start": {**_TEXT, "description": "ISO local time, or a date for all day"},
                           "end": {**_TEXT, "description": "Default 1 hour later"}, "location": _TEXT,
                           "details": _TEXT}, ["title", "start"], "write", _describe_add, EVENTS)},
    company=google.GOOGLE)
