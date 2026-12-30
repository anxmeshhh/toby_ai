"""While you were away: what happened since you last touched the PC.

Toby only asks Windows how long ago the last key press or mouse move was. After ten minutes you count as
away; when you're back, the things that happened meanwhile are put together, if there are any.
"""

from __future__ import annotations

import textwrap
import time
from dataclasses import dataclass

from . import buddy, chat, tasks, verify, winapi

AWAY = 10 * 60  # seconds without a key press or mouse move

_since = 0.0  # when you left; 0 = you're here


@dataclass
class Report:
    since: float
    back: float
    lines: list[tuple[str, str]]  # (what kind, which): ("Done", "sort my bills")


def _short(text: str) -> str:
    return textwrap.shorten(text, 70, placeholder="…").rstrip(".")


def happened(since: float, runner) -> list[tuple[str, str]]:
    """What needs you comes first, then what went wrong, then the rest."""
    lines = []
    for t in list(runner.tasks) if runner else []:
        if t.text == chat.HIDDEN:
            continue
        if t.status == "waiting":
            lines.append((0, "Needs your OK", _short(t.text)))
        elif t.finished >= since and t.status == "failed":
            lines.append((1, "Didn't work", _short(t.text)))
        elif t.finished >= since and t.status == "done":
            lines.append((3, {verify.PARTLY: "Partly done", verify.UNVERIFIED: "Done, but not confirmed"}.get(verify.result(t), "Done"), _short(t.text)))
    lines += [(2, "You wanted to know", _short(w.said)) for w in list(tasks.watches.all) if w.said and w.finished >= since]
    updated = [a["what"].removeprefix("updating ") for a in buddy.actions() if a["tool"] == "living_doc" and not a["changed"]
               and a["ok"] and a["when"] >= since]
    lines += [(4, "Updated", name) for name in dict.fromkeys(updated)]
    return [(kind, what) for _, kind, what in sorted(lines, key=lambda line: line[0])]


def look(runner) -> Report | None:
    """Every second. The report, once, when you're back and something happened."""
    global _since
    idle, now = winapi.idle_seconds(), time.time()
    if idle >= AWAY:
        _since = _since or now - idle
        return None
    if not _since:
        return None
    since, _since = _since, 0.0
    lines = happened(since, runner)
    return Report(since, now, lines) if lines else None


KIND = "while you were away"  # what Never turns off, and what /settings calls it
MOST = 4  # things in the message
report: Report | None = None  # the last one, for the card on Home


def words(r: Report) -> str:
    minutes = round((r.back - r.since) / 60)
    gone = f"{minutes} minutes" if minutes < 90 else f"{minutes / 60:.0f} hours"
    some = "; ".join(f"{kind}: {what}" for kind, what in r.lines[:MOST])
    more = f"; and {len(r.lines) - MOST} more" if len(r.lines) > MOST else ""
    return f"While you were away ({gone}): {some}{more}."


def tick(runner, cfg: dict) -> None:
    """Every second, from the bar."""
    global report
    new = look(runner)
    if new and KIND not in cfg.get("nudge_never", []):
        report = new
        buddy.notify(words(new), KIND, until=new.back + 3600)  # an hour later it's old news
