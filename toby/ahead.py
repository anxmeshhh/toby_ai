"""Helpers that look ahead for you. Each is off until you turn it on in /settings.

One background thread runs them. A helper is a function look(cfg) that finds something worth saying
and passes it to buddy.notify. Its setting is 0 (off), or the time you turned it on.
"""

from __future__ import annotations

import logging
import threading
import time

from . import buddy, fixes, handoff, leftoff, meetings, private, promises, reminders, updates

log = logging.getLogger("toby.ahead")

# setting: (look, seconds between looks, its name in /settings, what it does)
HELPERS = {"meeting_prep": (meetings.look, 60, "Meeting prep", "a silent card before each calendar meeting"),
           "promises": (promises.look, 60, "Promises", "checks mail you send; likely promises go to Groq"),
           "fixes": (fixes.look, 60, "Fix offers", "offers help with full memory, a full disk or a low battery"),
           "handoff": (handoff.look, 60, "From phone", "mail yourself a request and I do it here"),
           "updates": (updates.look, 3600, "Updates", "looks at GitHub once a day for a new Toby; I ask before I get it")}


def tick(cfg: dict, due: dict[str, float]) -> None:
    """Say reminders that are due, then run every helper that is on and due. due: when each may look next."""
    reminders.tick()
    if private.on():  # they stay on the disk, and are said when it ends
        for item in reminders.saved():
            if item["at"] <= time.time() and due.setdefault(f"told {item['at']}", 0) == 0:
                due[f"told {item['at']}"] = 1
                buddy.notify("You have a reminder. I'll show it when you end private mode.", "reminder", asked=True, urgent=True)
        return
    try:
        leftoff.tick(cfg)
    except Exception as exc:  # e.g. Windows is busy, or the disk is full: next time
        log.info("couldn't keep what's open: %s: %s", type(exc).__name__, exc)
    for key, (look, every, _, _) in HELPERS.items():
        if not cfg.get(key) or time.time() < due.get(key, 0):
            continue
        due[key] = time.time() + every
        try:
            look(cfg)
        except Exception as exc:  # offline, or a sign-in that ended: try again next time
            log.info("%s: %s: %s", key, type(exc).__name__, exc)


def start(cfg: dict, submit) -> None:
    """cfg is the bar's own settings, so a switch in /settings counts right away.
    submit(text) runs a note from your phone as your request."""
    handoff.submit = submit

    def loop():
        due: dict[str, float] = {}
        while True:
            try:
                tick(cfg, due)
            except Exception:
                log.exception("looking ahead failed")
            time.sleep(5)

    threading.Thread(target=loop, daemon=True, name="toby-ahead").start()
