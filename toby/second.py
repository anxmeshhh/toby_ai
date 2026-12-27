"""Toby's second brain: an AI model on this PC, run by Ollama (ollama.com). Free, no daily limit, no internet.

    Smart      ─► Groq, as always
    Unlimited  ─► the model on this PC
    Auto       ─► Groq, and this PC while Groq's limit or the internet is gone (brain._send decides)

It only ever talks to Ollama on this PC, never to another address. Ollama can also list "cloud" models, which send
your words to the internet: those are left out everywhere. The answers have the shape of Groq's, so the rest of the
brain doesn't notice who answered.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import subprocess
import threading
import time
from types import SimpleNamespace

import psutil

from . import buddy, tasks, winapi

log = logging.getLogger("toby.second")

HOST, PORT = "127.0.0.1", 11434
# Good at calling skills, small enough for a normal PC. The first one that is here is used, until you pick one.
SUGGESTED = {"qwen3.5:4b": 3.3e9, "qwen3:4b-instruct": 2.5e9, "granite4.1:3b": 2.1e9, "qwen3.5:9b": 6.6e9}
CONTEXT = 8192  # tokens it reads and writes at once. Ollama's own 4096 would silently cut off Toby's rules or skills
PATIENCE = 180  # seconds without a word: it may still be loading, or busy with another task
FRESH = 5  # seconds a look at Ollama counts
ROOM = 1.5e9  # bytes of memory a model needs next to its own size, to hold CONTEXT
SPARE = 3e9  # bytes of the PC's normal memory that stay free for everything else
KEEP = 300  # quiet seconds until the model leaves the memory
DOWNLOAD = "https://ollama.com/download"

TOO_LITTLE = "There's too little memory free for the brain on this PC, and it would make everything slow. Close something big, then ask me again."

_seen: tuple[float, list[dict] | None] = (0.0, [])  # when, and what look() found then


class Refused(Exception):
    """It can't answer now. The message is what Toby says."""


@contextlib.contextmanager
def _ollama(method: str, path: str, body: dict | None = None, patience: float = 5):
    """Ollama's open answer. http.client, because it never goes through a proxy."""
    line = http.client.HTTPConnection(HOST, PORT, timeout=patience)
    try:
        line.request(method, path, json.dumps(body) if body else None, {"Content-Type": "application/json"})
        answer = line.getresponse()
        if answer.status != 200:
            raise Refused(_in_words(answer.read().decode("utf-8", "replace")))
        yield answer
    except TimeoutError:
        raise Refused("The brain on this PC took too long to answer.") from None
    except (ValueError, AttributeError):  # not the JSON it should be
        log.warning("a broken answer from Ollama", exc_info=True)
        raise Refused("The brain on this PC sent a broken answer. Ask me again.") from None
    except (OSError, http.client.HTTPException):
        raise Refused("The brain on this PC isn't running. Start Ollama from the Start menu.") from None
    finally:
        line.close()


def _parts(answer):
    """Ollama sends one JSON object per line while it works."""
    for line in answer:
        part = json.loads(line)
        if part.get("error"):
            raise Refused(_in_words(part["error"]))
        yield part


def _in_words(error: str) -> str:
    log.warning("Ollama: %s", error[:500])
    if "does not support tools" in error:
        return "That model on this PC can't use my skills. Pick another one on the Config tab."
    if "not found" in error:
        return "That model isn't on this PC any more. Pick another one on the Config tab."
    if "more system memory" in error or "out of memory" in error:
        return TOO_LITTLE
    if "no space" in error or "not enough space" in error:
        return "There isn't enough free disk space."
    if "dial tcp" in error or "no such host" in error:
        return "Ollama can't reach the internet."
    return "The brain on this PC ran into a problem. Run  toby logs  to see what."


# ---- which models are here ------------------------------------------------------------

def graphics() -> tuple[float, float]:
    """(all, free) bytes of memory on the graphics card."""
    # shortcut: only NVIDIA cards tell this so easily; another one counts as none, so big models are called too big sooner
    try:
        said = subprocess.run(["nvidia-smi", "--query-gpu=memory.total,memory.free", "--format=csv,noheader,nounits"],
                              capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW).stdout
        total, free = said.splitlines()[0].split(b",")
        return int(total) * 2 ** 20, int(free) * 2 ** 20
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError):
        return 0, 0


def look(fresh: float | None = None) -> list[dict] | None:
    """The models on this PC and the suggested ones: {"name", "size", "here", "fits"}. None when Ollama isn't running;
    finding that out can take 2 seconds."""
    global _seen
    if time.time() - _seen[0] > (FRESH if fresh is None else fresh):
        try:
            with _ollama("GET", "/api/tags") as answer:
                here = {m["name"]: m["size"] for m in json.load(answer)["models"]
                        if not m.get("remote_host") and not m["name"].endswith("cloud")}
        except (Refused, KeyError):
            _seen = time.time(), None
        else:
            # what the graphics card can't hold goes to the normal memory, which is slow: a quarter of that at most
            most = graphics()[0] + psutil.virtual_memory().total / 4
            _seen = time.time(), [{"name": n, "size": size, "here": n in here, "fits": size + ROOM <= most}
                                  for n, size in {**here, **{n: s for n, s in SUGGESTED.items() if n not in here}}.items()]
    return _seen[1]


_looking = threading.Lock()


def peek() -> list[dict] | None:
    """What the last look found, at once, for the screen. An old one is done again in the background. [] before the first."""
    def again() -> None:
        with _looking:
            look()

    if time.time() - _seen[0] > FRESH and not _looking.locked():
        threading.Thread(target=again, daemon=True, name="toby-second-look").start()
    return _seen[1]


def chosen(cfg: dict, models: list[dict] | None) -> str:
    """The model to use: yours, else the first suggested one that is here. "" if there is none."""
    here = {m["name"] for m in models or [] if m["here"]}
    return next((n for n in (cfg["second_model"], *SUGGESTED) if n in here), "")


getting: dict = {}  # {"name", "percent"} of the model that is on its way, and "stop" once you want that


def get(name: str) -> None:
    """Download a model, in the background. One at a time."""
    if not getting:
        getting.update(name=name, percent=0)
        threading.Thread(target=_get, args=(name,), daemon=True, name="toby-second-get").start()


def stop() -> None:
    getting["stop"] = True  # what is here already stays, so the next Get goes on from there


def _get(name: str) -> None:
    files, news = {}, f"I couldn't get {name}. The download stopped halfway, so try again."
    try:
        with _ollama("POST", "/api/pull", {"model": name}, PATIENCE) as answer:
            for part in _parts(answer):
                if getting.get("stop"):
                    news = ""
                    break
                if part.get("total"):
                    files[part.get("digest")] = part.get("completed", 0), part["total"]
                    # its small files are named later than the big one: with its known size the number doesn't jump back
                    whole = max(sum(t for _, t in files.values()), SUGGESTED.get(name, 0))
                    getting["percent"] = min(99, int(sum(d for d, _ in files.values()) * 100 / whole))
                if part.get("status") == "success":
                    news = f"{name} is here. I can think on this PC now."
    except Refused as exc:
        news = f"I couldn't get {name}. {exc}"
    look(0)
    getting.clear()
    if news:
        buddy.notify(news, "brain", asked=True)


def remove(name: str) -> None:
    """Delete a model from this PC, in the background."""
    def gone() -> None:
        try:
            with _ollama("DELETE", "/api/delete", {"model": name}, 30):
                pass
        except Refused as exc:
            buddy.notify(f"I couldn't remove {name}. {exc}", "brain", asked=True)
        look(0)

    threading.Thread(target=gone, daemon=True, name="toby-second-remove").start()


# ---- light on the PC ------------------------------------------------------------------

_used = ("", 0.0)  # the model that answered last, and when


def _full_screen() -> bool:
    front = winapi.front_window()
    return bool(front and front.full_screen)


def make_room(model: str) -> None:
    """Before every answer: raises Refused when the model would be in the way of a game, or of the PC itself."""
    if not model:
        raise Refused("There's no brain on this PC yet. Pick one on the Config tab." if look() is not None else
                      "The brain on this PC isn't running. Start Ollama, or get it on the Config tab.")
    if _full_screen():
        _leave()
        raise Refused("You're in full screen, so I leave the graphics card to that. Ask me again when you're out of it.")
    with _ollama("GET", "/api/ps") as answer:
        loaded = json.load(answer).get("models") or []
    if any(m["name"] == model for m in loaded):
        return
    size = next((m["size"] for m in look() or [] if m["name"] == model), 0)
    on_card = sum(m.get("size_vram", 0) for m in loaded)  # Ollama takes a quiet model out for the next one
    free = psutil.virtual_memory().available + sum(m.get("size", 0) for m in loaded) - on_card
    if size + ROOM - graphics()[1] - on_card > max(0, free - SPARE):
        raise Refused(TOO_LITTLE)


def _leave() -> None:
    """Take the model out of the memory now, if it may still be there."""
    global _used
    model, when = _used
    _used = "", 0.0
    if model and time.time() - when < KEEP:
        try:
            with _ollama("POST", "/api/chat", {"model": model, "messages": [], "keep_alive": 0}):
                pass
        except Refused:  # Ollama is gone, and the model with it
            pass


def tick() -> None:
    """Every second, from the bar: a game that starts gets the graphics card at once."""
    if _used[0] and _full_screen():
        threading.Thread(target=_leave, daemon=True, name="toby-second-leave").start()


# ---- one answer -----------------------------------------------------------------------

def create(model: str, messages: list[dict], max_tokens: int, temperature: float = 0.3, tools: list | None = None, **_):
    """One answer, asked for and given back like Groq's. Raises Refused."""
    global _used
    task, _used = tasks.current(), (model, time.time())
    said, calls, end = "", [], {}
    with _ollama("POST", "/api/chat", {
            "model": model, "messages": _for_ollama(messages), "tools": tools or [], "stream": True, "think": False, "keep_alive": KEEP,
            "options": {"num_ctx": CONTEXT, "num_predict": max_tokens, "temperature": temperature}}, PATIENCE) as answer:
        for part in _parts(answer):
            if task and task.cancelled.is_set():
                raise Refused("Cancelled.")  # closing the line makes Ollama stop too
            message, end = part.get("message", {}), part
            said += message.get("content") or ""
            calls += [c["function"] for c in message.get("tool_calls") or []]
    _used = model, time.time()
    if not end.get("done"):
        raise Refused("The brain on this PC stopped halfway. Ask me again.")
    calls = [SimpleNamespace(id=f"pc_{time.time_ns()}_{n}", type="function", function=SimpleNamespace(
        name=c["name"], arguments=json.dumps(c.get("arguments") or {}, ensure_ascii=False))) for n, c in enumerate(calls)]
    read, wrote = end.get("prompt_eval_count", 0), end.get("eval_count", 0)
    why = "tool_calls" if calls else "length" if end.get("done_reason") == "length" else "stop"
    return SimpleNamespace(
        choices=[SimpleNamespace(on_pc=True, message=SimpleNamespace(content=said, tool_calls=calls or None), finish_reason=why)],
        usage=SimpleNamespace(total_tokens=read + wrote, prompt_tokens=read, completion_tokens=wrote))


def _for_ollama(messages: list[dict]) -> list[dict]:
    """The same conversation the way Ollama wants it: arguments as an object, and a result with its skill's name."""
    names, out = {}, []
    for m in messages:
        new = {"role": m["role"], "content": m["content"]}
        if m.get("tool_calls"):
            new["tool_calls"] = []
            for c in m["tool_calls"]:
                names[c["id"]] = c["function"]["name"]
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                except ValueError:
                    args = {}
                new["tool_calls"].append({"function": {"name": names[c["id"]], "arguments": args if isinstance(args, dict) else {}}})
        if m["role"] == "tool":
            new["tool_name"] = names.get(m["tool_call_id"], "")
        out.append(new)
    return out
