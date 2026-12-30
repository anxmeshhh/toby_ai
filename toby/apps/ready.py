"""Ready-made recipes: proven ways to do one thing in an app, without the AI.

    "message Mom on WhatsApp that I'll be late"   → finds the chat, gives you 3 seconds to stop it, sends
    "play lofi on Spotify"                        → Spotify, playing exactly that song, or its search
    "open Spotify and play lofi"                  → the same
    "play Halo by Beyonce"                        → the same, if you have Spotify

They only match clear requests, with your own words as the message; the AI gets everything else,
and whatever a recipe couldn't finish. Each step goes through Permissions like any other.
"""

from __future__ import annotations

import re
from typing import Callable, NamedTuple

from .. import polite, recipes, tools
from . import APPS


class Ready(NamedTuple):
    app: str
    example: str
    asks: re.Pattern
    steps: Callable[[dict, dict], list | None]  # (the words found, settings) → [[tool, args]], or None: not this one
    done: str


_MESSENGER = "|".join(map(re.escape, APPS))
# one more job, or one more person: "hi and rahul hello", "I'm late and dad too", "I'm late and lock my pc". The AI sorts out what's for whom
_HELLO = r"(hi+|hello|hey|bye|the same|good (morning|night)|happy birthday)"
_MORE_JOBS = re.compile(r"\b(and|then) (then |also )?((open|close|play|pause|stop|mute|lock|shut|set|turn|send|msg|whatsapp|mail|message|e-?mail|remind|start|search|tell|text"
                        rf"|ask|call)\b|(my )?\w+ (too|as well|also)\W*$|(my )?\w+ (that|saying|i|i['’]m|i['’]ll)\b|(my )?\w+ {_HELLO}\b|{_HELLO} to\b)"
                        rf"|, ?(my )?\w+ {_HELLO}\W*$|\balso (to )?(my )?\w+\W*$|^{_HELLO} and (?!how\b)", re.I)


def _message(w: dict, cfg: dict) -> list | None:
    app = next(name for name in APPS if name.lower() == w["app"].lower())
    return None if _MORE_JOBS.search(w["text"]) else [
        ["message_contact", {"to": w["to"], "text": w["text"], "app": app}]]


_NOT_A_NAME = re.compile(r"^(?:me|myself|us|everyone|everybody|all|from|file|my|the)\b|\b(?:on|in|via|to|and|or|about|with)\b"
                         r"|\b(?:an?|the|my|some|say|saying|wishing|asking|telling)$", re.I)
_ELSEWHERE = re.compile(r"\b(?:on|in|via|by|over) (?:instagram|insta|messenger|facebook|slack|sms|e-?mail|gmail|outlook|snapchat|x)\W*$", re.I)
# "hi at 6 pm", "good morning in Hindi", "report.pdf": more than the words to send
_MORE_THAN_TEXT = re.compile(r"\b(?:(?:at|in|after) \d|in \w+\W*$|tomorrow|tonight|every|when|emoji|photo|picture|file|link)|\.[a-z]\w{1,4}\W*$", re.I)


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


# "play some music", "that song I like": no name to search for. A song may well be called "Shake It Off", so not UNSTABLE.
_NO_NAME = set("it this that these those them something anything another one more else again some any a the my good music song "
               "songs track tracks playlist album next previous last random now for me please".split())
_WHICH = re.compile(r"(?:something|anything|what(?:ever)? i|my(?!.* by )|(?:that|this|the|those|these|a|some) (?:songs?|tracks?|one"
                    r"|playlist|album|music|artist|same|other|first|second|third|last|latest|newest|new|next|current|previous))\b", re.I)
# not a song, another place, a second job, or a time: the AI's work, unless you said "on Spotify"
_NOT_JUST_A_SONG = re.compile(
    r"\b(?:youtube|you tube|yt|insta(?:gram)?|fb|facebook|netflix|prime|hotstar|vlc|apple music|soundcloud|jiosaavn|gaana|wynk|chrome|browser|tv|videos?|movies?|films?"
    r"|episodes?|season|trailer|podcasts?|games?|chess|files?|folder|with (?:me|you)|volume|louder|repeat|loop|shuffle"
    r"|and|then|also|when|until|every|if|tomorrow|tonight|(?:at|in|for|after) (?:\d|an? |half))\b|,|\.\w{3}\b", re.I)


# "me a song in spotify named X": the words around the name are no part of it
_NAMED = re.compile(r"^(?:(?:the )?(?:song|track) (?=[^\W\d])(?!named|called|titled|by)|(?:(?:me|us) )?(?:(?:a|an|the|this|that|one|some) )?(?:(?:song|track|music|tune) )?(?:(?:on|in|from) spotify )?"
                    r"(?:(?:that is|that's|which is) )?(?:named|called|titled|by the name(?: of)?|with the (?:name|title)(?: of)?)[: ]+(?=\S))", re.I)


def _song(w: dict, cfg: dict) -> list | None:
    what = _NAMED.sub("", w["what"], count=1).strip(" \"“”")
    if what == w["what"] and re.match(r"(?:me|us) ", what, re.I):  # "play me starboy", or the song "Me Too"? The AI knows
        return None
    if set(re.findall(r"[\w']+", what.lower())) <= _NO_NAME or _WHICH.match(what) or _MORE_JOBS.search(what):
        return None
    if re.match("play|change", w.get("verb", ""), re.I) and tools.find_app("spotify", 85):
        return [["play_song", {"song": what}]]
    return [["compose", {"target": "spotify", "subject": what}]]


def _any_song(w: dict, cfg: dict) -> list | None:
    """You didn't say where: only if you have Spotify, and it isn't the name of a game or another app."""
    if _NOT_JUST_A_SONG.search(w["what"]) or not tools.find_app("spotify", 85) or tools.find_app(w["what"], 85):
        return None
    return _song(w, cfg)


def _song_there(w: dict, cfg: dict) -> list | None:
    """"open Spotify and play X": what comes after X can be one more job, or a time."""
    return None if _NOT_JUST_A_SONG.search(w["what"]) else _song(w, cfg)


def _asks(pattern: str) -> re.Pattern:
    return re.compile(pattern, re.I | re.S)


_TO = rf"(?P<to>[^:\n\"“]{{1,60}}?)(?: (?:on|in|via) (?P<app2>{_MESSENGER}))?"
_WRITE = rf"(?:(?:open|go to) (?P<app1>{_MESSENGER})(?:,| and| then)* )?(?:message|text|whatsapp|send (?:a )?(?:message|text) to) {_TO}"
_LAST = rf"(?: (?:on|in|via) (?P<app3>{_MESSENGER}))?"
_WORDS = (r"(?P<text>[\"“][^\"”]+[\"”]|(?:hi+|hello|hey|good (?:morning|afternoon|evening|night)|thanks|thank you|sorry|bye"
          r"|happy birthday|congrats|congratulations|i|i['’](?:m|ll|ve|d))\b.*?)")
_PLAY = r"(?P<verb>play|change the (?:song|track|music) to)"
_IN_SPOTIFY = "Here's {what} in Spotify. Press play on the one you want."
READY = [
    *(Ready(name, f"message Mom on {name} that I'll be late",
            _asks(rf"(?:message|text|tell) (?P<to>[^:\n]{{1,60}}?) (?:on|in) (?P<app>{re.escape(name)})(?: that| saying|:) "
                  r"(?P<text>.+)"), _message, "") for name in APPS),
    Ready("", "", _asks(rf"(?:open|go to) (?P<app>{_MESSENGER})(?:,| and| then)+ (?:go to|find|search for) (?P<to>[^:\n]{{1,60}}?),?"
                        r"(?: and| then)+ (?:type|say) (?P<text>.+)"), _message, ""),
    Ready("", "", _asks(rf"{_WRITE}(?: that| saying|:) (?P<text>.+?){_LAST}"), _message_someone, ""),
    Ready("", "", _asks(rf"{_WRITE} {_WORDS}{_LAST}"), _message_guessed, ""),
    Ready("", "", _asks(rf"(?:send|say) {_WORDS} to {_TO}"), _message_guessed, ""),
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
    Ready("", "", _asks(rf"(?:open|go to) spotify(?:,| and| then)* (?:{_PLAY}|find|search for) (?P<what>.+?)"
                        r"(?: (?:on|in) spotify)?[.!?]*"), _song_there, _IN_SPOTIFY),
    Ready("", "", _asks(rf"{_PLAY} (?P<what>.+)"), _any_song, _IN_SPOTIFY),
    Ready("VS Code", "open toby ai in VS Code",
          _asks(r"open (?:the |my )?(?P<what>.+?)(?: project| folder| repo)? in (?:vs ?code|visual studio code)"),
          lambda w, cfg: [["vscode_open", {"target": w["what"]}]], "Opening {what} in VS Code."),
]


def find(text: str, cfg: dict) -> dict | None:
    """The steps for this request and what to say when they worked, or None for the AI."""
    whole, short = polite.front(text), polite.bare(text)
    for ready in READY:  # "pls" at the end can be part of a message, but not of a song's name
        m = ready.asks.fullmatch(whole if {"text", "body"} & set(ready.asks.groupindex) else short)
        if not m:
            continue
        words = {k: v.strip(" ,") if k == "text" else v.strip(" ,\"“”") for k, v in m.groupdict().items() if v}
        about = [words.get("to", ""), words.get("what", "").rstrip(".!?")]
        # "play it", "my project": only the AI can find out which
        vague = ready.steps not in (_song, _song_there, _any_song) and recipes.UNSTABLE.search(" ".join(about).lower())
        if vague or about[1].lower() in ("project", "folder", "file", "sheet"):
            return None
        if "what" in words:
            words["what"] = about[1].strip(" \"“”")
        steps = ready.steps(words, cfg)
        own_words = steps and steps[0][0] == "play_song"  # it says what is really playing
        return steps and {"steps": steps, "done": "" if own_words else ready.done.format(**words)}
    return None
