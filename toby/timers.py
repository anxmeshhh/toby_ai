"""Timers by words, without the AI.

    "cancel the tea timer", "stop all timers"                     → gone (undo brings it back)
    "add 5 minutes", "make it 15 minutes", "take 2 minutes off"   → it rings later or sooner
    "how long is left", "what timers are running"                 → what is left
    "snooze", "snooze the tea timer for 5 minutes"                → what just went off comes again
    "remind me in 3 days to pay the rent"                         → a new one

Words that don't name a timer ("add 5 minutes") only count while one is running. The work itself is tools.set_timer.
"""

from __future__ import annotations

import re

from . import chat, tools
from .limits import N, _number

UNIT = r"(?P<unit>sec(?:ond)?|min(?:ute)?|h(?:ou)?r|day|week)s?"
MINUTES = {"s": 1 / 60, "m": 1, "h": 60, "d": 24 * 60, "w": 7 * 24 * 60}
AMOUNT = N.replace("(", "(?P<n>", 1)
KIND = r"(?P<kind>timer|reminder|alarm|countdown)s?"
ONE = rf"(?:the |my |that |this |a )*(?:(?P<all>all|both|every)(?: of)? (?:the |my )*)?(?:(?P<a>.+?) )??{KIND}(?: (?:for|to|about|called) (?P<b>.+?))??"
IT = rf"(?:it|that|{ONE})"
WORDS = [(action, re.compile(pattern)) for action, pattern in (
    ("add", rf"add (?:another )?{AMOUNT} ?(?:more )?{UNIT}(?: more)?(?: (?:to|on) {IT})?"),
    ("add", rf"(?:give (?:me|it) )?(?:another {AMOUNT} ?{UNIT})(?: (?:to|on|for) {IT})?"),
    ("add", rf"(?:give (?:me|it) )?{AMOUNT} more {UNIT}(?: (?:to|on|for) {IT})?"),
    ("add", rf"(?:extend|increase) {IT} by {AMOUNT} ?{UNIT}"),
    ("less", rf"(?:take|cut|remove) {AMOUNT} ?{UNIT} (?:off|from)(?: {IT})?"),
    ("less", rf"(?:shorten|reduce) {IT} by {AMOUNT} ?{UNIT}"),
    ("change", rf"(?:make|change) {IT} (?:to |for )?{AMOUNT} ?{UNIT}"),
    ("snooze", rf"snooze(?: {IT})?(?: (?:for |by )?{AMOUNT} ?(?:more )?{UNIT})?"),
    ("snooze", rf"remind me (?:about (?:it|that) )?again in {AMOUNT} ?{UNIT}"),
    ("cancel", rf"(?:cancel|stop|end|delete|remove|clear|kill|(?:turn|switch) off) {ONE}"),
    ("list", rf"(?:how (?:long|much time|many minutes)(?: is| do i have)?|(?:what|how much) time(?: is)?|time)(?: still)? (?:left|remaining)(?: (?:on|for|in) {IT})?"),
    ("list", rf"(?:(?:what|which|how many|show(?: me)?|list|check|do i have|are there|is there|any|all|my|the|a) )+{KIND}"
             r"(?: (?:are|is|do i have|i have|there|running|active|set|on|left|now|right now))*"),
)]
REMIND = re.compile(rf"remind me (?:(?:to|about) (?P<a>.+?) )?in {AMOUNT} ?{UNIT}(?: from now)?(?: (?:to|about) (?P<b>.+))?")
ANOTHER_TIME = re.compile(r"\b(?:at \w+|every|each|tomorrow|tonight|and|then|also)\b|,")  # more than "in 10 minutes": the AI sorts it out


def understand(t: str) -> dict | None:
    """The set_timer arguments for a request (normalized text), or None if it's about something else."""
    m = REMIND.fullmatch(t)
    if m:
        what = m["a"] or m["b"]
        if not what or m["a"] and m["b"] or ANOTHER_TIME.search(t):
            return None
        return {"action": "set", "minutes": _minutes(m), "label": what}
    action, m = next(((action, m) for action, pattern in WORDS if (m := pattern.fullmatch(t))), ("", None))
    if not m:
        return None
    said = m.groupdict()
    which = " ".join(w for w in ("all" if said.get("all") else "", said.get("a") or said.get("b"),
                                 "reminder" if said.get("kind") == "reminder" else "") if w)
    if re.search(r"\b(?:and|then|also)\b|,", which):
        return None
    if action == "snooze":
        if not tools.which_timers(which, rang=True):
            return None
    elif said.get("kind") != "timer":  # "it", or a reminder that may be one of your automations: only if there is one here
        if not tools.which_timers(which, later="reminder" in which) or not said.get("kind") and chat.talking():
            return None
    args = {"action": "add" if action == "less" else action, "label": which}
    return {**args, "minutes": _minutes(m) * (-1 if action == "less" else 1)} if said.get("n") else args


def _minutes(m: re.Match) -> float:
    return _number(m["n"]) * MINUTES[m["unit"][0]]
