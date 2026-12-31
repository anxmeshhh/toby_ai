"""Did it really happen? After a change, Toby looks again in the real place.

A tool leaves a check behind once its change is made, the way it leaves an undo (buddy.can_undo):

    verify.later(check)     check() -> True   it worked: the file is there, the message left the box
                                       False  I looked, and it isn't
                                       None   can't tell; so is a check that breaks (offline, no permission)

core runs it right after the step, and the outcome stays on the step as its 4th part: [what, ok, why, checked].
A check only looks, it never changes anything, and it's quick: the task waits for it.
"""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from . import private, steps

log = logging.getLogger("toby.verify")
_step = threading.local()


def later(check) -> None:
    """For a tool, once its change is made."""
    _step.check = check


def run() -> list:
    """[outcome] of the check the tool on this thread just left, or [] when it left none."""
    check, _step.check = getattr(_step, "check", None), None
    if not check:
        return []
    try:
        found = check()
    except Exception:
        log.info("a check broke", exc_info=True)
        found = None
    return [None if found is None else bool(found)]


def forget() -> None:
    """Nothing left over from an earlier step."""
    _step.check = None


def file_is(path: Path, new: bytes, before: bytes | None) -> bool | None:
    """The file holds exactly `new`. False: it's gone, or still what it was `before`. None: someone else wrote in it since.
    Words that are somewhere in it would prove nothing: they may have been there already."""
    now = path.read_bytes() if path.is_file() else None
    return True if now == new else False if now is None or now == before else None


# How a step or a task ended. Worked out from what is saved on the step, so older ones have it too.
VERIFIED = "verified"  # done, and seen
UNVERIFIED = "unverified"  # done, but nobody could see it
CHECK_FAILED = "check failed"  # it ran without an error, but what it should have done isn't there
FAILED = "failed"  # it couldn't do it
PARTLY = "partly"  # some of a task's steps worked
CANCELLED = "cancelled"  # you said no, or stopped it
_YOU_DID = ("you stopped me", "cancelled")  # how driving.py begins when you ended a step


def outcome(step: list) -> str:
    """How one step ended; "" while it runs."""
    checked = step[3] if len(step) > 3 else None
    if step[1] is None:
        return ""
    if step[1] is False and checked is not False:
        return CANCELLED if steps.refused(step) or steps.why(step).startswith(_YOU_DID) else FAILED
    return {True: VERIFIED, False: CHECK_FAILED}.get(checked, UNVERIFIED)


def missed(task) -> list[str]:
    """The task's changes that weren't there on a second look, and weren't seen later either."""
    if not task:
        return []
    return [s[0] for i, s in enumerate(task.steps) if outcome(s) == CHECK_FAILED
            and not any(later[0] == s[0] and outcome(later) == VERIFIED for later in task.steps[i + 1:])]


def result(task) -> str:
    """How a finished task ended; "" when it only talked or looked something up."""
    if task.status == "cancelled":
        return CANCELLED
    bad = missed(task) or steps.problems(task)
    if bad:
        return PARTLY if any(s[1] and outcome(s) != CHECK_FAILED for s in task.steps) else CHECK_FAILED if missed(task) else FAILED
    if not task.ok:
        return FAILED
    return UNVERIFIED if unsure(task) else VERIFIED if confirmed(task) else ""


# What the AI reads after a step's result.
SEEN = "\nnote: I looked again and it worked."
MISSED = "I looked again, and it didn't work"  # how such a step's error begins


def not_there(what: str) -> str:
    """The result of a step that ran, but did nothing. Never tried again by itself: a message could go out twice."""
    return f"error: {MISSED}: {what}.\nnote: tell the user, and do it again only if they ask."


NOT_SURE = "\nnote: I looked again and couldn't confirm that this really happened, so don't say it did."
UNSEEN = "\nnote: nobody checked whether this worked. Say what you did, not that it worked."
# These ask another program to do something, and often leave no check: only the user sees what came of it.
ASKS_AN_APP = {"close_app", "window_control", "type_into", "click_button", "rewrite_selection", "reply_here",
               "send_file", "put_file", "tell_claude"}  # not media_keys: you hear that yourself


def note(name: str, changes: bool, checked: list) -> str:
    """For the AI: what the look after this step showed. "" when there was nothing to check."""
    if checked:
        return SEEN if checked[0] else NOT_SURE
    return UNSEEN if changes and name in ASKS_AN_APP else ""


# shortcut: English words only; in another language Toby may add a doubt the answer already had
OPEN_ABOUT_IT = re.compile(r"n[o'’]t\b|\bcannot\b|\bunable\b|\bfailed\b|\bcancell?ed\b|\bstopped\b|\?\s*$", re.I)  # can't, didn't, not
WHAT_IT_DID = re.compile(r"\b(asked|pressed|clicked|tried)\b", re.I)  # true, whatever came of it
PLAYING = re.compile(r"\b(playing|plays|now play)\b", re.I)
PLAYERS = {"media_keys", "open_web", "open_app", "compose"}  # what gets used for music, mostly without seeing if it plays


def guard(reply: str, steps: list[tuple[str, dict, str]], unseen: bool) -> str:
    """The AI's answer, with a word from Toby itself if it claims more than its steps showed.
    unseen: a step changed something and nobody looked whether it worked."""
    if not steps:
        return reply
    tried = {(name, str(args)): result for name, args, result in steps}  # the last time counts
    gone = [r.split("\n")[0].removeprefix(f"error: {MISSED}: ").rstrip(".") for r in tried.values() if r.startswith(f"error: {MISSED}")]
    if gone:
        words = f"{MISSED}: {'; '.join(gone)}."
        return f"{reply} {words}" if OPEN_ABOUT_IT.search(reply) else words  # without a doubt in it, the answer claims that it worked
    if OPEN_ABOUT_IT.search(reply):
        return reply
    if steps[-1][2].startswith(f"error: {private.SORRY}"):
        return f"{reply} {steps[-1][2].removeprefix('error: ')}"
    if steps[-1][2].startswith("error"):
        return f"{reply} But the last step didn't work."
    seen = any(result.startswith(("Playing ", "That's ")) for _, _, result in steps)  # read from Spotify's title
    if PLAYING.search(reply) and not seen and any(name in PLAYERS for name, _, _ in steps):
        return f"{reply} I can't tell if it's playing; if it isn't, press play on the one you want."
    if unseen and not WHAT_IT_DID.search(reply):
        return f"{reply} I couldn't check that it worked, so have a quick look."
    return reply


def unsure(task) -> list[str]:
    """The task's changes that a second look couldn't confirm."""
    return [s[0] for s in task.steps if len(s) > 3 and s[3] is None]


def confirmed(task) -> int:
    return sum(outcome(s) == VERIFIED for s in task.steps)


def words(task) -> str:
    """What Toby adds to the answer about its second look. Never the AI's words."""
    if missed(task):
        return "" if MISSED in task.reply else f"{MISSED}: {'; '.join(missed(task))}."
    if unsure(task):
        return f"I couldn't confirm this: {'; '.join(unsure(task))}."
    n = confirmed(task)
    return "" if not n else "Checked: it worked." if n == 1 else f"Checked: all {n} worked."
