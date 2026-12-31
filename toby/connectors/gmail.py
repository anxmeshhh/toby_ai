"""Gmail through its official API. Scopes: read mail, and write drafts / send.

Mail is written by strangers: what these tools return reaches the AI as labelled data like
any tool result, and sending always asks you, whatever a mail says.
"""

from __future__ import annotations

import base64
import mimetypes
import re
from email.message import EmailMessage
from email.utils import getaddresses
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

from .. import carry, config, filework, tools, verify
from . import Connector, google, oauth, spec

READ = "https://www.googleapis.com/auth/gmail.readonly"
WRITE = "https://www.googleapis.com/auth/gmail.compose"
NO_TEXT = "(no text)"
API = "https://gmail.googleapis.com/gmail/v1/users/me/"


def _headers(message: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in message.get("payload", {}).get("headers", [])}


def gmail_search(query: str = "", limit: int = 5) -> str:
    found = google.api("gmail", "GET", API + "messages",
                       {"q": query or "in:inbox", "maxResults": max(1, min(10, limit))}).get("messages", [])
    if not found:
        return "no messages found"
    out = []
    for m in found:
        m = google.api("gmail", "GET", f"{API}messages/{quote(m['id'], safe='')}",
                       {"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
        h = _headers(m)
        unread = "UNREAD " if "UNREAD" in m.get("labelIds", []) else ""
        out.append(f"{unread}id={m['id']} | {h.get('date', '')[:22]} | {h.get('from', '')[:60]} | "
                   f"{h.get('subject', '(no subject)')[:80]}")
    return "\n".join(out)


def look(query: str, limit: int = 1) -> list[dict]:
    """Search on Toby's own account, for watches and checks. Only when you let Gmail search run on Auto."""
    if "gmail_search" not in tools.TOOLS:
        raise tools.ToolError("Gmail isn't connected. The user can run: toby connect gmail")
    if tools.permission("gmail_search", config.load()) != "auto":
        raise tools.ToolError("Gmail search must be on Auto in Permissions for me to look by myself")
    return google.api("gmail", "GET", API + "messages", {"q": query, "maxResults": limit}).get("messages", [])


def subject(id: str) -> str:
    return _headers(google.api("gmail", "GET", f"{API}messages/{quote(id, safe='')}",
                               {"format": "metadata", "metadataHeaders": ["Subject"]})).get("subject", "(no subject)")


class PageText(HTMLParser):
    """The readable text of an HTML mail or page, in .out."""

    def __init__(self):
        super().__init__()
        self.out, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title"):
            self.hidden += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(data)


def page_text(html: str) -> str:
    parser = PageText()
    parser.feed(html)
    parser.close()
    return "".join(parser.out)


def tidy(text: str, links: bool = False) -> str:
    """Without the empty lines and wide gaps. links: keep the long ones too."""
    if not links:  # tracking links would crowd out the words
        text = re.sub(r"https?://\S{80,}", "(long link)", text)
    return re.sub(r"\s*\n\s*", "\n", re.sub(r"[^\S\n]+", " ", text)).strip()


def _parts(payload: dict) -> list[dict]:
    return [payload] + [p for part in payload.get("parts", []) for p in _parts(part)]


def _body(payload: dict, links: bool = False) -> str:
    """The mail's text: its plain version, or its HTML version without the tags.
    links: keep the long ones too."""
    for kind in ("text/plain", "text/html"):
        texts = []
        for p in _parts(payload):
            data = p.get("body", {}).get("data", "")
            if p.get("mimeType") == kind and data and not p.get("filename"):
                texts.append(base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace"))
        text = "\n".join(texts)
        if kind == "text/html":
            text = page_text(text)
        if text.strip():
            return tidy(text, links)
    return NO_TEXT


def gmail_read(id: str) -> str:
    m = google.api("gmail", "GET", f"{API}messages/{quote(id, safe='')}", {"format": "full"})
    h, payload = _headers(m), m.get("payload", {})
    files = [p["filename"] for p in _parts(payload) if p.get("filename")]
    if (text := _body(payload, links=True)) != NO_TEXT:
        carry.offer("text", text, h.get("subject", ""), f"a mail from {h.get('from', '')}")
    return (f"From: {h.get('from', '')}\nTo: {h.get('to', '')}\nDate: {h.get('date', '')}\n"
            f"Subject: {h.get('subject', '')}\n" + (f"Attachments: {', '.join(files)}\n" if files else "")
            + "\n" + _body(payload))


def message(id: str) -> dict:
    """One mail in pieces, for Toby's own checks. "when" is when Gmail got it."""
    m = google.api("gmail", "GET", f"{API}messages/{quote(id, safe='')}", {"format": "full"})
    h = _headers(m)
    return {"from": h.get("from", ""), "to": h.get("to", ""), "subject": h.get("subject", ""),
            "labels": m.get("labelIds", []), "when": int(m["internalDate"]) / 1000, "text": _body(m.get("payload", {}), links=True)}


def _addresses(*fields: str) -> list[str]:
    return [address for _, address in getaddresses([f for f in fields if f])]


BIGGEST = 18_000_000  # bytes: Gmail takes 25 MB, and a file in a mail gets a third longer


def _attach(msg: EmailMessage, file: str) -> None:
    path = Path(file)
    if not path.is_absolute():  # you say yes to one file, not to a name that may fit several
        raise tools.ToolError(f"I need the full path of '{file}': look for it with find_files first")
    path = filework.find(file)
    if not 0 < path.stat().st_size <= BIGGEST:
        raise tools.ToolError(f"{path.name} is empty, or over {BIGGEST // 1_000_000} MB and too big for a mail")
    kind, coded = mimetypes.guess_type(path.name)
    main, _, sub = (kind if kind and not coded else "application/octet-stream").partition("/")
    msg.add_attachment(path.read_bytes(), maintype=main, subtype=sub, filename=path.name)


def check_people(to: str, cc: str = "", bcc: str = "") -> None:
    bad = [a for a in _addresses(to, cc, bcc) if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a)]
    if bad or not _addresses(to):
        raise tools.ToolError(f"'{to if not bad else bad[0]}' isn't an email address; ask the user for it")


def _mail(to: str, subject: str, body: str, cc: str, bcc: str, file: str) -> dict:
    check_people(to, cc, bcc)
    msg = EmailMessage()
    for name, value in (("To", to), ("Cc", cc), ("Bcc", bcc), ("Subject", subject)):
        if value:
            msg[name] = value  # refuses line breaks, so nothing can smuggle in another header
    msg.set_content(body)
    if file:
        _attach(msg, file)
    return {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}


def _is_there(what: str, label: str) -> bool:
    try:
        found = google.api("gmail", "GET", API + what, {"format": "minimal"})
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell
    return label in found.get("message", found).get("labelIds", [])


def gmail_draft(to: str, subject: str, body: str, cc: str = "", bcc: str = "", file: str = "") -> str:
    made = google.api("gmail", "POST", API + "drafts", body={"message": _mail(to, subject, body, cc, bcc, file)})
    if made.get("id"):
        verify.later(lambda: _is_there(f"drafts/{quote(made['id'], safe='')}", "DRAFT"))
    return f"draft to {to} saved in Gmail; it has not been sent"


def gmail_send(to: str, subject: str, body: str, cc: str = "", bcc: str = "", file: str = "") -> str:
    sent = google.api("gmail", "POST", API + "messages/send", body=_mail(to, subject, body, cc, bcc, file))
    if sent.get("id") and "gmail_read" in tools.TOOLS:  # Google only lets Toby look at sent mail if you let it read mail
        verify.later(lambda: _is_there(f"messages/{quote(sent['id'], safe='')}", "SENT"))
    return f"sent to {', '.join(_addresses(to, cc, bcc))}"


def _describe(verb: str):
    """What you approve: every real address (a name like "Mum" can hide another one), subject, first words."""
    def line(a: dict) -> str:
        people = _addresses(*(str(a.get(k) or "") for k in ("to", "cc", "bcc")))
        words = " ".join(str(a.get("body", "")).split())
        return (f"{verb} to {', '.join(people) or a.get('to')}, subject \"{' '.join(str(a.get('subject', '')).split())}\""
                f", saying \"{words[:120]}{'…' if len(words) > 120 else ''}\""
                + (f", with the file {Path(a['file']).name}" if a.get("file") else ""))
    return line


_TEXT = {"type": "string"}
_MAIL = {"to": {**_TEXT, "description": "Email addresses, comma separated"}, "subject": _TEXT, "body": _TEXT,
         "cc": _TEXT, "bcc": _TEXT, "file": {**_TEXT, "description": "Full path of a file to attach"}}
CONNECTOR = Connector(
    "gmail", "Gmail", {READ: "read and search your mail", WRITE: "write drafts, and send mail after asking you"},
    {"gmail_search": spec(
        gmail_search, "List or search the user's Gmail. Gives ids for gmail_read.",
        {"query": {**_TEXT, "description": "Gmail search, e.g. 'is:unread from:sam newer_than:7d'; default: inbox"},
         "limit": {"type": "integer", "description": "1-10"}}, [], "read",
        lambda a: f"searching your mail for '{a['query']}'" if a.get("query") else "checking your inbox", READ),
     "gmail_read": spec(gmail_read, "Read one Gmail message.", {"id": _TEXT}, ["id"], "read",
                        lambda a: "reading a mail", READ),
     "gmail_draft": spec(gmail_draft, "Save a draft in Gmail without sending it.", _MAIL, ["to", "subject", "body"],
                         "write", _describe("save a draft"), WRITE),
     "gmail_send": spec(gmail_send, "Send an email from the user's Gmail now. Only when they said to send it.", _MAIL,
                        ["to", "subject", "body"], "sensitive", _describe("send an email"), WRITE)},
    company=google.GOOGLE)
