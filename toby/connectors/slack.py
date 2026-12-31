"""Slack through its official Web API, with the user key of a small Slack app you make yourself. What he sends goes out as you.

Others wrote the messages, so what these tools return is text from others (trust.py). Sending asks you every time.
"""

from __future__ import annotations

import datetime as dt
import html
import re

from .. import carry, tools, verify
from . import Connector, keys, oauth, saying, spec

API = "https://slack.com/api/"
READ, WRITE = "read", "write"
LONGEST = 4000  # letters: Slack may split a longer message
PAGES = 5  # of 200 people or channels. shortcut: in a bigger Slack someone may not be found, then look them up by id
ENDED = {"invalid_auth", "not_authed", "account_inactive", "token_revoked", "token_expired"}
WHY = {"missing_scope": "this Slack key may not do that. The guide says which rights it needs", "not_in_channel": "you aren't in that channel",
       "channel_not_found": "there's no such channel, or you aren't in it", "is_archived": "that channel is archived",
       "restricted_action": "you may not write there", "ratelimited": "Slack asks to wait a minute"}


def _api(what: str, params: dict | None = None, body: dict | None = None, key: str = "") -> dict:
    got = keys.api(CONNECTOR, "POST" if body else "GET", API + what, params, body, key)
    if got.get("ok"):
        return got
    error = str(got.get("error", ""))  # Slack answers 200 for errors too
    if error in ENDED:
        raise keys.refused(CONNECTOR, key)
    raise oauth.ApiError(200, error, WHY.get(error, f"Slack said no: {error[:100] or 'no reason given'}"))


def _check(key: str) -> list[str]:
    if "bot_id" in _api("auth.test", key=key):
        raise tools.ToolError("that's the key of a bot. Copy the one called User OAuth Token, which starts with xoxp-")
    return [READ, WRITE]  # Slack doesn't say what a key may do: a step it may not do says so itself


def _all(what: str, field: str, **params) -> list[dict]:
    out = []
    for _ in range(PAGES):
        got = _api(what, {"limit": 200, **params})
        out += got.get(field, [])
        params["cursor"] = got.get("response_metadata", {}).get("next_cursor", "")
        if not params["cursor"]:
            break
    return out


def _people() -> dict[str, dict]:
    return {u["id"]: u for u in _all("users.list", "members")}


def _name(user: dict) -> str:
    return user.get("profile", {}).get("display_name") or user.get("real_name") or user.get("name") or "someone"


def _find(chat: str) -> tuple[str, str]:
    """(id, name as you know it) of a channel or a person. Never a guess: with two that fit, he asks which."""
    want = chat.strip().lstrip("#@").casefold()
    people = {i: u for i, u in _people().items() if not u.get("deleted")}
    names = {i: (f"@{_name(u)}" + (f" ({u['real_name']})" if u.get("real_name", _name(u)) != _name(u) else ""), {str(n).casefold() for n in (_name(u), u.get("real_name"), u.get("name")) if n}) for i, u in people.items()}
    if not chat.strip().startswith("@"):
        rooms = _all("users.conversations", "channels", types="public_channel,private_channel", exclude_archived="true")
        names |= {r["id"]: (f"#{r['name']}", {r["name"].casefold()}) for r in rooms}
    if chat.strip().startswith("#"):
        names = {i: n for i, n in names.items() if n[0].startswith("#")}
    if chat.strip() in names:
        return chat.strip(), names[chat.strip()][0]
    found = ([i for i, (_, all_) in names.items() if want in all_]
             or [i for i, (_, all_) in names.items() if any(want in n.split() for n in all_)])  # "Sam" for Sam Miller
    if len(found) == 1:
        return found[0], names[found[0]][0]
    if not found or not want:
        raise tools.ToolError(f"there's no '{chat}' in this Slack, or you aren't in it. Ask the user for the exact name")
    listed = ", ".join(f"{names[i][0]} ({people[i].get('name', '')}, {i})" if i in people else names[i][0] for i in found[:8])
    raise tools.ToolError(f"'{chat}' can be {listed}. Ask the user which one")


def _plain(text: str, people: dict) -> str:
    """A message as you see it: names in the place of ids."""
    def said(m: re.Match) -> str:
        what, _, label = m[1].partition("|")
        if what[:1] == "@":
            return f"@{_name(people[what[1:]])}" if what[1:] in people else label or what
        return f"#{label or what[1:]}" if what[:1] == "#" else (label or "@" + what[1:]) if what[:1] == "!" else what
    return html.unescape(re.sub(r"<([^<>]+)>", said, text))


def _when(ts: str) -> str:
    return f"{dt.datetime.fromtimestamp(float(ts)):%a %d %b %H:%M}"


def slack_find(query: str = "") -> str:
    me = "" if query.strip() else f"<@{_api('auth.test')['user_id']}>"
    # shortcut: Slack calls this search old, but its new one isn't open to every Slack. Move when Slack ends it
    found = _api("search.messages", {"query": query.strip() or me, "count": 20 if query.strip() else 60, "sort": "timestamp"})
    hits = [m for m in found.get("messages", {}).get("matches", []) if me in m.get("text", "")][:20]
    if not hits:
        return "nothing found" if query.strip() else "I found no messages that mention the user. Slack's own Activity page has them all"
    people = _people()
    return "\n".join(f"{_when(m['ts'])} | {_where(m.get('channel', {}), people)} | {_from(m, people)}: {_plain(m.get('text', ''), people)[:200]}" for m in hits)


def _where(channel: dict, people: dict) -> str:
    name = channel.get("name", "")
    return f"chat with {_name(people[name])}" if name in people else f"#{name}"


def _from(m: dict, people: dict) -> str:
    return _name(people[m["user"]]) if m.get("user") in people else m.get("username") or "someone"


def slack_read(chat: str, limit: int = 15) -> str:
    where, name = _find(chat)
    if where[0] in "UW":  # a person: the chat with them has a number of its own
        where = next((c["id"] for c in _all("users.conversations", "channels", types="im") if c.get("user") == where), "")
        if not where:
            return f"there's no chat with {name} yet"
    got, people = _api("conversations.history", {"channel": where, "limit": max(1, min(50, limit))}), _people()
    lines = [f"{_when(m['ts'])} {_from(m, people)}: {_plain(m.get('text', ''), people) or '(no text)'}" for m in reversed(got.get("messages", []))]
    if not lines:
        return f"nothing in {name} yet"
    carry.offer("text", "\n".join(lines), name, "Slack")
    return "\n".join([f"{name}, oldest first:", *lines])


def _prepare(a: dict) -> dict:
    """Look up who it is before he asks: you say yes to that name, and it goes to that one."""
    channel, name = _find(a["to"])
    return {**a, "to": name, "channel": channel}


def _is_there(channel: str, ts: str) -> bool:
    got = _api("conversations.history", {"channel": channel, "latest": ts, "oldest": ts, "inclusive": "true", "limit": 1})
    return any(m.get("ts") == ts for m in got.get("messages", []))


def slack_send(to: str, text: str, channel: str = "") -> str:
    if not text.strip() or len(text) > LONGEST:
        raise tools.ToolError(f"a message has 1 to {LONGEST} letters, and this one {len(text)}" if text.strip() else "there's no text to send")
    # as it is: no bold, no "@channel" that calls everybody
    literal = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    sent = _api("chat.postMessage", body={"channel": channel, "text": literal, "mrkdwn": False})
    if sent.get("ts"):
        verify.later(lambda: _is_there(sent["channel"], sent["ts"]))
    return f"sent to {to} on Slack"


_TEXT = {"type": "string"}
CONNECTOR = Connector(
    "slack", "Slack", {READ: "read and search the channels and chats you're in", WRITE: "send messages as you, after asking you"},
    {"slack_find": spec(slack_find, "Search the user's Slack messages. Without a query: the ones that mention them.",
                        {"query": {**_TEXT, "description": "Slack search, e.g. 'budget in:#general from:@sam after:2026-01-31'"}}, [], "read",
                        lambda a: f"searching Slack for '{a['query']}'" if a.get("query") else "looking who mentioned you on Slack", READ),
     "slack_read": spec(slack_read, "Read the newest messages of a Slack channel, or of the chat with a person.",
                        {"chat": {**_TEXT, "description": "'#general' or a person's name"}, "limit": {"type": "integer", "description": "1-50"}}, ["chat"],
                        "read", lambda a: f"reading {a.get('chat', 'a chat')} on Slack", READ),
     "slack_send": {**spec(slack_send, "Send a Slack message as the user.", {"to": {**_TEXT, "description": "'#general' or a person's name"}, "text": _TEXT},
                           ["to", "text"], "sensitive", lambda a: f"send a message to “{a.get('to', '')}” on Slack{saying(a.get('text'))}", WRITE),
                    "prepare": _prepare}},
    page="https://api.slack.com/apps", check=_check)
