"""Smart links: open the right web page already filled in. Toby never sends anything itself."""

from __future__ import annotations

import datetime as dt
import re
from urllib.parse import quote, urlencode

from .. import private, tools
from . import spec

NAMES = {"gmail": "Gmail", "outlook": "Outlook", "calendar": "Google Calendar", "whatsapp": "WhatsApp",
         "spotify": "Spotify", "maps": "Google Maps"}


LONGEST = 8000  # letters of a link: a browser or a site cuts or refuses longer ones, and half a text looks like all of it
TOO_LONG = "It can go to the clipboard for the user to paste, into a file, or into a Gmail draft if Gmail is connected"


def when(text: str) -> dt.datetime:
    """An ISO time from the AI, as local time without a timezone."""
    try:
        t = dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        return t.astimezone().replace(tzinfo=None) if t.tzinfo else t
    except (ValueError, OSError, OverflowError):
        raise tools.ToolError(f"'{text}' isn't a date I can read; use ISO like 2026-01-31T15:00") from None


def span(start: str, end: str = "") -> tuple[dt.datetime, dt.datetime, bool]:
    """(start, end, all_day). A date without a time is a whole day; otherwise the default is 1 hour."""
    first, all_day = when(start), len(start.strip()) == 10
    if all_day:  # calendars want the day after the last one as the end
        last = dt.datetime.combine(when(end) if end else first, dt.time()) + dt.timedelta(days=1)
    else:
        last = when(end) if end else first + dt.timedelta(hours=1)
    if last <= first:
        raise tools.ToolError("the end is before the start")
    return first, last, all_day


def _url(base: str, **params: str) -> str:
    filled = {k: v for k, v in params.items() if v}
    return base + urlencode(filled, quote_via=quote)  # %20 for spaces: "+" would show up in some apps


NOT_PLAYING = ". Nothing is playing yet: the user must press play on the one they want"


def compose(target: str, to: str = "", subject: str = "", body: str = "", cc: str = "", bcc: str = "",
            start: str = "", end: str = "", location: str = "") -> str:
    if target in ("spotify", "maps") and not subject.strip():
        raise tools.ToolError("need something to search for, in subject")
    if target == "gmail":
        link = _url("https://mail.google.com/mail/?", view="cm", fs="1", to=to, su=subject, body=body, cc=cc, bcc=bcc)
    elif target == "outlook":
        link = _url("https://outlook.office.com/mail/deeplink/compose?", to=to, subject=subject, body=body, cc=cc,
                    bcc=bcc)
    elif target == "calendar":
        dates = ""
        if start:
            first, last, all_day = span(start, end)
            dates = "/".join(t.strftime("%Y%m%d" if all_day else "%Y%m%dT%H%M%S") for t in (first, last))
        link = _url("https://calendar.google.com/calendar/render?", action="TEMPLATE", text=subject, dates=dates,
                    details=body, location=location)
    elif target == "whatsapp":
        link = _url(f"https://wa.me/{re.sub('[^0-9]', '', to)}?", text=body or subject)
    elif target == "maps":
        link = _url("https://www.google.com/maps/search/?", api="1", query=subject)
    elif target == "spotify":
        try:
            tools.launch("uri", "spotify:search:" + quote(subject, safe=""))
            return f"opened Spotify searching for {subject}{NOT_PLAYING}"
        except OSError:  # the app isn't installed
            link = "https://open.spotify.com/search/" + quote(subject, safe="")
    else:
        raise tools.ToolError(f"can't open {target}")
    if len(link) > LONGEST:
        raise tools.ToolError(f"that text is too long for a page that opens filled in, so I opened nothing. {TOO_LONG}")
    if private.browse(link) is False:
        raise tools.ToolError("the browser didn't open the page (the text may be too long)")
    done = f"opened {NAMES[target]}, filled in"
    if target in ("spotify", "maps"):
        return f"opened {NAMES[target]} searching for {subject}" + (NOT_PLAYING if target == "spotify" else "")
    return f"{done}. Nothing is saved yet: the user must press Save" if target == "calendar" else \
        f"{done}. Nothing is sent yet: the user must press Send"


def _describe(a: dict) -> str:
    name = NAMES.get(a.get("target"), "a page")
    return f"searching {name}" if a.get("target") in ("spotify", "maps") else f"filling in {name}"


_TEXT = {"type": "string"}
TOOLS = {"compose": spec(
    compose, "Open a page already filled in (email, event, message, music or map search); the user presses Send.",
    {"target": {**_TEXT, "enum": list(NAMES)},
     "to": {**_TEXT, "description": "Email, or phone with country code"},
     "subject": {**_TEXT, "description": "Subject, event title or search text"},
     "body": _TEXT, "cc": _TEXT, "bcc": _TEXT,
     "start": {**_TEXT, "description": "ISO local time"}, "end": _TEXT, "location": _TEXT},
    ["target"], "read", _describe)}
