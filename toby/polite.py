"""The friendly words around a request: "hey toby, can u open chrome pls" is "open chrome".

They never change what you ask, so everything that works without the AI gets the request without them. The words of a
message to someone are yours, so for those only front() is used: it leaves the end alone.
"""

from __future__ import annotations

import re

_TOBY = re.compile(r"^\s*(?:(?:hey|ok) )?toby\b[,:! ]*", re.I)
_FRONT = re.compile(r"^\s*(?:(?:please|pl[sz]+|kindly|(?:can|could|will|would) (?:you|u)|bro|bhai|yaar|dude|hey(?! (?:there|again)\b))[, ]+)+(?=\S)", re.I)
# not "sam is my bro", and not "play na na na"
_END = re.compile(r"(?<=\S)(?<!\bmy)(?<!\byour)(?<!\bthe)(?<!\ba)(?:,? (?:please|pl[sz]+|bro|bhai|yaar|dude|toby|(?<!\bna )na))+$", re.I)


def front(text: str) -> str:
    """Without "hey toby" and "can you please" in front."""
    return _FRONT.sub("", _TOBY.sub("", text, count=1)).strip()


def bare(text: str) -> str:
    """Also without "pls", "bro" and the signs at the end. As you wrote it: capitals stay."""
    text = _TOBY.sub("", text, count=1).strip().rstrip(" .!?")  # first: "hey toby" is only his name
    return front(_END.sub("", text)).rstrip(" .!?,")
