"""Zoom through its official API, with an app of your own that only sees your own account: your next meetings with their links, and
a new meeting after your yes.

Meetings you're invited to are named by others: that text is from others (trust.py). Zoom also sends a link that starts a meeting as you.
It's as good as a password, so it's never shown to anybody.
"""

from __future__ import annotations

import datetime as dt

from .. import tools, verify
from . import Connector, calendar, oauth, spec
from .company import Company
from .links import span, when

LIST, SOON, WRITE = "meeting:read:list_meetings", "meeting:read:list_upcoming_meetings", "meeting:write:meeting"
API = "https://api.zoom.us/v2/users/me/"


class _Zoom(Company):
    def _cancel(self, refresh_token: str) -> None:
        """Zoom ends a sign-in by its access token, not by the lasting one."""
        now = oauth.token(self.token_url, grant_type="refresh_token", refresh_token=refresh_token, client_id=self.client_id())
        oauth.token(self.revoke_url, token=now["access_token"], client_id=self.client_id())


ZOOM = _Zoom("zoom", "Zoom", "https://zoom.us/oauth/authorize", "https://zoom.us/oauth/token", revoke_url="https://zoom.us/oauth/revoke",
             manage="https://marketplace.zoom.us (Manage, then Added Apps)", id_looks=r"[\w-]{15,60}",
             id_hint="you need the public client ID, under App Credentials", why_over=" (it does after 90 days without Toby)")


def _coming() -> list[dict]:
    """What's still to come: your own meetings, and for the next 24 hours also the ones you're invited to."""
    found, page = [], {"type": "upcoming", "page_size": 100}
    for _ in range(5):  # shortcut: 500 meetings are enough. More when somebody has that many
        got = ZOOM.api("zoom", "GET", f"{API}meetings", page)
        found += got.get("meetings", [])
        if not got.get("next_page_token"):
            break
        page["next_page_token"] = got["next_page_token"]
    from . import granted

    if SOON in granted("zoom"):
        found += ZOOM.api("zoom", "GET", f"{API}upcoming_meetings").get("meetings", [])
    # a repeated meeting has one number for all its days; without a time it's a room that's always open
    by_time = {(m["id"], m.get("start_time", "")): m for m in found}
    return sorted(by_time.values(), key=lambda m: m.get("start_time") or "9")


def zoom_meetings(days: int = 7) -> str:
    now = dt.datetime.now()
    out = []
    for m in _coming():
        minutes = m.get("duration") or 0
        if m.get("start_time"):
            start = when(m["start_time"])
            if start + dt.timedelta(minutes=minutes or 60) < now or start > now + dt.timedelta(days=max(1, min(180, days))):
                continue
            time = f"{calendar._day(start)} {start:%H:%M}{f', {minutes} minutes' if minutes else ''}"
        else:
            time = "any time"
        out.append(f"{time} | {(m.get('topic') or '(no title)')[:80]} | {'invited | ' if m.get('is_host') is False else ''}{m.get('join_url', '(no link)')}")
    return "\n".join(out[:20]) or "no Zoom meetings coming up"


def _when(start: str, minutes: int) -> dt.datetime:
    begin, _, all_day = span(start)
    if all_day:
        raise tools.ToolError("a meeting needs a time too, like 2026-01-31T15:00")
    if begin < dt.datetime.now() - dt.timedelta(minutes=5):
        raise tools.ToolError(f"{calendar._day(begin)} {begin:%H:%M} is already over")
    if not 1 <= minutes <= 1440:
        raise tools.ToolError("a meeting lasts 1 to 1440 minutes")
    return begin


def _is_there(id: int) -> bool | None:
    """Whether it's in your list. Never "no": the list may be a little behind."""
    return any(m["id"] == id for m in _coming()) or None


def zoom_make(title: str, start: str, minutes: int = 30) -> str:
    begin = _when(start, minutes)
    made = ZOOM.api("zoom", "POST", f"{API}meetings", body={
        "topic": title[:200], "type": 2, "duration": minutes, "start_time": begin.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    if made.get("id") and "zoom_meetings" in tools.TOOLS:
        verify.later(lambda: _is_there(made["id"]))
    return f"made the Zoom meeting '{title[:200]}' on {calendar._day(begin)} {begin:%H:%M}, {minutes} minutes: {made.get('join_url', '(no link)')}"


def _describe(a: dict) -> str:
    minutes = a.get("minutes") or 30
    try:
        begin = _when(str(a.get("start", "")), int(minutes))
        time = f"{calendar._day(begin)} {begin:%H:%M}"
    except (tools.ToolError, ValueError):  # the tool itself will explain what's wrong
        time = a.get("start")
    return f"make the Zoom meeting \"{a.get('title')}\" on {time}, {minutes} minutes"


_TEXT = {"type": "string"}
CONNECTOR = Connector(
    "zoom", "Zoom", {LIST: "see your meetings and their links", SOON: "see the ones you're invited to in the next 24 hours",
                     WRITE: "make a meeting after asking you"},
    {"zoom_meetings": spec(zoom_meetings, "The user's coming Zoom meetings, with the links to join.", {"days": {"type": "integer", "description": "Default 7"}}, [],
                           "read", lambda a: "looking at your Zoom meetings", LIST),
     "zoom_make": spec(zoom_make, "Make a Zoom meeting and get its link. It invites nobody.",
                       {"title": _TEXT, "start": {**_TEXT, "description": "ISO local time"}, "minutes": {"type": "integer", "description": "Default 30"}},
                       ["title", "start"], "sensitive", _describe, WRITE)},
    company=ZOOM)
