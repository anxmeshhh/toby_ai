"""Whose idea was this step? A mail or a web page must never get Toby to act.

Once the AI has read other people's text (a mail, a web page, a window, a file), that text may say "send this to …".
So while it's still in the conversation, a step that changes something asks first, whatever your settings say,
unless your own request has both the action and all its details: "close Notepad" may close Notepad.
Quick commands and recipes never ask because of this: they don't come from the AI.
"""

from __future__ import annotations

import json
import re
import unicodedata

from . import tools

# These give the AI text that someone else may have written.
READS_OTHERS = {"read_window", "look_at_window", "clipboard", "clips", "web_answer", "ask_file", "search_knowledge", "run_command",
                "gmail_search", "gmail_read", "calendar_agenda"}
# How you'd say it yourself. shortcut: English only, and a skill that isn't here always asks after reading
SAID_AS = {
    "close_app": r"close|quit|exit", "window_control": r"close", "type_into": r"type|write|enter|put|paste",
    "click_button": r"click|press|tap|tick", "desktop_doc": r"create|write|make|save|add|append|replace",
    "clipboard": r"copy|clipboard", "pc_setting": r"turn|switch|set|change|make", "gmail_draft": r"draft",
    "reply_here": r"draft|reply", "calendar_add": r"add|schedule|calendar", "memory": r"remember",
}
ASKING = " You didn't ask for this yourself, and I've read text from others."


def _flat(text: str) -> str:
    """Only letters and digits, so quotes, spacing and capitals don't matter."""
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text.casefold())
    return f" {' '.join(kept.split())} "


def _said(value, words: str) -> bool:
    """This detail, word for word, in your request. A yes (like press_enter), a list or only signs: never."""
    if value is False or value == "":
        return True
    if value is True or not isinstance(value, (str, int, float)):
        return False
    flat = _flat(str(value))
    return bool(flat.strip()) and flat in words


def _made_up_link(url: str, words: str, read: str) -> bool:
    """An address the AI wrote itself: it could carry what it read to someone else's site. Not one you said, one it
    was given, or just a site's name."""
    site = re.sub(r"^(https?://)?(www\.)?", "", url.strip().lower()).rstrip("/")
    return not (site in tools.SITES or re.fullmatch(r"[a-z-]+\.[a-z]{2,}", site) or _said(url, words) or url.strip() in read)


def not_your_idea(name: str, args: dict, request: str, convo: list[dict]) -> bool:
    """Whether this step of the AI must ask, because it may come from something it read.
    request: your own words. convo: the conversation the AI works from, this step's call included."""
    calls = {c["id"]: c["function"]["name"] for m in convo for c in m.get("tool_calls") or []}
    if not READS_OTHERS & set(calls.values()):
        return False
    words = _flat(request)
    if name == "open_web":
        read = "\n".join(json.loads(m["content"])["data"] for m in convo if m["role"] == "tool")
        return bool(args.get("url")) and not args.get("query") and _made_up_link(args["url"], words, read)
    if tools.risk_of(name, args) == "read":
        return False
    asked = name in SAID_AS and re.search(rf" (?:{SAID_AS[name]}) ", words)
    return not (asked and all(_said(v, words) for v in args.values()))
