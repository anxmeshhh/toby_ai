"""Ready-made recipes: proven ways to do one thing in an app, without the AI.

    "message Mom on WhatsApp that I'll be late"   → finds the chat, asks you, sends
    "play lofi on Spotify"                        → Spotify, searching for lofi

They only match clear requests, with your own words as the message; the AI gets everything else,
and whatever a recipe couldn't finish. Each step goes through Permissions like any other.
"""

from __future__ import annotations

import re
from typing import Callable, NamedTuple

from .. import recipes, tools
from . import APPS


class Ready(NamedTuple):
    app: str
    example: str
    asks: re.Pattern
    steps: Callable[[dict, dict], list | None]  # (the words found, settings) → [[tool, args]], or None: not this one
    done: str


_MESSENGER = "|".join(map(re.escape, APPS))
_MORE_JOBS = re.compile(r"\b(and|then) (then |also )?(open|close|play|set|turn|message|email|remind|start|search)\b", re.I)


def _message(w: dict, cfg: dict) -> list | None:
    app = next(name for name in APPS if name.lower() == w["app"].lower())
    return None if _MORE_JOBS.search(w["text"]) else [
        ["message_contact", {"to": w["to"], "text": w["text"], "app": app}]]


_NOT_A_NAME = re.compile(r"^(?:me|myself|us|everyone|everybody|all|from|file|my|the)\b|\b(?:on|in|via|to|and|or|about|with)\b"
                         r"|\b(?:an?|the|my|some|say|saying|wishing|asking|telling)$", re.I)
_ELSEWHERE = re.compile(r"\b(?:on|in|via|by|over) (?:instagram|insta|messenger|facebook|slack|sms|e-?mail|gmail|outlook|snapchat|x)\W*$", re.I)
# "hi at 6 pm", "good morning in Hindi": more than the words to send
_MORE_THAN_TEXT = re.compile(r"\b(?:(?:at|in|after) \d|in \w+\W*$|tomorrow|tonight|every|when|emoji|photo|picture|file|link)", re.I)


def _message_someone(w: dict, cfg: dict) -> list | None:
    """The app may be named anywhere, or not at all: then WhatsApp, if you have it."""
    named = w.get("app1") or w.get("app2") or w.get("app3")
    if _NOT_A_NAME.search(w["to"]) or _ELSEWHERE.search(w["text"]) or not (named or tools.find_app("WhatsApp", 85)):
        return None
    w["app"] = next(name for name in APPS if name.lower() == (named or "WhatsApp").lower())
    return _message(w, cfg)


def _message_guessed(w: dict, cfg: dict) -> list | None:
    """No "that" or ":" between the name and the text: only with quotes, or words a message starts with."""
    quoted = re.fullmatch(r"[\"“](.+)[\"”]", w["text"])
    if not quoted and _MORE_THAN_TEXT.search(w["text"]):
        return None
    w["text"] = quoted[1] if quoted else w["text"]
    return _message_someone(w, cfg)


def _workbook(w: dict, cfg: dict) -> list | None:
    if tools.permission("find_files", cfg) != "auto":
        return None
    found = [f for f in tools.find_files(w["what"]).splitlines() if f.lower().endswith((".xlsx", ".xlsm", ".xls", ".csv"))]
    return [["open_path", {"path": found[0]}]] if len(found) == 1 else None  # several: the AI asks which


def _asks(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.S)


_SENT = "Sent to {to} in {app}."
_TO = rf"(?P<to>[^:\n\"“]{{1,60}}?)(?: (?:on|in|via) (?P<app2>{_MESSENGER}))?"
_WRITE = rf"(?:open (?P<app1>{_MESSENGER})(?:,| and| then)* )?(?:message|text|whatsapp|send (?:a )?(?:message|text) to) {_TO}"
_LAST = rf"(?: (?:on|in|via) (?P<app3>{_MESSENGER}))?"
_WORDS = (r"(?P<text>[\"“][^\"”]+[\"”]|(?:hi+|hello|hey|good (?:morning|afternoon|evening|night)|thanks|thank you|sorry|bye"
          r"|happy birthday|congrats|congratulations|i|i['’](?:m|ll|ve|d))\b.*?)")
READY = [
    *(Ready(name, f"message Mom on {name} that I'll be late",
            _asks(rf"(?:message|text|tell) (?P<to>[^:\n]{{1,60}}?) (?:on|in) (?P<app>{re.escape(name)})(?: that| saying|:) "
                  r"(?P<text>.+)"), _message, _SENT) for name in APPS),
    Ready("", "", _asks(rf"open (?P<app>{_MESSENGER})(?:,| and| then)+ (?:go to|find|search for) (?P<to>[^:\n]{{1,60}}?),?"
                        r"(?: and| then)+ (?:type|say) (?P<text>.+)"), _message, _SENT),
    Ready("", "", _asks(rf"{_WRITE}(?: that| saying|:) (?P<text>.+?){_LAST}"), _message_someone, _SENT),
    Ready("", "", _asks(rf"{_WRITE} {_WORDS}{_LAST}"), _message_guessed, _SENT),
    Ready("", "", _asks(rf"(?:send|say) {_WORDS} to {_TO}"), _message_guessed, _SENT),
    Ready("Outlook", "email sam@example.com in Outlook about lunch",
          _asks(r"(?:e-?mail|write to) (?P<to>\S+@\S+) (?:in|on|with|from) outlook about (?P<subject>.+?)"
                r"(?:,? saying (?P<body>.+))?"),
          lambda w, cfg: [["compose", {"target": "outlook", **{k: v for k, v in w.items() if v}}]],
          "It's filled in, in Outlook. Press Send when it's right."),
    Ready("Excel", "open budget in Excel",
          _asks(r"open (?:the |my )?(?P<what>.+?)(?: file| sheet| spreadsheet| workbook)? in excel"), _workbook,
          "Opening {what}."),
    Ready("Spotify", "play lofi on Spotify", _asks(r"(?:play|find|search for) (?P<what>.+) (?:on|in) spotify"),
          lambda w, cfg: [["compose", {"target": "spotify", "subject": w["what"]}]],
          "Here's {what} in Spotify. Press play on the one you want."),
    Ready("VS Code", "open toby ai in VS Code",
          _asks(r"open (?:the |my )?(?P<what>.+?)(?: project| folder| repo)? in (?:vs ?code|visual studio code)"),
          lambda w, cfg: [["vscode_open", {"target": w["what"]}]], "Opening {what} in VS Code."),
]


def find(text: str, cfg: dict) -> dict | None:
    """The steps for this request and what to say when they worked, or None for the AI."""
    text = re.sub(r"^\s*((hey |ok )?toby\b[, ]*)?((please|can you|could you) )*", "", text, flags=re.I).strip()
    for ready in READY:
        m = ready.asks.fullmatch(text)
        if not m:
            continue
        words = {k: v.strip(" ,") for k, v in m.groupdict().items() if v}
        about = [words.get("to", ""), words.get("what", "").rstrip(".!?")]
        # "play it", "my project": only the AI can find out which
        if recipes.UNSTABLE.search(" ".join(about).lower()) or about[1].lower() in ("project", "folder", "file", "sheet"):
            return None
        if "what" in words:
            words["what"] = about[1]
        steps = ready.steps(words, cfg)
        return steps and {"steps": steps, "done": ready.done.format(**words)}
    return None
