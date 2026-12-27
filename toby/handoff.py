"""Phone to PC: mail yourself "toby: remind me at 6 to call Sam" and Toby does it on this PC. Off until
you turn it on in /settings.

A note runs as if you had typed it here, so anything that changes or sends something still asks you.
So only your own notes may count: a source must be sure that you wrote them.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from email.utils import getaddresses

from . import buddy, config, promises, tools

log = logging.getLogger("toby.handoff")

FILE = config.HOME / "handoff.json"  # ids of the notes already done
OLDEST = 24 * 3600  # a note from before a long break is probably no longer wanted
MAX_CHARS = 1000
SIGNATURE = re.compile(r"^(?:--|(?:Sent from|Get Outlook for) .*)$", re.I | re.M)

submit = None  # set by ahead.start: submit(text) runs it as your request


@dataclass
class Note:
    id: str
    text: str


def gmail_notes(cfg: dict, since: float, seen: list[str]) -> Iterator[Note]:
    """Mails from you to only yourself with your tag in front of the subject."""
    from .connectors import gmail

    if not tools.may_alone("gmail_read", cfg):
        return
    tag = (cfg.get("handoff_tag") or config.DEFAULTS["handoff_tag"]).lower()
    word = re.sub(r"\W+", " ", tag).strip()
    for m in reversed(gmail.look(f"in:sent to:me subject:({word}) after:{int(since)}", limit=10)):  # oldest first
        if f"gmail:{m['id']}" in seen:
            continue
        mail = gmail.message(m["id"])
        # anyone can write your address in From; only Gmail puts SENT on what really left your account
        people = [{address.lower() for _, address in getaddresses([mail[k]])} for k in ("from", "to")]
        if "SENT" not in mail["labels"] or people[0] != people[1] or not mail["subject"].lower().startswith(tag):
            continue
        # a mail you forward to yourself isn't your own words
        body = SIGNATURE.split("" if mail["text"] == "(no text)" else promises.own_words(mail["text"]))[0]
        yield Note(f"gmail:{m['id']}", f"{mail['subject'][len(tag):].strip()}\n{body}".strip()[:MAX_CHARS])


# A source is a function(cfg, since, seen ids) giving Notes. To add one, make sure the sender is you.
SOURCES: list[Callable[[dict, float, list[str]], Iterator[Note]]] = [gmail_notes]


def look(cfg: dict) -> None:
    if not submit or buddy.is_busy():  # it may open something: not over your game or shared screen
        return
    seen = config._read_json(FILE, [])
    for source in SOURCES:
        for note in source(cfg, max(cfg["handoff"], time.time() - OLDEST), seen):
            seen = [*seen, note.id][-200:]
            config.write_file(FILE, json.dumps(seen))  # before running it: a crash must not repeat it
            if note.text:
                log.info("a note from your phone")
                submit(f"open this link: {note.text}" if re.fullmatch(r"https?://\S+", note.text) else note.text)
