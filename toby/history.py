"""The jobs Toby did for you, also from before a restart, so one can be run again.

Only what you asked and what it took: no answers and no contents. Kept on this PC in tasks.json. What you
say off the record, small talk (nothing was done) and your automations never get in.
"""

from __future__ import annotations

import json
import threading
import time
import uuid

from . import chat, config, limits

TASKS_FILE = config.HOME / "tasks.json"
KEEP = 200
_lock = threading.Lock()


def past() -> list[dict]:
    """{id, text, when, status, seconds, tokens}, newest first."""
    found = config.cached_json(TASKS_FILE).get("tasks", [])
    return found if isinstance(found, list) else []


def _save(found: list[dict]) -> None:
    config.ensure_home()
    TASKS_FILE.write_text(json.dumps({"tasks": found[:KEEP]}, ensure_ascii=False), "utf-8")


def remember(task) -> None:
    """A task just finished. The same request again takes the place of the old one."""
    if task.status not in ("done", "failed") or not task.steps or task.secret or task.work or task.text == chat.HIDDEN:
        return
    entry = {"id": uuid.uuid4().hex[:8], "text": task.text, "when": task.finished or time.time(), "status": task.status,
             "seconds": round(limits.worked(task)), "tokens": task.tokens}
    with _lock:
        _save([entry, *(e for e in past() if e["text"].lower() != task.text.lower())])


def forget(id: str) -> None:
    with _lock:
        _save([e for e in past() if e["id"] != id])
