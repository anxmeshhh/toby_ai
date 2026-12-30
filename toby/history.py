"""The jobs Toby did for you, also from before a restart, so one can be run again.

Only what you asked and what it took: no answers and no contents. Kept on this PC in tasks.json. What you
say off the record, small talk (nothing was done) and your automations never get in.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from types import SimpleNamespace

from . import chat, config, limits, private

TASKS_FILE = config.HOME / "tasks.json"
KEEP = 200
_lock = threading.Lock()


def past() -> list[dict]:
    """{id, text, when, status, seconds, tokens}, newest first."""
    found = config.cached_json(TASKS_FILE).get("tasks", [])
    return found if isinstance(found, list) else []


def _save(found: list[dict]) -> None:
    config.write_file(TASKS_FILE, json.dumps({"tasks": found[:KEEP]}, ensure_ascii=False))


def remember(task) -> None:
    """A task just finished. The same request again takes the place of the old one."""
    if private.on() or task.private or task.status not in ("done", "failed") or not task.steps or task.secret or task.work or task.text == chat.HIDDEN:
        return
    entry = {"id": uuid.uuid4().hex[:8], "text": task.text, "when": task.finished or time.time(), "status": task.status,
             "seconds": round(limits.worked(task)), "tokens": task.tokens}
    with _lock:
        _save([entry, *(e for e in past() if e["text"].lower() != task.text.lower())])


def forget(id: str) -> None:
    with _lock:
        _save([e for e in past() if e["id"] != id])


# ---- "do the report one again" ------------------------------------------------------------------------

REF = r"(?P<ref>(?:the )?task #?\d+|the (?:[^\s,]+ ){1,5}?(?:one|task|job)|the one (?:about|with) [^,]+?)"
AGAIN = re.compile(rf"(?:do|run|start|repeat|try) {REF} (?:again|once more|one more time)(?:,? ?(?:but|and|with|only|this time)\b,? ?(?P<change>.+))?")


def asked_again(text: str, runner=None) -> tuple[str, str] | None:
    """(the past request this is about, what should be different), or None if it isn't about one.
    A number is a task on the Tasks page; words must fit exactly one job, or the AI gets it."""
    from .orchestrator import _matches

    m = AGAIN.fullmatch(text)
    if not m:
        return None
    number = re.search(r"task #?(\d+)$", m["ref"])
    if number:
        task = runner.get(int(number[1])) if runner else None
        found = [task.text] if task and not task.active and task.text != chat.HIDDEN else []
    else:
        found = [e["text"] for e in past() if _matches(m["ref"], SimpleNamespace(text=e["text"]))]
    return (found[0], m["change"] or "") if len(found) == 1 else None
