"""Keep an eye on it: "tell me when the download finishes / Sam writes / the price drops below 2000".

Each kind of watch is a function that looks at how things are now and returns
(what, check, seconds between checks). `check()` returns what to say once it has
happened, or None. (No check: it's true already, and `what` says so.) The engine is tasks.Watches; Toby stays silent until then.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

import psutil

from . import config, tasks, tools
from .tools import ToolError

PARTIAL = (".crdownload", ".part", ".partial", ".opdownload", ".download")  # browsers' unfinished downloads
STALE = 10 * 60  # an unfinished download nobody wrote to for this long was abandoned
PAGE_EVERY = 5 * 60  # polite to websites
MAX_PAGE = 2_000_000  # bytes
NUMBER = r"\d(?:[\d.,\u00a0\u202f']*\d)?"
CURRENCY = r"(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)"
MOST = 20  # watches at once


# ---- downloads and files ---------------------------------------------------------------

def _stat(path: Path) -> os.stat_result | None:
    try:
        return path.stat()
    except OSError:
        return None  # gone, or locked right now


def running_downloads(folder: Path) -> list[Path]:
    """Unfinished downloads in this folder that something is still writing to."""
    try:
        found = [p for p in folder.iterdir() if p.suffix.lower() in PARTIAL]
    except OSError:
        return []
    return [p for p in found if (s := _stat(p)) and time.time() - s.st_mtime < STALE]


def _files(folder: Path) -> dict[str, int]:
    return {p.name: s.st_size for p in folder.iterdir()
            if p.suffix.lower() not in PARTIAL and (s := _stat(p)) and p.is_file()}


def _downloads(folder: Path):
    going = running_downloads(folder)
    if not going:
        raise ToolError(f"nothing is downloading in {folder} right now")
    before = _files(folder)

    def check():
        if any(p.exists() for p in going):
            return None
        new = [name for name, size in _files(folder).items() if before.get(name) != size]
        return f"Download finished: {', '.join(new[:3])}" if new else "The download stopped, but I don't see a finished file."

    return "the download", check, 5


def _file(path: Path):
    last = [-1]

    def check():
        s = _stat(path)
        size = s.st_size if s and not path.is_dir() else 0
        done = size > 0 and size == last[0]  # the same twice in a row: nothing is writing to it any more
        last[0] = size
        return f"{path.name} is ready." if done else None

    return path.name, check, 5


def _watch_file(target: str):
    path = tools._resolve(target or "downloads")
    if not path.is_absolute():
        path = (tools.known_folder("downloads") or Path.home()) / path
    if path.is_dir():
        return _downloads(path)
    if not path.parent.is_dir():
        raise ToolError(f"there is no folder {path.parent}")
    return _file(path)


# ---- programs --------------------------------------------------------------------------

def _watch_app(target: str):
    q = tools._normal(target)
    wanted = tools.PROCESS_NAMES.get(q, q).lower().removesuffix(".exe")
    if not wanted:
        raise ToolError("which program?")
    running = [p for p in psutil.process_iter(["name"])
               if (p.info["name"] or "").lower().removesuffix(".exe") == wanted.replace(" ", "")]
    if not running:
        raise ToolError(f"'{target}' doesn't seem to be running")
    # is_running() also compares start times, so a new program that got the same id doesn't count
    return f"{target} to close", lambda: None if any(p.is_running() for p in running) else f"{target} has finished.", 5


# ---- web pages -------------------------------------------------------------------------

def _get(url: str) -> str:
    if not re.match(r"https?://", url, re.I):
        url = "https://" + url
    try:
        with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Toby)"}), timeout=15) as answer:
            charset = answer.headers.get_content_charset() or "utf-8"
            return answer.read(MAX_PAGE).decode(charset, "replace")
    except (OSError, ValueError, LookupError) as exc:  # includes HTTP errors
        raise ToolError(f"the page didn't open ({getattr(exc, 'code', '') or type(exc).__name__})") from None


def _lines(page: str) -> list[str]:
    from .connectors.gmail import PageText

    parser = PageText()
    parser.feed(page)
    parser.close()
    return [line for line in (" ".join(raw.split()) for raw in "".join(parser.out).splitlines()) if line]


def _number(text: str) -> float:
    """"1,99,999.50" and "1.999,50" → a number. The last separator is a decimal point only before 1-2 digits."""
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", text)
    return float(re.sub(r"\D", "", m.group(1)) + "." + (m.group(2) or "0"))


def _price(page: str) -> float | None:
    """The page's own price tag for shops and search engines if it has one, else the first amount with a currency."""
    for pattern in (rf'"(?:price|lowPrice)"\s*:\s*"?({NUMBER})',
                    rf'(?:product:price:amount|itemprop=["\']price["\'])[^>]*?content=["\']({NUMBER})'):
        for m in re.finditer(pattern, page):
            if price := _number(m.group(1)):  # 0 is a placeholder the page fills in later
                return price
    text = "\n".join(_lines(page))
    m = re.search(rf"{CURRENCY}\s*({NUMBER})|({NUMBER})\s*(?:€|EUR)", text)
    return _number(m.group(1) or m.group(2)) if m else None


def _watch_price(target: str, below: float | None, above: float | None):
    def hit(price):
        return (below is not None and price < below) or (above is not None and price > above)

    price = _price(_get(target))
    if price is None:
        raise ToolError("I can't find a price on that page (some shops only show it to a real browser)")
    if hit(price):
        return f"no need to wait: the price is {price:,.2f} already", None, 0
    goal = f"below {below:,g}" if below is not None else f"above {above:,g}"

    def check():
        now = _price(_get(target))
        if now is None:
            raise ToolError("the price disappeared from the page")
        return f"The price is now {now:,.2f}: {target}" if hit(now) else None

    return f"the price to go {goal} (now {price:,.2f})", check, PAGE_EVERY


def _watch_page(target: str):
    def lines():
        # numbers don't count: clocks, view counts and "3 minutes ago" change on every visit
        return {re.sub(r"\d+", "#", line): line for line in _lines(_get(target))}

    before = lines()
    if not before:
        raise ToolError("that page has no text I can read without a real browser")

    def check():
        now = lines()
        new = [line for key, line in now.items() if key not in before]
        if not new and len(now) == len(before):
            return None
        return f"{target} changed" + (f": {new[0][:120]}" if new else ".")

    return f"{target} to change", check, PAGE_EVERY


# ---- mail ------------------------------------------------------------------------------

def _watch_mail(target: str):
    from .connectors import gmail, google

    sender = re.sub(r"[^\w@.+ -]", " ", target).strip()
    if not sender:
        raise ToolError("whose mail should I watch for?")
    since = int(time.time())

    def look() -> list[dict]:
        if "gmail_search" not in tools.TOOLS:
            raise ToolError("Gmail isn't connected. The user can run: toby connect gmail")
        if tools.permission("gmail_search", config.load()) != "auto":  # watching can't ask each time it looks
            raise ToolError("Gmail search must be on Auto in Permissions for me to watch your mail")
        return google.api("gmail", "GET", gmail.API + "messages",
                          {"q": f"from:({sender}) after:{since}", "maxResults": 1}).get("messages", [])

    look()  # so a problem shows up now, not in two minutes

    def check():
        return f"{target} wrote to you: {gmail.subject(found[0]['id'])}" if (found := look()) else None

    return f"mail from {target}", check, 120


# ---- the tool --------------------------------------------------------------------------

def _describe(a: dict) -> str:
    return {"list": "checking what I'm watching", "stop": f"no longer watching {a.get('target') or 'anything'}"}.get(
        a.get("action"), f"keeping an eye on {a.get('target') or 'the download'}")


@tools.tool("Tell the user later, once, when a download or file is finished, a program closes, a web page changes, a "
            "price passes a limit or someone mails them.",
            {"action": {"type": "string", "enum": ["start", "list", "stop"]},
             "kind": {"type": "string", "enum": ["file", "app", "page", "price", "mail"]},
             "target": tools._str("File (default: running downloads), program, URL or sender; for stop: a word of it "
                                  "or 'all'"),
             "below": {"type": "number"}, "above": {"type": "number"}}, ["action"],
            describe=_describe, risk="read")
def watch(action: str, kind: str = "file", target: str = "", below: float | None = None,
          above: float | None = None) -> str:
    going = tasks.watches.active()
    if action == "list":
        return "watching: " + "; ".join(w.what for w in going) if going else "not watching anything"
    if action == "stop":
        ended = [w.what for w in going if target.lower() in ("", "all") or target.lower() in w.what.lower()]
        if len(ended) > 1 and target.lower() != "all":
            raise ToolError(f"which one? {'; '.join(ended)}. Or say all")
        for w in going:
            if w.what in ended:
                tasks.watches.cancel(w.id)
        return f"stopped watching {'; '.join(ended)}" if ended else "I wasn't watching that"
    if len(going) >= MOST:
        raise ToolError(f"I'm already watching {MOST} things; stop one first")
    if kind in ("app", "page", "price") and not target.strip():
        raise ToolError("need a target to watch")
    if kind == "price":
        if below is None and above is None:
            raise ToolError("need below or above, the price to wait for")
        what, check, every = _watch_price(target, below, above)
    else:
        what, check, every = {"file": _watch_file, "app": _watch_app, "page": _watch_page,
                              "mail": _watch_mail}[kind](target)

    if not check:
        return what

    def unless_off():
        return None if tools.permission("watch", config.load()) == "off" else check()

    # buddy: route through buddy.notify(asked=True) once B1 is merged
    tasks.watches.add(what, unless_off, every, lambda said: tools.notify(said))
    return f"watching {what}. I'll say it once when it happens (only while Toby is running)"
