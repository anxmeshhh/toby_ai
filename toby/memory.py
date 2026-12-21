"""Toby's memory: short facts about you, kept on this PC in memory.json.

    "remember that my project folder is D:\\work"   → saved (locally, no AI needed)
    "what do you know about me?"                    → listed
    "forget my project folder"                      → removed

Every AI request includes the remembered facts in the system prompt, so "open my
project" just works. That's the only way they leave the PC. The file is plain JSON;
you can read or edit it yourself.
"""

from __future__ import annotations

import datetime as dt
import json

from . import config

MEMORY_FILE = config.HOME / "memory.json"
MAX_FACTS = 100
PROMPT_CHARS = 1500  # cap on how much memory goes into each AI request


def facts() -> list[dict]:
    try:
        data = json.loads(MEMORY_FILE.read_text("utf-8"))
        return [f for f in data if isinstance(f, dict) and f.get("fact")]
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    config.ensure_home()
    MEMORY_FILE.write_text(json.dumps(items[-MAX_FACTS:], indent=2, ensure_ascii=False), "utf-8")


def remember(fact: str) -> bool:
    """Save a fact. Returns False if it was already known (or empty)."""
    fact = " ".join(fact.split()).strip(" .")
    if not fact:
        return False
    items = facts()
    if any(f["fact"].lower() == fact.lower() for f in items):
        return False
    items.append({"fact": fact, "added": dt.date.today().isoformat()})
    _save(items)
    return True


def forget(about: str) -> list[str]:
    """Remove every fact that mentions `about`. Returns what was removed."""
    about = about.strip(" .").lower()
    items = facts()
    gone = [f["fact"] for f in items if about and about in f["fact"].lower()]
    if gone:
        _save([f for f in items if f["fact"] not in gone])
    return gone


def for_prompt() -> str:
    """The newest facts that fit in PROMPT_CHARS, as lines for the system prompt."""
    lines, size = [], 0
    for f in reversed(facts()):
        if size + len(f["fact"]) > PROMPT_CHARS:
            break
        lines.append(f"- {f['fact']}")
        size += len(f["fact"]) + 3
    return "\n".join(reversed(lines))
