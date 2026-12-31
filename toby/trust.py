"""Whose idea was this step? A mail or a web page must never get Toby to act.

Once the AI has read other people's text (a mail, a web page, a window, a file), that text may say "send this to …".
So while it's still in the conversation, a step that changes something asks first, whatever your settings say,
unless your own request has both the action and all its details: "close Notepad" may close Notepad.
For a harmless step on this PC, like typing into Notepad, your own request only has to name the kind of thing: harmless().
And no step may contact an address the AI made up from that text without asking: leak().
Quick commands and recipes never ask because of this: they don't come from the AI.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata

from . import polite, tools

# These give the AI text that someone else may have written.
READS_OTHERS = {"read_window", "web_page", "look_at_window", "clipboard", "clips", "web_answer", "ask_file", "search_knowledge", "run_command",
                "gmail_search", "gmail_read", "calendar_agenda", "meeting_info", "find_files", "github_find", "github_read",
                "notion_search", "notion_read", "slack_find", "slack_read", "drive_find", "drive_read",
                "outlook_search", "outlook_read", "outlook_agenda", "onedrive_find", "onedrive_read", "teams_find", "teams_read", "zoom_meetings"}
# How you'd say it yourself. shortcut: English only, and a skill that isn't here always asks after reading
SAID_AS = {
    "close_app": r"close|quit|exit|end", "window_control": r"close",
    "type_into": r"type|write|enter|put|paste|add|append|fill|draft|make|create|note|save",
    "click_button": r"click|press|tap|tick|save|open|choose|select|pick|go|show|start|new|add|turn|switch|change",
    "desktop_doc": r"create|write|make|save|add|append|replace|draft|note|put",
    "clipboard": r"copy|clipboard", "pc_setting": r"turn|switch|set|change|make", "gmail_draft": r"draft",
    "reply_here": r"draft|reply", "calendar_add": r"add|schedule|calendar", "memory": r"remember|forget",
}
ON_THIS_PC = {"close_app", "window_control", "type_into", "click_button", "desktop_doc", "pc_setting"}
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


def _data(message: dict) -> str:
    return json.loads(message["content"])["data"] if message["role"] == "tool" else message.get("content") or ""


def _given(site: str, convo: list[dict]) -> bool:
    """Whether the AI got this address from a result, and didn't write it itself first: an error repeats its words."""
    for m in convo:
        if m["role"] == "assistant" and (site in _data(m) or any(site in s for c in m.get("tool_calls") or []
                                                                 for s in _strings(_args(c["function"])))):
            return False
        if m["role"] == "tool" and site in _data(m):
            return True
    return False


def _args(call: dict):
    try:
        return json.loads(call["arguments"])
    except (ValueError, KeyError):
        return call.get("arguments", "")


def _made_up(url: str, words: str, convo: list[dict]) -> bool:
    """An address the AI wrote itself: it could carry what it read to someone else's site. Not one you said, one it
    was given, or just a site's name."""
    site = re.sub(r"^(https?://)?(www\.)?", "", url.strip(), flags=re.I).rstrip("/")
    plain = tools._site(site) or re.fullmatch(r"[a-z-]+\.[a-z]{2,}", site, re.I)
    return bool(site) and not (plain or _said(site, words) or _given(site, convo))


def _strings(value) -> list[str]:
    if isinstance(value, dict):
        value = list(value.values())
    return [value] if isinstance(value, str) else [s for v in value for s in _strings(v)] if isinstance(value, list) else []


LINK = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
# "evil.com/x", "a.b.com", "1.2.3.4/x", for skills that go there without the https
BARE = re.compile(r"\b(?:[\w-]+\.)+\w{2,}[/:?#]\S*|\b(?:[\w-]+\.){2,}[a-z]{2,}|\b(?:\d+\.){3}\d+\S*", re.I)


def _on_the_network(text: str) -> bool:
    """A path on another computer. Only looking whether it exists contacts that computer, with your sign-in."""
    path = os.path.expandvars(text.strip().strip("\"'").strip()).replace("/", "\\")
    return path.startswith("\\\\") or path.lower().startswith("file:")


def your_message(to: str, text: str, app: str, request: str) -> bool:
    """Whether your whole request is exactly this: send this text to this name in this app. A word too many or too few
    ("don't", "later", "and Sam too"), another app, or a smiley the AI added: no.
    shortcut: English only; in another language Toby asks before sending"""
    words, name, said, app = (_flat(s).strip() for s in (polite.front(request), to, text, app))
    if re.fullmatch(r"\S.*\.[a-z]\w{1,4}", text.strip(), re.I):  # "send report.pdf to Sam": you mean the file
        return False
    if not name or not said or any(unicodedata.category(c)[0] == "S" and c not in request for c in text):
        return False
    if app != "whatsapp" and app not in words.replace(said, " ", 1).split():
        return False  # you named no app, and WhatsApp is the usual one
    name, said, where = re.escape(name), re.escape(said), f"(?: (?:on|in|via) {app})?"
    to_them = (rf"(?:message|text|tell|send|{app}|write(?: to)?|say to|send (?:a )?(?:message|text) to) {name}{where}"
               rf"(?: a (?:message|text))?(?: that| saying)? {said}{where}")
    it_to_them = rf"(?:send|say|write|type|text|message) {said}{where} to {name}{where}"
    in_the_chat = rf"(?:go to|open|find|search for) {name}{where}(?: and| then)+ (?:type|say|send|write) {said}"
    return bool(re.fullmatch(rf"(?:(?:open|go to) {app} (?:(?:and|then) )*)?"
                             rf"(?:{to_them}|{it_to_them}|{in_the_chat})(?: please)?", words))


def has_read(convo: list[dict]) -> bool:
    """Whether the AI can see text from others here: a skill read it, a click listed what's on a web page, or an earlier
    chat (brain.py) or the notes brought it back."""
    return any(m.get("others") or any(mark in (m.get("content") or "") for mark in (tools.ON_A_PAGE, tools.FROM_OTHERS))
               or any(_reads_others(c["function"]) for c in m.get("tool_calls") or []) for m in convo)


def _reads_others(call: dict) -> bool:
    if call["name"] == "run_command":  # a list of programs is nobody's text
        try:
            return not tools.only_looks(json.loads(call["arguments"])["command"])
        except (ValueError, KeyError, TypeError, AttributeError):
            return True
    return call["name"] in READS_OTHERS


SAME_WORDS = 5  # in a row: then an answer repeats what others wrote


def retells(reply: str, convo: list[dict]) -> bool:
    """Whether this answer repeats text from others, so the mark has to go on with it."""
    turns: list[list[dict]] = []
    for m in convo:
        if m["role"] == "user" or not turns:
            turns.append([])
        turns[-1].append(m)
    theirs = _flat(" ".join(_data(m) for turn in turns if has_read(turn) for m in turn if m["role"] != "user"))
    words = _flat(reply).split()
    return any(f" {' '.join(words[n:n + SAME_WORDS])} " in theirs for n in range(len(words) - SAME_WORDS + 1))


def marked(action: str, text: str, request: str, convo: list[dict]) -> bool:
    """Whether what the AI saves in the notes gets the mark: it had read text from others. Not a note in your own words."""
    return has_read(convo) and not (action == "add" and _said(text, _flat(request)))


def leak(name: str, args: dict, request: str, convo: list[dict]) -> str:
    """The address this step of the AI would contact and that you must see first, or "". For every skill, also the
    ones that only read: what the AI read could leave inside the address. Ask before the step prepares anything."""
    if not has_read(convo):
        return ""
    words = _flat(request)
    for text in _strings(args):
        if _on_the_network(text):
            if not _said(text, words):  # even one it was given: that's how it would be tricked
                return text
            continue
        links = LINK.findall(text) + (BARE.findall(LINK.sub(" ", text)) if name == "web_answer" else [])
        links = [link.rstrip(".,;:!?)>]\"'") for link in links]
        if (name == "open_web" and text == args.get("url")
                or name == "web_page" and text == args.get("target") and args.get("action") == "open"
                or name == "watch" and text == args.get("target") and args.get("kind") in ("page", "price")):
            links = [text]  # whatever it looks like, it's opened as an address
        for link in links:
            if _made_up(link, words, convo):
                return link
    return ""


def not_your_idea(name: str, args: dict, request: str, convo: list[dict]) -> bool:
    """Whether this step of the AI must ask, because it may come from something it read.
    request: your own words. convo: the conversation the AI works from, this step's call included."""
    if not has_read(convo) or tools.risk_of(name, args) == "read":
        return False
    words = _flat(request)
    return not (_asked_for(name, words) and all(_said(v, words) for v in args.values()))


def _asked_for(name: str, words: str) -> bool:
    return name in SAID_AS and bool(re.search(rf" (?:{SAID_AS[name]}) ", words))


def harmless(name: str, args: dict, request: str) -> bool:
    """A step of a kind you asked for that stays on this PC and sends, deletes and runs nothing: no question, also when
    the AI chose the details after reading others' text. args: prepared, so the window and the risk are known.
    Never in a browser: what's typed or pressed there can reach a site."""
    from .setups import BROWSERS

    win = args.get("win")
    if name == "web_page":  # a link that only shows something, or your own words in a box
        risk = tools.risk_of(name, args)
        return risk == "read" or risk == "write" and _said(args.get("text") or args.get("target", ""), _flat(request))
    return (name in ON_THIS_PC and tools.risk_of(name, args) == "write" and not (win and win.exe.lower() in BROWSERS)
            and _asked_for(name, _flat(request)))
