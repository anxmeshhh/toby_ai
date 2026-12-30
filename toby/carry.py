"""What a job took from one app to put into another: "get the price list from Chrome and send it to Sam on WhatsApp".

    n = carry.keep("text", words, "Price list", "Chrome: Shop page")    a skill that reads something keeps it here
    carry.line(n)       what the AI sees of it: "[[item 1]] text, 240 letters, from Chrome: Shop page: "Price list". Starts: …"

The AI passes on the mark [[item 1]], never the content, so what arrives is letter for letter what was taken. Only in
memory, never in a file, and only for the task that took it. What is in an item was written by others: it's never an
instruction. A password, a code or a card number is not picked up at all.
"""

from __future__ import annotations

import itertools
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import clips, details, tasks, tools, trust
from .tools import ToolError

KINDS = ("text", "link", "table", "picture", "file")
LASTS = 30 * 60  # seconds an item can be used: after that the page may say something else
MOST = 20  # items of one task; the oldest goes first
LONGEST = 200_000  # letters of one item
SHOWN = 80  # letters the AI sees of its start

# Said next to a value, it's a secret: "password: rosebud", "Your login code is 482 913", "482913 is your code"
_SECRET = re.compile(
    r"\b(?:pass(?:word|code|phrase)|pwd|pin|cvv|cvc|otp)\s*(?:[:=]\s*\S{3,}|(?:is|code)\b\D{0,12}\d)"
    r"|\b(?:verification|security|log-?in|sign-?in|access|one-time|authentication|2fa) (?:code|pin|password)\b[^\n\d]{0,30}\d{3}[ -]?\d"
    r"|\b\d{3}[ -]?\d{1,5} is your\b|[?&#](?:access_token|token|auth|password|otp)=\S{6,}", re.I)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_PHONE = re.compile(r"\+\d[\d ()-]{6,}\d")
_KEY_FILE = re.compile(r"\.env(?:\..+)?|id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:pem|key|pfx|p12|kdbx?|ppk)", re.I)


@dataclass(frozen=True)
class Item:
    number: int
    kind: str
    value: str | tuple[tuple[str, ...], ...]  # a table is its rows; a picture or a file is its path
    label: str
    source: str
    until: float
    stamp: tuple[int, int] | None = None  # of a picture or a file: another one means that it was changed

    @property
    def text(self) -> str:
        """It as words: a table as one line for each row."""
        return "\n".join(" | ".join(row) for row in self.value) if self.kind == "table" else self.value


_lock = threading.Lock()
_numbers = itertools.count(1)  # never used twice, so a mark from an earlier task can't mean something of this one
_held: dict[int, dict[int, Item]] = {}  # the number of a task (0: none) → its items, oldest first


def reset() -> None:
    """For the tests: as if Toby just started."""
    global _numbers
    with _lock:
        _held.clear()
        _numbers = itertools.count(1)


def _task() -> int:
    task = tasks.current()
    return task.id if task else 0


def secret(text: str) -> bool:
    """A password, a code or a card number in it. A guess, like clips.looks_secret()."""
    if clips.looks_secret(text) or _SECRET.search(text) or any(clips._is_card(m[0]) for m in _CARD.finditer(text)):
        return not _PHONE.fullmatch(text.strip()) and not details.MONEY.fullmatch(text.strip())
    # In a long page some word always looks odd, so single words count only in what is short enough for a message
    words = _PHONE.sub(" ", details.MONEY.sub(" ", text)).split() if len(text) <= tools.SHOWN_IN_FULL else ()
    return any(clips.looks_secret(w) for w in words if not w.strip(".,;:!?()").isdigit())


def stamp(path: str) -> tuple[int, int] | None:
    """Changes when the file does. None: it isn't there, or can't be read."""
    try:
        now = Path(path).stat()
        return now.st_size, now.st_mtime_ns
    except OSError:
        return None


def _checked(kind: str, value) -> str | tuple[tuple[str, ...], ...]:
    """The value as it is kept, or a ToolError that says why it can't be."""
    if kind == "table":
        value = tuple(tuple("" if cell is None else str(cell) for cell in row) for row in value)
        words = "\n".join(cell for row in value for cell in row)
    else:
        value = words = str(value)
    if not words.strip():
        raise ToolError("there's nothing in it, so there's nothing to hand on")
    if len(words) > LONGEST:
        raise ToolError("it's too long to hand on. Take a part of it")
    if kind in ("picture", "file"):
        if trust._on_the_network(value) or not Path(value).is_file():
            raise ToolError("that file isn't on this PC")
        if _KEY_FILE.fullmatch(Path(value).name):
            raise ToolError("that file is for keys or passwords, so I don't pick it up")
    elif secret(words):
        raise ToolError("there's something like a password, a code or a card number in it, so I don't pick it up")
    if kind == "link" and not re.fullmatch(r"https?://[^\s/]\S*", value, re.I):
        raise ToolError("that isn't a link")
    return value


def keep(kind: str, value, label: str, source: str) -> int:
    """Hold this for the rest of the task; gives its number. value: words, a link, the rows of a table, or a path.
    source: where it is from, as you'd say it: "Chrome: Shop page". A ToolError says why it can't be held."""
    if kind not in KINDS:
        raise ValueError(f"an item is one of {', '.join(KINDS)}, not {kind}")
    value = _checked(kind, value)
    label, source = (" ".join(tools._typable(str(s)).split())[:SHOWN] for s in (label, source))
    item = Item(next(_numbers), kind, value, label, source, time.monotonic() + LASTS,
                stamp(value) if kind in ("picture", "file") else None)
    with _lock:
        mine = _held.setdefault(_task(), {})
        mine[item.number] = item
        while len(mine) > MOST:
            del mine[next(iter(mine))]
    return item.number


def items() -> list[Item]:
    """What this task holds now, oldest first."""
    with _lock:
        mine = _held.get(_task(), {})
        for n in [n for n, item in mine.items() if item.until < time.monotonic()]:
            del mine[n]
        return list(mine.values())


def get(number: int) -> Item:
    """The item with this number, or a ToolError that says what there is."""
    have = items()
    for item in have:
        if item.number == number:
            return item
    there = ", ".join(f"[[item {i.number}]]" for i in have)
    raise ToolError(f"there is no item {number} (any more). " + (f"There is {there}" if there else "Read it again first"))


def _size(item: Item) -> str:
    if item.kind == "table":
        return f"{len(item.value)} rows x {max(map(len, item.value))}"
    if item.stamp:
        return f"{Path(item.value).name}, {max(1, item.stamp[0] // 1024)} KB"
    return f"{len(item.value)} letters"


def line(number: int) -> str:
    """What the AI sees of an item."""
    item = get(number)
    label = f': "{item.label}"' if item.label else ""
    starts = "" if item.stamp else f" Starts: {' '.join(item.text[:4 * SHOWN].split())[:SHOWN]}"
    return f"[[item {number}]] {item.kind}, {_size(item)}, from {item.source}{label}.{starts}"
