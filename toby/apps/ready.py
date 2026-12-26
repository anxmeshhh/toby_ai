"""Ready-made recipes: proven ways to do one thing in an app, without the AI.

    "message Mom on WhatsApp that I'll be late"   → finds the chat, asks you, sends
    "play lofi on Spotify"                        → Spotify, searching for lofi
    "play Halo by Beyonce"                        → the same, if you have Spotify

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


def _workbook(w: dict, cfg: dict) -> list | None:
    if tools.permission("find_files", cfg) != "auto":
        return None
    found = [f for f in tools.find_files(w["what"]).splitlines() if f.lower().endswith((".xlsx", ".xlsm", ".xls", ".csv"))]
    return [["open_path", {"path": found[0]}]] if len(found) == 1 else None  # several: the AI asks which


# "play some music", "that song I like": no name to search for. A song may well be called "Shake It Off", so not UNSTABLE.
_NO_NAME = set("it this that these those them something anything another one more else again some any a the my good music song "
               "songs track tracks playlist album next previous last random now for me please".split())
_WHICH = re.compile(r"(?:something|anything|what(?:ever)? i|my(?!.* by )|(?:that|this|the|those|these|a|some) (?:songs?|tracks?|one"
                    r"|playlist|album|music|artist|same|other|first|second|third|last|latest|newest|new|next|current|previous))\b", re.I)
# not a song, another place, a second job, or a time: the AI's work, unless you said "on Spotify"
_NOT_JUST_A_SONG = re.compile(
    r"\b(?:youtube|netflix|prime|hotstar|vlc|apple music|soundcloud|jiosaavn|gaana|wynk|chrome|browser|tv|videos?|movies?|films?"
    r"|episodes?|season|trailer|podcasts?|games?|chess|files?|folder|with (?:me|you)|volume|louder|repeat|loop|shuffle"
    r"|and|then|also|when|until|every|if|tomorrow|tonight|(?:at|in|for|after) (?:\d|an? |half))\b|,|\.\w{3}\b", re.I)


def _song(w: dict, cfg: dict) -> list | None:
    what = w["what"]
    if set(re.findall(r"[\w']+", what.lower())) <= _NO_NAME or _WHICH.match(what) or _MORE_JOBS.search(what):
        return None
    return [["compose", {"target": "spotify", "subject": what}]]


def _any_song(w: dict, cfg: dict) -> list | None:
    """You didn't say where: only if you have Spotify, and it isn't the name of a game or another app."""
    if _NOT_JUST_A_SONG.search(w["what"]) or not tools.find_app("spotify", 85) or tools.find_app(w["what"], 85):
        return None
    return _song(w, cfg)


def _asks(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.S)


_SENT = "Sent to {to} in {app}."
_PLAY = r"(?:play|change the (?:song|track|music) to)"
_IN_SPOTIFY = "Here's {what} in Spotify. Press play on the one you want."
READY = [
    *(Ready(name, f"message Mom on {name} that I'll be late",
            _asks(rf"(?:message|text|tell) (?P<to>[^:\n]{{1,60}}?) (?:on|in) (?P<app>{re.escape(name)})(?: that| saying|:) "
                  r"(?P<text>.+)"), _message, _SENT) for name in APPS),
    Ready("", "", _asks(rf"open (?P<app>{_MESSENGER})(?:,| and| then)+ (?:go to|find|search for) (?P<to>[^:\n]{{1,60}}?),?"
                        r"(?: and| then)+ (?:type|say) (?P<text>.+)"), _message, _SENT),
    Ready("Outlook", "email sam@example.com in Outlook about lunch",
          _asks(r"(?:e-?mail|write to) (?P<to>\S+@\S+) (?:in|on|with|from) outlook about (?P<subject>.+?)"
                r"(?:,? saying (?P<body>.+))?"),
          lambda w, cfg: [["compose", {"target": "outlook", **{k: v for k, v in w.items() if v}}]],
          "It's filled in, in Outlook. Press Send when it's right."),
    Ready("Excel", "open budget in Excel",
          _asks(r"open (?:the |my )?(?P<what>.+?)(?: file| sheet| spreadsheet| workbook)? in excel"), _workbook,
          "Opening {what}."),
    Ready("Spotify", "play lofi on Spotify", _asks(rf"(?:{_PLAY}|find|search for) (?P<what>.+) (?:on|in) spotify"),
          _song, _IN_SPOTIFY),
    Ready("", "", _asks(rf"{_PLAY} (?P<what>.+)"), _any_song, _IN_SPOTIFY),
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
        words = {k: v.strip(" ,") if k == "text" else v.strip(" ,\"“”") for k, v in m.groupdict().items() if v}
        about = [words.get("to", ""), words.get("what", "").rstrip(".!?")]
        # "play it", "my project": only the AI can find out which
        vague = ready.steps not in (_song, _any_song) and recipes.UNSTABLE.search(" ".join(about).lower())
        if vague or about[1].lower() in ("project", "folder", "file", "sheet"):
            return None
        if "what" in words:
            words["what"] = about[1].strip(" \"“”")
        steps = ready.steps(words, cfg)
        return steps and {"steps": steps, "done": ready.done.format(**words)}
    return None
