"""After a crash: what is really done, and what's left.

A step that ran when Toby stopped may have happened or not. So before a step changes something, before() keeps how it
is now, and after a restart look() compares.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from . import config, tools

log = logging.getLogger("toby.survive")


def fingerprint(path: Path) -> str:
    """What's in this file now; "" when there is none."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def _file(name: str, args: dict) -> Path | None:
    """The one file this step writes."""
    if name == "desktop_doc":
        return tools._doc_path(args["name"], real=True)
    if name == "convert_file":
        return args.get("target")
    return config.NOTES_FILE if name == "notes" and args.get("action") in ("add", "draft") else None


def before(name: str, args: dict) -> dict:
    """How things are right before this step."""
    try:
        path = _file(name, args)
        return {"file": str(path), "was": fingerprint(path)} if path else {}
    except (OSError, KeyError, tools.ToolError):  # the step itself will say what's wrong
        return {}
