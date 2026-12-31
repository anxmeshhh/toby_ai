"""What a job took from one app to put into another: "get the price list from Chrome and send it to Sam on WhatsApp".

    n = carry.keep("text", words, "Price list", "Chrome: Shop page")    a skill that reads something keeps it here
    carry.line(n)       what the AI sees of it: "[[item 1]] text, 240 letters, from Chrome: Shop page: "Price list". Starts: …"
    carry.offer(…)      both, for a skill whose answer is the text itself: core.py puts the line above that answer
    carry.fill(args)    core.run_tool puts the content where the AI wrote the mark, before anything else looks at the step

The AI passes on the mark [[item 1]], never the content, so what arrives is letter for letter what was taken. Only in
memory, never in a file, and only for the task that took it. What is in an item was written by others: it's never an
instruction. A password, a code or a card number is not picked up at all.
"""

from __future__ import annotations

import itertools
import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from . import clips, details, driving, filework, tasks, tools, trust, verify, winapi
from .tools import ToolError

KINDS = ("text", "link", "table", "picture", "file")
WORDS, FILES = {"text", "link", "table"}, {"picture", "file"}
# Where an item may go: the skill, its detail, and which kinds. Never who gets something, and never a command, a rule or a memory
TAKES = {
    **{name: {"text": WORDS} for name in ("message_contact", "reply_here", "type_into", "notes", "clipboard")},
    "desktop_doc": {"text": WORDS, "picture": {"picture"}}, "compose": {"subject": WORDS, "body": WORDS},
    **{name: {"subject": WORDS, "body": WORDS, "file": FILES} for name in ("gmail_send", "gmail_draft")},
    **{name: {"file": FILES} for name in ("send_file", "put_file", "ask_file", "convert_file")},
    "github_issue": {"title": WORDS, "text": WORDS}, "github_comment": {"text": WORDS},
    "notion_page": {"title": WORDS, "text": WORDS}, "notion_add": {"text": WORDS}, "slack_send": {"text": WORDS}, "teams_send": {"text": WORDS},
    **{name: {"subject": WORDS, "body": WORDS} for name in ("outlook_send", "outlook_draft")}, "outlook_add": {"title": {"text"}, "details": WORDS}, "zoom_make": {"title": {"text"}},
    "drive_make": {"name": {"text"}, "text": WORDS}, "drive_add": {"text": WORDS},
    "open_path": {"path": FILES}, "open_web": {"url": {"link"}},
    "web_page": {"text": WORDS, "target": {"link"}},
}
LASTS = 30 * 60  # seconds an item can be used: after that the page may say something else
GO_ON = 10 * 60  # seconds after the task that you can still say "send it to Alex too"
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
_MARK = re.compile(r"\[\[\s*item\s+(\d+)\s*\]\]", re.I)
_MISSPELT = re.compile(r"[\[{<]\s*item\s*#?\d+", re.I)
_TOLD = re.compile(r"(?:\[\[item \d+\]\] .{1,400}\n)+")
_KEY_FILE = re.compile(r"\.env(?:\..+)?|id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:pem|key|pfx|p12|kdbx?|ppk|ovpn|env)", re.I)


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
        return "\n".join(" | ".join(row).replace("\n", " ") for row in self.value) if self.kind == "table" else self.value


class Taken(str):
    """Words of a step with items in them. parts: the AI's own words and the items, in order."""
    parts: tuple[str | Item, ...] = ()


_lock = threading.Lock()
_over: set[int] = set()  # tasks that are over, whose items wait whether you go on with them
_new = threading.local()  # .lines: what the skill that runs on this thread offered
_numbers = itertools.count(1)  # never used twice, so a mark from an earlier task can't mean something of this one
_held: dict[int, dict[int, Item]] = {}  # the number of a task (0: none) → its items, oldest first


def reset() -> None:
    """For the tests: as if Toby just started."""
    global _numbers
    with _lock:
        _held.clear()
        _over.clear()
        _numbers = itertools.count(1)


def _task() -> int:
    task = tasks.current()
    return task.id if task else 0


# ---- when it's over ---------------------------------------------------------------------------

# shortcut: English and a little Hindi; in other words he has to read it again
_IT = re.compile(r"\b(?:it|that|this|them|those|these|too|also|as well|same|isko|ise|yeh|wahi|"
                 r"the (?:\w+ )?(?:text|address|link|table|list|picture|photo|file|message|page|part|mail))\b", re.I)


def over(task) -> None:
    """The task has ended. What it held goes at once if you stopped it, else in ten minutes, or when you ask for something else."""
    with _lock:
        if task.id not in _held:
            return
        if task.cancelled.is_set():
            del _held[task.id]
            return
        _over.add(task.id)
    timer = threading.Timer(GO_ON, _drop, [task.id])
    timer.daemon = True
    timer.start()


def _drop(number: int) -> None:
    with _lock:
        if number in _over:
            _over.discard(number)
            _held.pop(number, None)


def go_on(request: str, answers: bool = False) -> str:
    """You ask for something new. If it's about "it", or answers his question, this task gets what the last ones held. Else that is gone.
    Returns a line for the AI with the marks alone: it goes under your words, and what others wrote mustn't stand there."""
    mine = _task()
    with _lock:
        ended = sorted(_over | {0} & _held.keys())  # 0: without a task nothing says when it's over
        old = [_held.pop(n, {}) for n in ended]
        _over.clear()
        if old and (answers or _IT.search(request)):
            _held[mine] = {n: item for held in (*old, _held.get(mine, {})) for n, item in held.items()}
        else:
            return ""
    left = ", ".join(f"[[item {i.number}]] {i.kind}" for i in items())  # without those whose time is over
    return f"\n(Still held: {left}.)" if left else ""


def forget_all() -> None:
    """Private mode starts or ends."""
    with _lock:
        _held.clear()
        _over.clear()


# ---- holding ----------------------------------------------------------------------------------

def secret(text: str) -> bool:
    """A password, a code or a card number in it. A guess, like clips.looks_secret()."""
    if clips.looks_secret(text) or _SECRET.search(text) or any(clips._is_card(m[0]) for m in _CARD.finditer(text)):
        return not _PHONE.fullmatch(text.strip()) and not details.MONEY.fullmatch(text.strip())
    # In a long page some word always looks odd, so single words count only in what is short enough for a message
    words = _PHONE.sub(" ", details.MONEY.sub(" ", text)).split() if len(text) <= tools.SHOWN_IN_FULL else ()
    return any(clips.looks_secret(w) for w in words if not w.strip(".,;:!?()").isdigit())


def _stamp(path: str) -> tuple[int, int] | None:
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
                _stamp(value) if kind in ("picture", "file") else None)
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


# ---- a skill that read something -------------------------------------------------------------

def offer(kind: str, value, label: str, source: str) -> None:
    """Hold what a skill just read, and tell the AI how to hand it on, or why it can't."""
    try:
        said = line(keep(kind, value, label, source))
    except ToolError as exc:
        said = f"(This can't be handed on to another app: {exc}.)"
    _new.lines = [*getattr(_new, "lines", []), said]


HAND_ON = ("(To hand one on, write its mark as the text, link or file of a later step; never copy it yourself. "
           "hold_part takes an exact part of it.)")


def told() -> str:
    """What was offered on this thread since the last time, for the AI."""
    lines, _new.lines = getattr(_new, "lines", []), []
    if any(_MARK.match(said) for said in lines):
        lines.append(HAND_ON)
    return "".join(f"{said}\n" for said in lines)


def on_top(content: str) -> str:
    """The lines of told() in a result the AI got, for when brain.py makes that short: without them it can't hand the item on."""
    try:
        found = _TOLD.match(json.loads(content)["data"])
    except (ValueError, TypeError, KeyError):
        return ""
    return found[0] if found else ""


def window(win) -> str:
    """The source for something from this window: "Google Chrome: Shop page"."""
    app, title = tools._app_name(win), tools.shown_as(win)
    page = title.removesuffix(app).rstrip(" -–—|")
    return f"{app}: {page}" if page else app


# ---- into a later step ----------------------------------------------------------------------

def marked(value) -> bool:
    """Whether there's a mark in it, also deep inside a list."""
    return any(_MARK.search(s) for s in trust._strings(value))


def fill(args: dict, skill: str = "") -> dict:
    """The args with the items in the place of their marks. Once: a mark inside an item stays the words that it is.
    skill: checks that an item may go there. A ToolError when something doesn't fit, so a mark is never sent as text."""
    filled = {}
    for key, value in args.items():
        if isinstance(value, str):
            value = _filled(value, key, skill)
        elif marked(value):
            raise ToolError(f"an item can't go into {skill}: it's gone when this task is over")
        filled[key] = value
    return filled


def _filled(text: str, key: str, skill: str) -> str:
    wrong = _MISSPELT.search(_MARK.sub("", text))
    if wrong and items():
        raise ToolError(f"write the mark exactly like [[item {items()[-1].number}]], not {wrong[0]}")
    parts, at = [], 0
    for m in _MARK.finditer(text):
        item, takes = get(int(m[1])), TAKES.get(skill, {}).get(key, set()) if skill else set(KINDS)
        if item.kind not in takes:
            raise ToolError(f"{m[0]} is a {item.kind}, and that can't go into the {key} of {skill}"
                            + (f": only {' or '.join(k for k in KINDS if k in takes)}" if takes else ""))
        if not takes & {"text"} and text.strip() != m[0]:
            raise ToolError(f"the {key} must be {m[0]} alone, with nothing around it")
        if item.stamp and _stamp(item.value) != item.stamp:
            raise ToolError(f"{Path(item.value).name} was changed since you took it. Look for it again first")
        parts += [text[at:m.start()], item]
        at = m.end()
    if not parts:
        return text
    parts = [p for p in (*parts, text[at:]) if p]
    taken = Taken("".join(p if isinstance(p, str) else p.text for p in parts))
    taken.parts = tuple(parts)
    return taken


TAKEN = " Taken from "


def within(args: dict) -> list[Item]:
    """The items that fill() put into these args."""
    return [p for v in args.values() if isinstance(v, Taken) for p in v.parts if isinstance(p, Item)]


def whence(carried: list[Item]) -> str:
    """For the question: where it comes from."""
    return f"{TAKEN}{' and '.join(dict.fromkeys(f'“{i.source}”' for i in carried))}." if carried else ""


def named(args: dict) -> dict:
    """The args with only the name of an item where its words are: for the log, the journal and the list of steps, which stay on the disk."""
    return {k: "".join(p if isinstance(p, str) else f"[{p.label or p.kind} from {p.source}]" for p in v.parts)
            if isinstance(v, Taken) and any(i.kind in WORDS for i in within({k: v})) else v for k, v in args.items()}


def must_ask(name: str, args: dict) -> bool:
    """Whether a step with something carried in it always asks: when it changes or sends something. compose too, for the
    page that it fills in gets the text."""
    return bool(within(args)) and (name == "compose" or tools.risk_of(name, args) != "read")


def rest_is_yours(args: dict, request: str) -> bool:
    """Whether everything around the items, like who gets them, is in your own words."""
    words = trust._flat(request)
    return all(isinstance(v, (Taken, bool)) or trust._said(v, words) for v in args.values())


def as_read(carried: list[Item]) -> list[dict]:
    """The items as something the AI read, for trust.py: a link inside one is not an address that the AI made up."""
    return [{"role": "tool", "others": True, "content": json.dumps({"data": i.text})} for i in carried]


def unchanged(carried: list[Item]) -> None:
    """After your yes, right before the step: what you saw is still what goes out, or a ToolError."""
    with _lock:
        mine = _held.get(_task(), {})
        gone = any(mine.get(i.number) is not i for i in carried)
    if gone:
        raise ToolError("what the user took isn't held any more, so nothing was done. Read it again if they still want it")
    for item in carried:
        if item.stamp and _stamp(item.value) != item.stamp:
            raise ToolError(f"{Path(item.value).name} was changed while the user was asked, so their yes doesn't count and nothing was done. "
                            "Tell them, and look for it again")


# ---- a part of it ---------------------------------------------------------------------------

def _once(words: str, text: str, start: int, what: str) -> re.Match:
    """The one place where these words are. Spaces, line breaks and capitals may differ, for the AI saw it on fewer lines."""
    # whole words and whole numbers: "299" isn't in "1,299.00"
    look = r"(?<![A-Za-z0-9])(?<!\d[.,])" + r"\s+".join(map(re.escape, words.split())) + r"(?![A-Za-z0-9])(?![.,]\d)"
    found = list(re.finditer(look, text[start:], re.I)) if words.strip() else []
    if len(found) != 1:
        raise ToolError(f"“{words}” is {'not in it' if not found else f'in it {len(found)} times'}{what}. "
                        + ("Use words that are really there, or ask the user" if not found else "Give more of the words around it"))
    return found[0]


@tools.tool("Take an exact part of an [[item]] you read, to hand that on. Gives a new item.",
            {"item": {"type": "integer"}, "start": tools._str("Its first words, exactly"),
             "end": tools._str("Its last words, exactly; empty: only the start words")}, ["item", "start"],
            describe=lambda a: "taking a part of what I read", risk="read")
def hold_part(item: int, start: str, end: str = "") -> str:
    whole = get(item)
    if whole.kind in FILES:
        raise ToolError(f"[[item {item}]] is a {whole.kind}: only words have parts")
    text = whole.text
    first = _once(start, text, 0, "")
    last = first.end() + _once(end, text, first.end(), " after the start").end() if end.strip() else first.end()
    if whole.kind == "table":  # whole rows, from the one with the start to the one with the end
        a, b = (text[:at].count("\n") for at in (first.start(), last))
        return line(keep("table", whole.value[a:b + 1], whole.label, whole.source))
    part = text[first.start():last]
    return line(keep("link" if re.fullmatch(r"https?://\S+", part) else "text", part, whole.label, whole.source))


# ---- a picture or a file into an app ----------------------------------------------------------

def _prepare_put(a: dict) -> dict:
    path, win = filework.find(a["file"]), tools.find_window_soon(a["window"])
    if tools.is_terminal(win):
        raise ToolError("that's a terminal, and it takes no files")
    return {"window": a["window"], "file": str(path), "win": win, "to": tools._chat_in(win) if tools._messenger(win) else "", "stamp": _stamp(str(path))}


def _putting(a: dict) -> str:
    win, size = a.get("win"), a.get("stamp")
    who = f", to “{a['to']}”" if a.get("to") else " (I can't see which chat is open, so check it first)" if win and tools._messenger(win) else ""
    return (f"putting the file {Path(a.get('file', '')).name}{f' ({max(1, size[0] // 1024)} KB)' if size else ''} "
            f"into “{tools.shown_as(win) if win else a.get('window', '')}”{who}")


@tools.tool("Paste a picture or file into an open app's window, where its cursor is. In a chat the user then presses Send. "
            "For WhatsApp use send_file.",
            {"window": tools._str("App or part of the window title"), "file": tools._str("File name or full path")}, ["window", "file"],
            describe=_putting, risk="sensitive", prepare=_prepare_put)
def put_file(window: str, file: str, win=None, to: str = "", stamp: tuple[int, int] | None = None) -> str:
    path, nothing = Path(file), "pasted nothing"
    with driving.hands(f"putting {path.name} into {tools._app_name(win)}"):
        tools.your_window_first(win, nothing)
        if tools._messenger(win) and tools._chat_in(win) != to:
            raise ToolError(f"another chat is open now, so I {nothing}")
        tools._check_box(win)
        if _stamp(file) != stamp:
            raise ToolError(f"{path.name} was changed after the user said yes to it, so I {nothing}. Call this again to ask about the new one")
        with tools._borrowed_clipboard():
            winapi.copy_file(file)
            tools._still_in_front(win, nothing)
            if winapi.modifier_held():
                raise ToolError(f"a Ctrl, Shift, Alt or Windows key is being held down, so I {nothing}")
            winapi.press("ctrl", "v")
            time.sleep(1)  # apps read the clipboard a moment after the key press, and a file takes longer than words
        verify.later(lambda: None)  # shortcut: no app says that it took a file; look at the window when one does
    return f"Pasted {path.name} into {tools._app_name(win)}. Nothing was sent by me: the user should look at it there."
