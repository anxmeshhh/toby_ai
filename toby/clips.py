"""Clipboard history and snippets: "the address I copied this morning", "copy my bank details snippet".

The history is off until you turn it on in /settings. It stays on this PC, encrypted by Windows, for a
week. Never kept: what an app marks as private, anything from a password manager or a private browser
window, and text that looks like a password, a key, a card number or a sign-in code. Turning it off
wipes it. The AI sees only the few lines that match when you ask for something.

Snippets are texts you save by name. They work with the history off, and stay until you delete them.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time

from . import buddy, config, private, rewind, semantic, tools, uia, winapi
from .tools import ToolError

log = logging.getLogger("toby.clips")
HISTORY, SNIPPETS = config.HOME / "clips.bin", config.HOME / "snippets.bin"
KEEP, KEEP_DAYS, LONGEST = 200, 7, 10_000  # longer texts aren't kept: half a text would be a trap
EVERY = 0.5  # seconds between looks at Windows' "something was copied" counter
FOUND, SHOWN = 5, 160

_lock = threading.RLock()
_seen: int | None = None  # the counter when Toby last looked; None = not watching
_new: int | None = None  # a copy that may still be going on


def _load(path) -> list | dict | None:
    """What's saved, or None when there's nothing."""
    if not path.exists():
        return None
    try:
        return json.loads(rewind._dpapi(rewind._crypt32.CryptUnprotectData, path.read_bytes()))
    except (OSError, ValueError):
        raise ToolError(f"I can't read {path.name} any more, so I left it alone") from None


def _save(path, what: list | dict) -> None:
    config.ensure_home()
    new = path.with_suffix(".new")
    new.write_bytes(rewind._dpapi(rewind._crypt32.CryptProtectData, json.dumps(what).encode()))
    new.replace(path)


# ---- the history: [number, when, app, text], oldest first ------------------------------------------

def _history() -> list[list]:
    return [c for c in _load(HISTORY) or [] if time.time() - c[1] < KEEP_DAYS * 86400]


def _is_card(text: str) -> bool:
    digits = re.sub(r"[ -]", "", text)
    if not re.fullmatch(r"[0-9]{13,19}", digits):
        return False
    doubled = [int(d) * (1 + i % 2) for i, d in enumerate(reversed(digits))]
    return sum(d // 10 + d % 10 for d in doubled) % 10 == 0


KEY = re.compile(r"\b(?:sk-|gsk_|gh[pousr]_|github_pat_|xox[a-z]-|AKIA|AIza|eyJ)[\w-]{12,}")


def looks_secret(text: str) -> bool:
    """A password, key, card number or sign-in code. A guess: an ordinary word used as a password gets through."""
    t = text.strip()
    if re.fullmatch(r"\d{3}[ -]?\d{3}|\d{4,8}", t) or _is_card(t) or "PRIVATE KEY-----" in t:
        return True
    if KEY.search(t):
        return True
    if re.search(r"\s", t) or not 8 <= len(t) <= 200 or re.match(r"\w+://|www\.|[A-Za-z]:\\|[\w.+-]+@[\w-]+\.\w", t):
        return False
    mixed = sum(bool(re.search(kind, t)) for kind in ("[a-z]", "[A-Z]", "[0-9]", r"[!@#$%^&*?+=~]"))
    return mixed == 4 or (mixed >= 2 and bool(re.search(r"[!@#$%^&*?+=~]", t)) and bool(re.search("[0-9]", t))) or (
        mixed == 3 and len(t) >= 20 and not re.search(r"[._\\/-]", t))


def _private(exe: str, title: str, cfg: dict) -> bool:
    return rewind._excluded(exe, title, cfg) or bool(rewind.PRIVATE.search(title))


def look(cfg: dict) -> None:
    """Keep what was just copied, once the counter has stood still for one look."""
    global _seen, _new
    if not cfg.get("clipboard_history") or private.on():
        _seen = None
        return
    count = winapi.clipboard_count()
    if _seen is None:  # what you copied before turning it on isn't kept
        _seen = count
    if count == _seen:
        return
    if count != _new:
        _new = count
        return
    if not tools._hands.acquire(blocking=False):  # Toby itself is using the clipboard and will put it back
        return
    try:
        if count != winapi.clipboard_count():
            return
        _seen = count
        text, owner, secret = winapi.copied()
    finally:
        tools._hands.release()
    front = winapi.window(winapi.front())
    if secret or not text.strip() or len(text) > LONGEST or not (front and front.exe) or looks_secret(text):
        return
    if _private(front.exe, front.title, cfg) or (owner and _private(owner, "", cfg)) or uia.private(front.hwnd, front.exe):
        return
    with _lock:
        if not cfg.get("clipboard_history"):  # turned off, and wiped, meanwhile
            return
        clips = _history()
        number = clips[-1][0] + 1 if clips else 1
        clips = [c for c in clips if c[3] != text] + [[number, time.time(), tools._app_name(front), text]]
        _save(HISTORY, clips[-KEEP:])


def skip() -> None:
    """What's on the clipboard now was put back by Toby: it isn't something you copied."""
    global _seen
    if _seen is not None:
        _seen = winapi.clipboard_count()


def start(cfg: dict) -> None:
    def loop():
        tidied = 0.0
        while True:
            try:
                look(cfg)
                if time.time() - tidied > 3600:  # old copies go, also when nothing new is copied
                    tidied = time.time()
                    with _lock:
                        if HISTORY.exists():
                            _save(HISTORY, _history())
            except Exception as exc:  # another app is holding the clipboard, or a full disk
                log.info("clipboard history: %s", type(exc).__name__)
            time.sleep(EVERY)

    threading.Thread(target=loop, daemon=True, name="toby-clips").start()


def wipe() -> None:
    with _lock:
        HISTORY.unlink(missing_ok=True)
        HISTORY.with_suffix(".new").unlink(missing_ok=True)


def turn(on: bool, cfg: dict) -> None:
    with _lock:
        cfg["clipboard_history"] = on
        if not on:
            wipe()


def _short(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= SHOWN else line[:SHOWN] + "…"


def _best(words: str, clips: list[list]) -> list[list]:
    """The closest by meaning; without the model, the ones with the most of your words."""
    try:
        texts = [f"{c[2]}: {c[3][:400]}" for c in clips]
        scores = semantic.embed(texts) @ semantic.embed([words])[0]
    except semantic.SemanticUnavailable:
        asked = set(re.findall(r"\w+", words.lower()))
        scores = [len(asked & set(re.findall(r"\w+", f"{c[2]} {c[3]}".lower()))) for c in clips]
    return [c for _, _, c in sorted(((s, c[0], c) for s, c in zip(scores, clips)), reverse=True)[:FOUND]]


def _find(words: str) -> str:
    clips = _history()
    if not clips:
        raise ToolError("nothing has been kept yet" if config.load().get("clipboard_history") else
                        "clipboard history is off; the user can turn it on in /settings")
    found = _best(words, clips) if words.strip() else clips[:-FOUND - 1:-1]
    return "\n".join(f"{n}. {time.strftime('%a %d %b %H:%M', time.localtime(when))}, in {app}: {_short(text)}"
                     for n, when, app, text in found)


# ---- snippets: {name: text} --------------------------------------------------------------------------

def _snippet(name: str, snippets: dict) -> str:
    """The saved name you mean."""
    wanted = name.strip().lower().removeprefix("my ").removesuffix(" snippet")
    close = [n for n in snippets if n == wanted] or [n for n in snippets if wanted and wanted in n]
    if len(close) != 1:
        raise ToolError((f"several snippets match: {', '.join(close)}" if close else f"there is no snippet '{name}'")
                        + (f". Saved: {', '.join(snippets)}" if snippets and not close else ""))
    return close[0]


def _set_snippet(name: str, text: str | None) -> None:
    """Save it, or delete it (None). Can be undone."""
    snippets = _load(SNIPPETS) or {}
    before = snippets.pop(name, None)
    _save(SNIPPETS, snippets if text is None else {**snippets, name: text})

    def back():
        with _lock:
            now = _load(SNIPPETS) or {}
            if now.pop(name, None) != text:
                raise ToolError(f"the snippet '{name}' was changed again since")
            _save(SNIPPETS, now if before is None else {**now, name: before})

    buddy.can_undo(back)


LINES = {"find": "looking through what you copied", "copy": "putting an earlier copy back on the clipboard",
         "clear": "clearing your clipboard history", "save_snippet": "saving the snippet",
         "copy_snippet": "copying the snippet", "list_snippets": "looking up your snippets",
         "delete_snippet": "deleting the snippet"}


def _line(a: dict) -> str:
    line = LINES.get(a.get("action"), "using your clipboard history")
    return f"{line} '{a.get('name', '')}'" if line.endswith("the snippet") else line


@tools.tool("Clipboard history (things copied earlier) and saved text snippets. find lists numbered copies; copy puts "
            "one back on the clipboard.",
            {"action": {"type": "string", "enum": list(LINES)},
             "words": tools._str("find: what it was about; empty: the latest"), "number": {"type": "integer"},
             "name": tools._str("Snippet name"), "text": tools._str("Snippet text; empty: what's copied now")},
            ["action"], describe=_line, risk="read",
            confirm=lambda a: {"clear": "sensitive", "find": "read", "list_snippets": "read"}.get(a.get("action"), "write"))
def clips(action: str, words: str = "", number: int = 0, name: str = "", text: str = "") -> str:
    with _lock:
        if action == "find":
            return _find(words)
        if action == "copy":
            for n, _, _, kept in _history():
                if n == number:
                    tools.clipboard("write", kept)
                    return "it's on the clipboard, ready to paste"
            raise ToolError(f"there is no copy number {number}; find it first")
        if action == "clear":
            wipe()
            return "cleared the clipboard history. Snippets are still there"
        if action == "save_snippet":
            name = name.strip().lower().removesuffix(" snippet")
            text = text or winapi.get_clipboard()
            if not name or not text.strip():
                raise ToolError("a snippet needs a name and a text")
            _set_snippet(name, text)
            return f"saved the snippet '{name}' ({len(text)} characters)"
        snippets = _load(SNIPPETS) or {}
        if action == "list_snippets":
            return "\n".join(f"- {n}: {_short(t)}" for n, t in snippets.items()) or "no snippets saved yet"
        name = _snippet(name, snippets)
        if action == "delete_snippet":
            _set_snippet(name, None)
            return f"deleted the snippet '{name}'"
        tools.clipboard("write", snippets[name])
        return f"the snippet '{name}' is on the clipboard, ready to paste"
