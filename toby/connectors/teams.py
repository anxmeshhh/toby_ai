"""Chats in Microsoft Teams through Microsoft Graph. Only for a work or school account: Microsoft has no way in for personal ones.
Channels aren't here: an administrator would have to allow Toby to read them.

What others write there is text from others (trust.py), and a message goes out only after your yes.
"""

from __future__ import annotations

import datetime as dt
from urllib.parse import quote

from .. import carry, tools, verify
from . import Connector, gmail, oauth, saying, spec
from .microsoft import MICROSOFT, api

READ, WRITE, ME = "Chat.Read", "ChatMessage.Send", "User.Read"
LONGEST = 20_000  # letters; Teams takes about 28 KB


def _when(t: str) -> str:
    return f"{dt.datetime.fromisoformat(t[:19] + '+00:00').astimezone():%a %d %b %H:%M}" if t else ""


def _chats() -> dict[str, tuple[str, set[str], dict]]:
    """id → (its name as you know it, the names it goes by, the chat), the newest first."""
    me = api("teams", "GET", "me", {"$select": "id"}).get("id")
    # shortcut: the 50 newest chats, as many as Graph gives at once. Follow "nextLink" when an older one is needed
    got = api("teams", "GET", "me/chats", {"$expand": "members,lastMessagePreview", "$orderby": "lastMessagePreview/createdDateTime desc", "$top": 50})
    out = {}
    for c in got.get("value", []):
        people = [m for m in c.get("members", []) if m.get("userId") != me]
        names = [m.get("displayName") or m.get("email") or "someone" for m in people]
        if c.get("chatType") == "oneOnOne" and len(people) == 1:
            mail = people[0].get("email") or ""
            out[c["id"]] = f"{names[0]}{f' ({mail})' if mail else ''}", {names[0].casefold(), mail.casefold()} - {""}, c
        else:
            called = c.get("topic") or ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "") or "a chat with nobody else"
            out[c["id"]] = f"the group {called}", {called.casefold()}, c
    return out


def _find(chat: str) -> tuple[str, str]:
    """(id, name) of a chat. Never a guess: with two that fit, he asks which."""
    want, chats = chat.strip().casefold(), _chats()
    if chat.strip() in chats:
        return chat.strip(), chats[chat.strip()][0]
    found = ([i for i, (name, called, _) in chats.items() if want in called or want == name.casefold()]
             or [i for i, (_, called, _) in chats.items() if any(want in n.split() for n in called)])  # "Sam" for Sam Miller
    if len(found) == 1:
        return found[0], chats[found[0]][0]
    if not found or not want:
        raise tools.ToolError(f"there's no '{chat}' in the 50 newest Teams chats. Ask the user for the exact name")
    raise tools.ToolError(f"'{chat}' can be {', '.join(f'{chats[i][0]} ({i})' for i in found[:6])}. Ask the user which one")


def _plain(body: dict | None) -> str:
    text = (body or {}).get("content") or ""
    return gmail.tidy(gmail.page_text(text) if (body or {}).get("contentType") == "html" else text, links=True)


def _from(m: dict) -> str:
    who = m.get("from") or {}
    return (who.get("user") or who.get("application") or {}).get("displayName") or "someone"


def teams_find(query: str = "") -> str:
    out, want = [], query.strip().casefold()
    for name, _, c in _chats().values():
        last = c.get("lastMessagePreview") or {}
        text = " ".join(_plain(last.get("body")).split())
        if want in f"{name} {text}".casefold():
            out.append(f"{name} | {_when(last.get('createdDateTime', ''))} | {_from(last)}: {text[:160]}" if text else name)
    return "\n".join(out[:20]) or "nothing found in the newest chats"


def teams_read(chat: str, limit: int = 15) -> str:
    where, name = _find(chat)
    got = api("teams", "GET", f"me/chats/{quote(where, safe='')}/messages", {"$top": max(1, min(50, limit))}).get("value", [])
    lines = [f"{_when(m.get('createdDateTime', ''))} {_from(m)}: {_plain(m.get('body')) or '(no text)'}" for m in reversed(got)
             if m.get("messageType", "message") == "message" and not m.get("deletedDateTime")]
    if not lines:
        return f"nothing in {name} yet"
    carry.offer("text", "\n".join(lines), name, "Teams")
    return "\n".join([f"{name}, oldest first:", *lines])


def _prepare(a: dict) -> dict:
    """Look up which chat it is before he asks: you say yes to that name, and it goes to that one."""
    chat, name = _find(a["to"])
    return {**a, "to": name, "chat": chat}


def _is_there(path: str) -> bool:
    try:
        return not api("teams", "GET", path).get("deletedDateTime")
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell


def teams_send(to: str, text: str, chat: str = "") -> str:
    if not text.strip() or len(text) > LONGEST:
        raise tools.ToolError(f"a message has 1 to {LONGEST} letters, and this one {len(text)}" if text.strip() else "there's no text to send")
    path = f"chats/{quote(chat, safe='')}/messages"
    sent = api("teams", "POST", path, body={"body": {"contentType": "text", "content": text}})
    if sent.get("id"):
        verify.later(lambda: _is_there(f"{path}/{quote(sent['id'], safe='')}"))
    return f"sent to {to} on Teams"


_TEXT = {"type": "string"}
_CHAT = {**_TEXT, "description": "A person's name, or the name of a group chat"}
CONNECTOR = Connector(
    "teams", "Microsoft Teams", {READ: "read the chats you're in", WRITE: "send messages as you, after asking you", ME: "know which of the names is yours"},
    {"teams_find": spec(teams_find, "The user's newest Teams chats, with the last message of each.", {"query": {**_TEXT, "description": "A name or word"}}, [], "read",
                        lambda a: "looking at your Teams chats", READ),
     "teams_read": spec(teams_read, "Read the newest messages of a Teams chat.", {"chat": _CHAT, "limit": {"type": "integer", "description": "1-50"}}, ["chat"], "read",
                        lambda a: f"reading the chat with {a.get('chat', 'someone')} on Teams", READ),
     "teams_send": {**spec(teams_send, "Send a Teams chat message as the user.", {"to": _CHAT, "text": _TEXT}, ["to", "text"], "sensitive",
                           lambda a: f"send a message to “{a.get('to', '')}” on Teams{saying(a.get('text'))}", WRITE), "prepare": _prepare}},
    company=MICROSOFT)
