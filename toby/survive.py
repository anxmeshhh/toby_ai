"""After a crash or a restart: what is really done, where you two were, and going on with what's left.

    come_back()      looks at every task that never ended: which steps happened, which didn't, which nobody can tell
    words(...)       "This is where we were", in a few lines
    go_on(...)       the rest of one task

Toby goes on by himself only when all he did is certain and it was just now. Else he asks first: when a step may have
reached the outside, you had paused it or closed Toby, the PC was restarted, or it went wrong before. A step that may
have been sent is never done again by itself: core refuses it, whatever the AI says (journal.twin).
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

import psutil

from . import buddy, chat, config, journal, limits, private, tidy, tools, ways

log = logging.getLogger("toby.survive")
JUST_NOW = 15 * 60  # seconds; older than this, you're probably doing something else by now


# ---- before a step: how things are ---------------------------------------------------------------

def _file(name: str, args: dict) -> Path | None:
    """The one file this step writes."""
    if name == "desktop_doc":
        return tools._doc_path(args["name"], real=True)
    if name == "convert_file":
        return args.get("target")
    return config.NOTES_FILE if name == "notes" and args.get("action") in ("add", "draft") else None


def before(name: str, args: dict) -> dict:
    """What tells later whether this step happened. {} when nothing can."""
    if limits.repeatable(name, args):
        return {"again": True}
    if name == "tidy_folder":
        return {"moves": [[str(old), str(new)] for old, new in args.get("moves") or []]}
    if name in ("gmail_send", "gmail_draft"):
        return {"mail": "sent" if name == "gmail_send" else "drafts", "to": args.get("to", ""), "subject": journal.clean(args.get("subject", ""))}
    if name == "calendar_add":
        return {"event": journal.clean(args.get("title", "")), "start": args.get("start", ""), "end": args.get("end") or ""}
    try:
        path = _file(name, args)
        if not path:
            return {}
        # the copy: after a crash halfway you can still have the old version
        return {"file": str(path), "was": ways.fingerprint(path), "copy": journal.keep_copy(path.read_bytes()) if path.is_file() else None}
    except (OSError, KeyError, tools.ToolError):  # the step itself will say what's wrong
        return {}


# ---- after a restart: what happened --------------------------------------------------------------

def _in_gmail(seen: dict, at: float) -> bool:
    from .connectors import gmail

    subject = re.sub(r'["\s]+', " ", seen["subject"]).strip()
    people = " ".join(f"to:{a}" for a in gmail._addresses(seen["to"]))
    return bool(gmail.look(f'in:{seen["mail"]} {people} subject:"{subject}" after:{int(at) - 60}'))


def _in_calendar(seen: dict) -> bool:
    from .connectors import calendar, links

    if "calendar_agenda" not in tools.TOOLS or tools.permission("calendar_agenda", config.load()) != "auto":
        raise tools.ToolError("I may not look in the calendar by myself")
    start, end, _ = links.span(seen["start"], seen["end"])
    return any(journal.clean(e.get("summary") or "") == seen["event"] and calendar._times(e)[0] == start for e in calendar._events(start, end))


def look(step: dict) -> str:
    """"done", "changed" (it did something, maybe not all of it), "not", "unsure", or how it ended then: "refused", "missed". It only looks."""
    if step["state"] != "doing":
        return {"asked": "not", "failed": "not"}.get(step["state"], step["state"])
    seen = step["seen"]
    try:
        if seen.get("again"):
            return "not"  # and doing it once more is fine
        if "file" in seen:
            return "not" if ways.fingerprint(Path(seen["file"])) == seen["was"] else "changed"
        if "moves" in seen:
            moved = sum(Path(new).exists() and not Path(old).exists() for old, new in seen["moves"])
            return "not" if not moved else "done" if moved == len(seen["moves"]) else "changed"
        if "mail" in seen:  # found is proof. Not found isn't: it can still be on its way
            return "done" if _in_gmail(seen, step["at"]) else "unsure"
        if "event" in seen:
            return "done" if _in_calendar(seen) else "unsure"
    except Exception:  # offline, not allowed to look, the file is in use
        log.info("couldn't look whether a step happened", exc_info=True)
    return "unsure"


@dataclass
class Back:
    """A task from before the restart."""
    key: str
    text: str
    at: float
    changes: list[dict]
    done: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)  # you said no, or he was private
    missed: list[str] = field(default_factory=list)  # it ran, but a second look didn't find it
    ends: bool = False  # he only tells you: a rule, or a request with a secret in it that wasn't kept
    ask: bool = True  # before he goes on
    closed: bool = False  # you closed Toby yourself
    afar: bool = False  # it came from your phone


def _one(row: dict) -> Back:
    back = Back(row["key"], row["text"], row["at"], row["changes"], ends=bool(row["rule"]) or not row["whole"],
                closed=row["status"] == "closed", afar=bool(row["afar"]))
    last = row["at"]
    for step in row["steps"]:
        last, what = step["at"], step["what"]
        found = look(step)
        if step["state"] == "doing" and found != "changed":
            journal.over(step["id"], {"not": "failed"}.get(found, found))
        elif found == "changed":
            journal.over(step["id"], "done")
        if step["state"] == "doing" and found in ("done", "changed"):
            _undoable(step)
        if found != "not" and not (found == "done" and step["seen"].get("again")):
            getattr(back, found).append(what)
    back.ask = bool(back.unsure or back.missed or row["status"] != "running" or row["tries"] or time.time() - last > JUST_NOW or psutil.boot_time() > last)
    return back


def _undoable(step: dict) -> None:
    """He stopped before the change was in the log, so "undo that" didn't know it."""
    seen, back = step["seen"], None
    if any(a["what"] == step["what"] and a["when"] >= step["at"] for a in buddy.actions()):
        return
    if "file" in seen and (not seen["was"] or seen["copy"]):  # there was none, or its copy is kept
        back = partial(ways.file_back, seen["file"], seen["copy"], ways.fingerprint(Path(seen["file"])))
    if "moves" in seen:
        back = partial(tidy._undo, [m for m in seen["moves"] if Path(m[1]).exists() and not Path(m[0]).exists()], [])
    buddy.record(step["what"], back, tool=step["tool"])


def come_back() -> list[Back]:
    """Once, when Toby has started. Not on the screen's thread: it may look in your mail."""
    if chat.off_record() or private.quiet():  # what was going before that waits for the next start
        return []
    found = []
    for row in journal.left():
        # you stopped it, or it was the restart itself that ended Toby
        if row["status"] == "cancelled" or row["steps"] and row["steps"][-1]["tool"] == "power" and row["steps"][-1]["state"] != "asked":
            journal.forget(row["key"])
            continue
        back = _one(row)
        found.append(back)
        if back.ends:
            journal.forget(back.key)
    journal.tidy()
    return found


# ---- what he says, and going on ------------------------------------------------------------------

def _short(text: str, most: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most].rstrip() + "…"


def _some(whats: list[str]) -> str:
    """The newest few."""
    return ("… " if len(whats) > 3 else "") + "; ".join(_short(w) for w in whats[-3:])


def words(backs: list[Back]) -> str:
    """"This is where we were", for the screen."""
    if not backs:
        return ""
    lines = ["You closed me while I was busy. This is where we were:" if all(b.closed for b in backs) else
             "I stopped halfway and started again. This is where we were:"]
    for b in backs:
        when = "" if time.time() - b.at < JUST_NOW else f" ({dt.datetime.fromtimestamp(b.at):%a %H:%M})"
        parts = [f"Done: {_some(b.done + b.changed)}." if b.done or b.changed else "" if b.unsure or b.missed else "Nothing was changed yet.",
                 f"I can't tell whether this happened: {_some(b.unsure)}. I won't do that again by myself." if b.unsure else "",
                 f"This didn't work: {_some(b.missed)}. I won't try it again by myself." if b.missed else "",
                 "Ask me again if you still want it." if b.ends else "I'll ask you before I go on." if b.ask else "I'm going on with the rest."]
        lines.append(f"“{_short(b.text)}”{when}. {' '.join(p for p in parts if p)}")
    return "\n".join(lines)


def _question(back: Back) -> str:
    not_again = back.unsure + back.missed
    without = f", without doing this again: {_some(not_again)}" if not_again else ""
    return f"Toby wants to: go on with “{_short(back.text, 200)}”{without}. Allow?"


def go_on(assistant, task) -> tuple[str, bool]:
    """The rest of a task from before. For the AI these are no words you just said, so every step that sends or
    changes something for others asks anew: the yes you gave before is over."""
    back, task.back = task.back, None
    if back.ask and not assistant._ask_you(_question(back), "", {}) and not task.inbox:
        return "Okay, I left it there.", True
    known = [f"{label}: {'; '.join(whats)}." for label, whats in (
        ("Already done, don't repeat", back.done),
        ("Already begun, maybe not finished, so look at it before you go on", back.changed),
        ("Nobody can tell whether this happened, so don't do it, and say so", back.unsure),
        ("Tried, but a second look showed that it didn't work, so don't try it again, and say so", back.missed),
        ("Not allowed, so don't do it", back.refused)) if whats]
    return assistant.go_on(f"{back.text}\n(That is my request from before you stopped halfway and were started again. {task.brief()} "
                           f"{' '.join(known)} Do only what is still left, then answer for the whole request.)")
