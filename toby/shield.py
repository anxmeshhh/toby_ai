"""Screen-share shield: while others can see your screen, Toby covers its dashboard and says nothing aloud.

    shield.on(cfg)        cover private things on the HUD right now?
    shield.silent(cfg)    keep quiet right now? (also after "Show anyway": others may still hear you)
    shield.show_anyway()  you want to look; lasts until this sharing ends

It only knows about sharing that buddy.sharing_screen() can see: Google Meet and others in Chrome, Edge
and Brave, Teams, and probably Zoom, with English windows. It can't see Discord, or a single window shared
from Firefox. It can be about a second late. What you ask for in the small bar yourself still shows there.
Call it on the window's thread only.
"""

from __future__ import annotations

import logging
import time

from . import buddy

log = logging.getLogger("toby")
LOOK_EVERY = 1.0  # seconds; the HUD asks 30 times a second, and a look goes through every open window
_looked, _sharing, _anyway = float("-inf"), False, False


def reset() -> None:
    global _looked, _sharing, _anyway
    _looked, _sharing, _anyway = float("-inf"), False, False


def silent(cfg: dict) -> bool:
    global _looked, _sharing, _anyway
    if not cfg.get("screen_shield", True):
        return False
    if time.monotonic() - _looked >= LOOK_EVERY:
        _looked = time.monotonic()
        try:
            _sharing = buddy.sharing_screen()
        except OSError:  # Windows didn't answer: keep what we knew
            log.warning("couldn't check for screen sharing", exc_info=True)
        if not _sharing:
            _anyway = False
    return _sharing


def on(cfg: dict) -> bool:
    return silent(cfg) and not _anyway


def show_anyway() -> None:
    global _anyway
    _anyway = True
