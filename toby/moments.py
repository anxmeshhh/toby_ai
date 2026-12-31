"""When Toby is quiet, and when you say so yourself. What you say always wins over what he sees.

    in a call or a meeting                    nothing aloud. What you asked for comes after it; timers and reminders show at once
    in a full-screen game or film             the same, but timers and answers to what you SAID are heard: you can't see the screen
    "don't disturb me for an hour"            the same as a call, until then (also "until 5", "I'm in a meeting")
    "you can talk again"                      he talks for the rest of the day, also in a call or a game

buddy.py holds the messages back, the bar's speak() asks silent(). Focus, work mode, screen sharing and private mode have
rules of their own, and those stay.
"""

from __future__ import annotations

import datetime as dt
import re
import time

from . import chat, tasks, winapi, wrap

HOUR = 60  # minutes, when you don't say how long
LONGEST = 24 * 60
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "half an": 0.5, "half a": 0.5}
QUIET = re.compile(r"(?:(?:please )?(?:do ?n[o']?t|do not) disturb(?: me)?|(?:please )?(?:leave me alone|be quiet|stay quiet|no talking|don'?t talk)"
                   r"(?= (?:for|until|till) )|i'?m (?:in|going into|joining) (?:a|the|my) (?:meeting|call|class|lecture|exam))"
                   r"(?: (?:for (?P<n>half an?|an?|one|two|three|\d{1,3}) ?(?P<unit>minutes?|mins?|hours?|hrs?|h|m)|(?:until|till) (?P<at>.+?)))?(?: please)?")
TALK = re.compile(r"(?:you can|you may) (?:talk|speak)(?: (?:again|now|to me))*|(?:turn off|end|stop) do not disturb|do not disturb off"
                  r"|(?:i'?m (?:out of|done with)|(?:the|my) (?:meeting|call|class|lecture|exam) is over)(?: (?:the|my) (?:meeting|call|class|lecture|exam))?")


def by_hand(cfg: dict) -> str:
    """"quiet" or "talk" while what you said counts, else ""."""
    what, until = cfg.get("quiet_by_hand") or ("", 0)
    return what if until > time.time() else ""


def in_call(cfg: dict) -> bool:
    """Another app has the microphone open, or your calendar has a meeting now."""
    return bool(cfg.get("quiet_in_calls", True)) and (winapi.mic_in_use() or chat.in_meeting())


def why(cfg: dict) -> str:
    """"you", "call", "full" or "": why he keeps quiet now."""
    said = by_hand(cfg)
    if said:
        return "you" if said == "quiet" else ""
    if in_call(cfg):
        return "call"
    front = winapi.front_window()
    return "full" if front and front.full_screen else ""


def silent(cfg: dict, called: bool = False) -> bool:
    """Whether this stays on the screen. called: you wait for it with your ears: a timer, or an answer to what you said aloud."""
    reason = why(cfg)
    return bool(reason) and not (called and reason == "full")


def _until(m: re.Match) -> float | None:
    """When that is over; None if the time can't be read."""
    now = dt.datetime.now()
    if not m["at"]:
        minutes = (_WORDS.get(m["n"]) or float(m["n"])) * (60 if m["unit"][0] == "h" else 1) if m["n"] else HOUR
        return (now + dt.timedelta(minutes=minutes)).timestamp() if 0 < minutes <= LONGEST else None
    clock = wrap.clock(m["at"], evening=1)
    if not clock:
        return None
    end = dt.datetime.combine(now.date(), dt.time.fromisoformat(clock))
    either = end.hour <= 12 and not re.search(r"[ap]\.?m|^0", m["at"])  # "until 5": the next 5 o'clock that comes
    while end <= now:
        end += dt.timedelta(hours=12 if either else 24)
    return end.timestamp()


def understand(t: str, cfg: dict) -> str | None:
    """What to say, after changing cfg (the caller saves it); None if it isn't about this. t: normalized."""
    t = t.replace("’", "'")
    if TALK.fullmatch(t):
        if tasks.from_afar():
            return "You can only end that at the PC."
        midnight = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time())
        cfg["quiet_by_hand"] = ["talk", midnight.timestamp()]
        return "Okay, I'll talk again."
    m = QUIET.fullmatch(t)
    if not m:
        return None
    until = _until(m)
    if until is None:
        return "Until when? Say it like \"don't disturb me until 5\"."
    if tasks.from_afar() and by_hand(cfg) == "quiet":  # from your phone only longer: he may get quieter, never louder
        until = max(until, cfg["quiet_by_hand"][1])
    cfg["quiet_by_hand"] = ["quiet", until]
    clock = f"{dt.datetime.fromtimestamp(until):%I:%M %p}".lstrip("0")
    return f"Okay, I'm quiet until {clock}. Timers and reminders still show, without a sound. \"You can talk again\" ends it."
