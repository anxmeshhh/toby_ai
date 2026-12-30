"""Screen shield: while others can see your screen, or you're private, Toby covers its dashboard and says nothing aloud.

    shield.on(cfg)        cover private things on the HUD right now?
    shield.silent(cfg)    keep quiet right now? (also after "Show anyway": others may still hear you)
    shield.why(cfg)       the reason: "private" (private.py), "presenting" (your own switch) or "sharing"; "" for none
    shield.show_anyway()  you want to look; lasts until this reason is over, or another one comes

By itself it only knows about sharing that buddy.sharing_screen() can see: Google Meet and others in Chrome, Edge
and Brave, Teams, and probably Zoom, with English windows. It can't see Discord, a single window shared
from Firefox, a projector or a camera: the Presenting switch is for those. It can be about a second late. What you ask
for in the small bar yourself still shows there. Call it on the window's thread only.
"""

from __future__ import annotations

import logging
import re
import time

from . import buddy, private

log = logging.getLogger("toby")
LOOK_EVERY = 1.0  # seconds; the HUD asks 30 times a second, and a look goes through every open window
WORDS = {  # what the HUD says on top, and in place of what it hides
    "private": ("Private mode: the mic is off, nothing leaves this PC", "Hidden while you're private."),
    "presenting": ("Presenting: private things are hidden", "Hidden while you present."),
    "sharing": ("Shield on: you're sharing your screen", "Hidden while you share your screen.")}
OVER = {"private": "private mode ends", "presenting": "you're done presenting", "sharing": "you stop sharing your screen"}
_MODE = r"present(?:ing|ation|er)(?: mode)?"
START = re.compile(rf"(?:i'?m|i am|we'?re) (?:now )?presenting(?: now)?|(?:turn on|start|enable) (?:the )?{_MODE}|{_MODE} on|presentation mode")
STOP = re.compile(rf"(?:i'?m|i am|we'?re) (?:done|finished|not) presenting(?: now| any ?more)?"
                  rf"|(?:turn off|stop|end|disable|exit|leave) (?:the )?{_MODE}|{_MODE} (?:off|over)")
_looked, _sharing = float("-inf"), False
_anyway: set[str] = set()  # the reasons you looked in spite of


def reset() -> None:
    global _looked, _sharing
    _looked, _sharing = float("-inf"), False
    _anyway.clear()


def asked(t: str) -> bool | None:
    """Your words (normalized): True when you start presenting, False when you're done, None for something else."""
    t = t.replace("’", "'")
    return True if START.fullmatch(t) else False if STOP.fullmatch(t) else None


def _shared(cfg: dict) -> bool:
    global _looked, _sharing
    if not cfg.get("screen_shield", True):
        return False
    if time.monotonic() - _looked >= LOOK_EVERY:
        _looked = time.monotonic()
        try:
            _sharing = buddy.sharing_screen()
        except OSError:  # Windows didn't answer: keep what we knew
            log.warning("couldn't check for screen sharing", exc_info=True)
    return _sharing


def _reasons(cfg: dict) -> list[str]:
    now = [name for name, there in (("private", private.on()), ("presenting", cfg.get("presenting")), ("sharing", _shared(cfg))) if there]
    _anyway.intersection_update(now)
    return now


def why(cfg: dict) -> str:
    now = _reasons(cfg)
    return next((name for name in now if name not in _anyway), now[0] if now else "")


def words(cfg: dict) -> tuple[str, str]:
    return WORDS[why(cfg) or "sharing"]


def watched(cfg: dict) -> bool:
    """Others may see the screen: then not even a question shows what it's about."""
    return any(name != "private" and name not in _anyway for name in _reasons(cfg))


def silent(cfg: dict) -> bool:
    return bool(_reasons(cfg))


def on(cfg: dict) -> bool:
    return any(name not in _anyway for name in _reasons(cfg))


def show_anyway(cfg: dict) -> None:
    _anyway.update(_reasons(cfg))
