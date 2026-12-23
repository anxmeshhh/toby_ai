"""Meeting prep: about 10 minutes before a meeting, one silent card saying who's coming, your last
mails with them and files that look related. Off until you turn it on in /settings.

Uses only what you connected and left on Auto in Permissions. Nothing is sent to the AI.
"""

from __future__ import annotations

import datetime as dt
import logging
import re

from . import buddy, knowledge, semantic, tools

log = logging.getLogger("toby.meetings")

BEFORE = dt.timedelta(minutes=10)
RELATED = 0.65  # how close in meaning a file must be: a card has no room for guesses
DULL = {"meeting", "call", "sync", "weekly", "daily", "monthly", "chat", "with", "review", "catch", "about", "team"}
_seen: set = set()  # meetings that had their card


def look(cfg: dict) -> None:
    from .connectors import calendar

    if not tools.may_alone("calendar_agenda", cfg):
        return
    now = dt.datetime.now()
    for event in calendar._events(now, now + BEFORE):
        start, _, all_day = calendar._times(event)
        key = (event.get("id"), start)
        if all_day or start <= now or key in _seen:
            continue
        _seen.add(key)
        buddy.notify(card(event, start, cfg), "meeting", asked=True, quiet=True, until=start.timestamp())


def card(event: dict, start: dt.datetime, cfg: dict) -> str:
    title = str(event.get("summary") or "A meeting")[:80]
    guests = [g for g in event.get("attendees", []) if not g.get("self") and not g.get("resource")]
    names = [str(g.get("displayName") or g.get("email", "someone"))[:40] for g in guests]
    more = f" and {len(names) - 4} more" if len(names) > 4 else ""
    parts = [f"{title} starts at {start:%H:%M}" + (f", with {', '.join(names[:4])}{more}." if names else ".")]
    mails = _mails(guests[:3])
    if mails:
        parts.append(f"Your last mails: {'; '.join(mails)}.")
    files = _files(title, cfg)
    if files:
        parts.append(f"Maybe useful: {', '.join(files)}.")
    return " ".join(parts)


def _mails(guests: list[dict]) -> list[str]:
    from .connectors import gmail

    out = []
    for g in guests:
        address = g.get("email", "")
        if not re.fullmatch(r"[\w.+-]+@[\w.-]+", address):  # it goes into a search
            continue
        try:
            found = gmail.look(f"{{from:{address} to:{address}}}")
            if found:
                out.append(f"{str(g.get('displayName') or address)[:40]}, \"{gmail.subject(found[0]['id'])[:60]}\"")
        except (tools.ToolError, ConnectionError) as exc:  # Gmail isn't connected or didn't answer: a card without mails
            log.info("no mails for the card: %s", exc)
            break
    return out


def _files(title: str, cfg: dict) -> list[str]:
    """Up to 3 files: on the Desktop by name, then documents by meaning."""
    found: list[str] = []
    words = {w for w in re.findall(r"\w{4,}", title.lower())} - DULL
    desktop = tools.known_folder("desktop")
    if tools.may_alone("find_files", cfg) and desktop and desktop.is_dir():
        found += [p.name for p in desktop.iterdir() if words & set(re.findall(r"[^\W_]{4,}", p.stem.lower()))]
    if tools.may_alone("search_knowledge", cfg) and semantic.available():
        try:
            found += [re.split(r"[\\/]", it["path"])[-1] for score, it in knowledge.search(title) if score >= RELATED]
        except semantic.SemanticUnavailable:
            pass
    return list(dict.fromkeys(found))[:3]
