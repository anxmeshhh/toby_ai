"""Outlook's mail and calendar through Microsoft Graph, for a personal, work or school account.

Mail and invitations are written by strangers: what these tools return is text from others (trust.py), and saving, adding and
sending always ask you. Microsoft has no right that is only for drafts: "Mail.ReadWrite" could change mail too. Toby has no tool for that.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import time
from functools import partial
from urllib.parse import quote

from .. import buddy, carry, tools, verify
from . import Connector, calendar, gmail, oauth, spec
from .links import span
from .microsoft import GRAPH, MICROSOFT, api

MAIL, SEND, EVENTS = "Mail.ReadWrite", "Mail.Send", "Calendars.ReadWrite"
_ids: dict[str, str] = {}  # short id → Microsoft's own, which is over 100 letters. The AI would copy it wrong


def _who(one: dict | None) -> str:
    a = (one or {}).get("emailAddress", {})
    name, address = a.get("name", ""), a.get("address", "")
    return f"{name} <{address}>" if name and address and name != address else address or name


def _local(t: dict) -> dt.datetime:
    """Graph's time (UTC, seven digits after the second) as local time."""
    return dt.datetime.fromisoformat(t["dateTime"][:19] + "+00:00").astimezone().replace(tzinfo=None)


def outlook_search(query: str = "", unread: bool = False, limit: int = 5) -> str:
    limit = max(1, min(10, limit))
    params = {"$select": "id,from,subject,receivedDateTime,isRead", "$top": 50 if unread and query else limit}
    if query:  # Graph can't sort or filter a search, it gives the newest first
        path, params["$search"] = "me/messages", '"' + query.replace("\\", "\\\\").replace('"', '\\"') + '"'
    else:
        path, params["$orderby"] = "me/mailFolders/inbox/messages", "receivedDateTime desc"
        if unread:  # what it is sorted by has to come first in the filter too
            params["$filter"] = "receivedDateTime ge 1990-01-01T00:00:00Z and isRead eq false"
    out = []
    for m in [m for m in api("outlook", "GET", path, params).get("value", []) if not (unread and m.get("isRead"))][:limit]:
        short = hashlib.sha256(m["id"].encode()).hexdigest()[:10]
        _ids[short] = m["id"]
        out.append(f"{'' if m.get('isRead') else 'UNREAD '}id={short} | {_local({'dateTime': m['receivedDateTime']}):%a %d %b %Y %H:%M} | "
                   f"{_who(m.get('from'))[:60]} | {(m.get('subject') or '(no subject)')[:80]}")
    return "\n".join(out) or "no messages found"


def outlook_read(id: str) -> str:
    if id not in _ids:
        raise tools.ToolError(f"I don't know a mail '{id}'. outlook_search gives the ids")
    path = f"me/messages/{quote(_ids[id], safe='')}"
    m = api("outlook", "GET", path, {"$select": "from,toRecipients,subject,receivedDateTime,body,hasAttachments"},
            headers={"Prefer": 'outlook.body-content-type="text"'})
    files = [f.get("name", "") for f in api("outlook", "GET", f"{path}/attachments", {"$select": "name"}).get("value", [])] if m.get("hasAttachments") else []
    whole, sender = gmail.tidy(m.get("body", {}).get("content", ""), links=True), _who(m.get("from"))
    if whole:
        carry.offer("text", whole, m.get("subject") or "", f"a mail from {sender}")
    return (f"From: {sender}\nTo: {', '.join(map(_who, m.get('toRecipients', [])))}\nDate: {_local({'dateTime': m['receivedDateTime']}):%a %d %b %Y %H:%M}\n"
            f"Subject: {m.get('subject') or ''}\n" + (f"Attachments: {', '.join(files)}\n" if files else "") + "\n" + (gmail.tidy(whole) or gmail.NO_TEXT))


def _mail(to: str, subject: str, body: str, cc: str, bcc: str) -> dict:
    gmail.check_people(to, cc, bcc)
    people = {key: [{"emailAddress": {"address": a}} for a in gmail._addresses(value)]
              for key, value in (("toRecipients", to), ("ccRecipients", cc), ("bccRecipients", bcc))}
    return {"subject": subject, "body": {"contentType": "Text", "content": body}, **people}


def _is_there(path: str) -> bool:
    try:
        return bool(api("outlook", "GET", path, {"$select": "id"}).get("id"))
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell


def outlook_draft(to: str, subject: str, body: str, cc: str = "", bcc: str = "") -> str:
    made = api("outlook", "POST", "me/messages", body=_mail(to, subject, body, cc, bcc))
    if made.get("id"):
        verify.later(lambda: _is_there(f"me/messages/{quote(made['id'], safe='')}"))
    return f"draft to {to} saved in Outlook; it has not been sent"


def _went_out(subject: str, people: set[str], since: float) -> bool | None:
    """Whether it's in Sent Items. Never "no": Microsoft takes a mail first and may put it there a little later."""
    for m in api("outlook", "GET", "me/mailFolders/sentitems/messages", {"$select": "subject,toRecipients,sentDateTime", "$orderby": "sentDateTime desc", "$top": 5}).get("value", []):
        sent_to = {r["emailAddress"].get("address", "").casefold() for r in m.get("toRecipients", [])}
        if (m.get("subject") or "") == subject and sent_to == people and _local({"dateTime": m["sentDateTime"]}).timestamp() > since - 60:
            return True
    return None


def outlook_send(to: str, subject: str, body: str, cc: str = "", bcc: str = "") -> str:
    now = time.time()
    api("outlook", "POST", "me/sendMail", body={"message": _mail(to, subject, body, cc, bcc)})
    if "outlook_read" in tools.TOOLS:  # only if he may look at the mail too
        verify.later(lambda: _went_out(subject, {a.casefold() for a in gmail._addresses(to)}, now))
    return f"sent to {', '.join(gmail._addresses(to, cc, bcc))}"


def _events(start: dt.datetime, end: dt.datetime) -> list[dict]:
    """Events between two local times in the shape calendar.py works with, without the ones you declined."""
    utc = [t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") for t in (start, end)]
    page = api("outlook", "GET", "me/calendarView", {"startDateTime": utc[0], "endDateTime": utc[1], "$orderby": "start/dateTime", "$top": 100,
                                                     "$select": "subject,start,end,isAllDay,isCancelled,location,responseStatus"})
    found = page.get("value", [])
    while page.get("@odata.nextLink", "").startswith(GRAPH):  # the sign-in goes along, so to nowhere else
        page = MICROSOFT.api("outlook", "GET", page["@odata.nextLink"])
        found += page.get("value", [])
    out = []
    for e in found:
        if e.get("isCancelled") or e.get("responseStatus", {}).get("response") == "declined":
            continue
        # a whole day is a date and has no time zone
        a, b = ({"date": e[k]["dateTime"][:10]} if e.get("isAllDay") else {"dateTime": e[k]["dateTime"][:19] + "Z"} for k in ("start", "end"))
        out.append({"summary": e.get("subject") or "(no title)", "start": a, "end": b, "location": e.get("location", {}).get("displayName", "")})
    return [e for e in out if calendar._times(e)[1] > start and calendar._times(e)[0] < end]


def outlook_agenda(day: str = "", days: int = 1) -> str:
    return calendar.agenda(_events, day, days)


def take_out(event: str) -> None:
    api("outlook", "DELETE", f"me/events/{quote(event, safe='')}")


def outlook_add(title: str, start: str, end: str = "", location: str = "", details: str = "") -> str:
    a, b, all_day = span(start, end)
    event = {"subject": title, "isAllDay": all_day, "body": {"contentType": "Text", "content": details}, "location": {"displayName": location}}
    for key, t in (("start", a), ("end", b)):
        event[key] = {"dateTime": f"{t if all_day else t.astimezone(dt.timezone.utc):%Y-%m-%dT%H:%M:%S}", "timeZone": "UTC"}
    made = api("outlook", "POST", "me/events", body=event)
    if made.get("id"):
        buddy.can_undo(partial(take_out, made["id"]))
        verify.later(lambda: _is_there(f"me/events/{quote(made['id'], safe='')}"))
    return f"added '{title}' on {calendar._label(start, end)}"


_TEXT = {"type": "string"}
_MAIL = {"to": {**_TEXT, "description": "Email addresses, comma separated"}, "subject": _TEXT, "body": _TEXT, "cc": _TEXT, "bcc": _TEXT}
CONNECTOR = Connector(
    "outlook", "Outlook", {MAIL: "read and search your mail, and save drafts after asking you", SEND: "send mail after asking you",
                           EVENTS: "see your events, and add new ones after asking you"},
    {"outlook_search": spec(outlook_search, "List or search the user's Outlook mail. Gives ids for outlook_read.",
                            {"query": {**_TEXT, "description": "Words, or e.g. 'from:sam subject:trip'; default: inbox"},
                             "unread": {"type": "boolean"}, "limit": {"type": "integer", "description": "1-10"}}, [], "read",
                            lambda a: f"searching your Outlook mail for '{a['query']}'" if a.get("query") else "checking your Outlook inbox", MAIL),
     "outlook_read": spec(outlook_read, "Read one Outlook mail.", {"id": _TEXT}, ["id"], "read", lambda a: "reading a mail", MAIL),
     "outlook_draft": spec(outlook_draft, "Save a draft in Outlook without sending it.", _MAIL, ["to", "subject", "body"], "sensitive",
                           gmail._describe("save a draft in Outlook"), MAIL),
     "outlook_send": spec(outlook_send, "Send an email from the user's Outlook now. Only when they said to send it.", _MAIL, ["to", "subject", "body"],
                          "sensitive", gmail._describe("send an email from Outlook"), SEND),
     "outlook_agenda": spec(outlook_agenda, "The user's Outlook calendar for a day or several.", {"day": calendar._DAY, "days": {"type": "integer"}}, [], "read",
                            lambda a: "checking your Outlook calendar", EVENTS),
     "outlook_add": spec(outlook_add, "Add an event to the user's Outlook calendar.",
                         {"title": _TEXT, "start": {**_TEXT, "description": "ISO local time, or a date for all day"},
                          "end": {**_TEXT, "description": "Default 1 hour later"}, "location": _TEXT, "details": _TEXT}, ["title", "start"], "sensitive",
                         lambda a: calendar._describe_add(a, "Outlook calendar"), EVENTS)},
    company=MICROSOFT)
