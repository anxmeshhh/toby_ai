"""Gets better quietly: a job that worked becomes a recipe, so next time it needs no AI.

    you: "open spotify and put chrome on the left"
         → the AI works out two steps, both work          → saved, with your words as the trigger
    you: the same request, another day
         → the two steps run right away, through Permissions as always

Only jobs that mean the same thing every time are saved. Nothing about "today", "it" or
"the second one", nothing where the answer is something Toby looked up, and no text the
AI wrote itself. When in doubt, no recipe: a wrong one is worse than one more AI call.
One step ("close notepad") is saved too, unless the AI's answer told you more than that step.

If a step fails, the AI finishes the job. After two failures a recipe is retired. Asking
the same again right away means it wasn't what you wanted, so then the AI does it afresh.

"No, I meant the other one" is kept too, with the request it was about: next time the AI is told, and the old recipe is gone.
"""

from __future__ import annotations

import json
import re
import threading
import time

from . import buddy, carry, config, polite, private, tasks, tools, verify

RECIPES_FILE = config.HOME / "recipes.json"
FIXES_FILE = config.HOME / "corrections.json"  # {key: {"text", "said": your correction, "did": what was right then}}
KEEP = 100
RETIRE = 2  # failures
AGAIN = 120  # seconds; the same request within this isn't a routine, something was wrong

# These do the same thing every time. Tools that send, delete or run commands are never replayed.
ACTS = {"open_app", "close_app", "open_web", "open_path", "vscode_open", "window_control", "window_setup",
        "media_keys", "set_timer", "compose"}
LOOKUPS = {"find_files", "search_knowledge"}  # not needed again once they led to a file
WORDS = {"body", "subject", "text", "label", "start", "end", "name", "query"}  # must be words you said
PLACES = {"path", "target", "project"}  # must be said by you, or found by a lookup in the same job
UNSTABLE = re.compile(
    r"\b(it|its|that|this|these|those|them|they|he|she|him|her|there|here|again|same|other|another|one|ones|both|more"
    r"|instead|first|second|third|latest|newest|oldest|last|recent|recently|current|today|tonight|tomorrow"
    r"|rest|remaining|continue|go on|carry on|yesterday|(mon|tues|wednes|thurs|fri|satur|sun)day)\b")
LOOKS = {"whats_playing", "list"}  # actions whose result is the answer itself
# one step can't be all of these: a question, a second job, or words that lean on what was said before ("chrome too")
MORE_THAN_A_STEP = re.compile(r"\b(what|who|whose|when|where|which|why|how|tell|say|explain|and|then|also|too|well)\b")
MINUTES = re.compile(r"(\d+(?:\.\d+)?)[ -]?m(?:in(?:ute)?s?)?\b", re.I)
FILLER = {"please", "the", "a", "an", "my", "and", "then", "also", "can", "could", "you", "for", "me", "now", "just"}

_lock = threading.Lock()


def saved() -> dict[str, dict]:
    """{key: {"text", "steps": [[tool, args]], "worked", "failed", "last"}}"""
    return {k: v for k, v in config.cached_json(RECIPES_FILE).items() if isinstance(v, dict) and v.get("steps")}


def _save(data: dict[str, dict]) -> None:
    newest = sorted(data, key=lambda k: data[k]["last"])[-KEEP:]
    config.write_file(RECIPES_FILE, json.dumps({k: data[k] for k in newest}, indent=1, ensure_ascii=False))


def _words(text: str) -> list[str]:
    return re.findall(r"[\w+#%.:\\/-]*[\w+#%]", text.lower())


def _key(text: str) -> str:
    """The same request in slightly different words: "please open Spotify" is "open spotify".
    Numbers and names count, so "volume 30" never runs the recipe for "volume 50"."""
    return " ".join(w for w in _words(polite.bare(text).lower()) if w not in FILLER)


def retired(recipe: dict) -> bool:
    return recipe["failed"] >= RETIRE


# ---- learning -------------------------------------------------------------------------------

def _steps(text: str, trace: list[tuple[str, dict, str]], reply: str = "") -> list[list] | None:
    """The steps worth repeating from what the AI did, or None if this job isn't safe to replay."""
    trace = [t for t in trace if not t[2].startswith("error: invalid arguments")  # the AI corrected itself
             and not (t[0] == "plan" and t[2].startswith("go ahead."))]  # you agreed to all of it
    if not trace or UNSTABLE.search(text.lower()) or any(r.startswith(("error", tasks.CHANGED)) for _, _, r in trace):
        return None
    if len(trace) == 1 and _more_than(text, reply, *trace[0]):
        return None
    asked, seen, steps = f" {' '.join(_words(text))} ", "", []
    for i, (name, args, result) in enumerate(trace):
        if name in LOOKUPS:
            later = json.dumps([a for n, a, _ in trace[i + 1:] if n in ACTS], ensure_ascii=False).lower()
            if not any(json.dumps(line, ensure_ascii=False)[1:-1].lower() in later for line in _found(result)):
                return None  # what it found was the answer itself
            seen += "\n" + result.lower()
            continue
        # what he carried is gone by the next time
        if name not in ACTS or tools.risk_of(name, args) == "sensitive" or args.get("action") in LOOKS or carry.marked(args):
            return None
        if name == "set_timer" and float(args.get("minutes", 0)) not in map(float, MINUTES.findall(text)):
            return None  # "at 8 pm" is another number of minutes tomorrow
        for key, value in args.items():
            said = f" {' '.join(_words(str(value)))} " in asked
            if key in PLACES and name != "compose" and not said and str(value).lower() not in seen:
                return None
            if key in WORDS and name != "open_app" and value and not said:
                return None
            if key == "url" and not set(re.findall(r"\w{3,}", str(value).lower())) & set(re.findall(r"\w{3,}", asked)):
                return None
        steps.append([name, args])
    return steps or None


def _more_than(text: str, reply: str, name: str, args: dict, result: str) -> bool:
    """You asked for more than this one step, or the answer told you more than that it's done."""
    if name not in ACTS or MORE_THAN_A_STEP.search(text.lower()) or verify.OPEN_ABOUT_IT.search(reply):
        return True
    step = {w[:4] for w in _words(f"{tools.TOOLS[name]['describe'](args)} {result}")}
    if not {w[:4] for w in _key(text).split()} - {w[:4] for v in args.values() for w in _words(str(v))}:
        return True  # just a name: what to do with it came from the conversation
    new = [w for w in _words(reply) if w[:4] not in step | {w[:4] for w in _words(text)}]
    return any(re.search(r"\d", w) for w in new) or sum(len(w) > 3 for w in new) > 2


def _found(result: str) -> list[str]:
    """The files a lookup named, one per line, without the "(match 0.8):" after it."""
    lines = (re.sub(r" \(match [\d.]+\):$", "", line.strip()) for line in result.splitlines())
    return [line for line in lines if re.match(r"[a-zA-Z]:\\", line)]


def keep(name: str, steps: list[list]) -> bool:
    """Save steps you showed Toby (showme.py), to run when you say `name`. False: not a usable name."""
    key = _key(name)
    if not key or len(name) > 80 or private.quiet():
        return False
    with _lock:
        old = saved().get(key)
        _save({**saved(), key: {"text": name, "steps": steps, "worked": 0, "failed": 0, "last": time.time(), "shown": True}})
    buddy.record(f"saving the steps for '{name}'", lambda: _put_back(key, old), tool="recipes")
    return True


def _put_back(key: str, old: dict | None) -> None:
    with _lock:
        data = saved()
        data.pop(key, None)
        _save({**data, key: old} if old else data)


def learn(text: str, trace: list[tuple[str, dict, str]], reply: str = "") -> None:
    """The AI just finished this request, with these (tool, arguments, result) steps, and said `reply`."""
    key = _key(text)
    if not key or private.quiet():
        return
    steps = _steps(text, trace, reply)
    with _lock:
        data = saved()
        old = data.get(key)
        if old and old.get("shown"):  # you showed how; only you change that
            return
        if old and steps == old["steps"]:
            old["last"] = time.time()
        elif steps:
            data[key] = {"text": text.strip(), "steps": steps, "worked": 1, "failed": 0, "last": time.time()}
        elif old and trace:  # it takes something else now, so the old way is out of date
            del data[key]
        else:
            return
        _save(data)


def correct(text: str, said: str, trace: list[tuple[str, dict, str]]) -> None:
    """You corrected what Toby did for this request, and these steps were the right ones."""
    key = _key(text)
    if not key or private.quiet() or UNSTABLE.search(text.lower()):  # "open it" is something else next time
        return
    did = [tools.TOOLS[name]["describe"](args) for name, args, result in trace
           if name in ACTS and not result.startswith("error")]  # so never the text of a message
    if not did and UNSTABLE.search(said.lower()):  # "the other one" alone says nothing later
        return
    with _lock:
        fixes = config.cached_json(FIXES_FILE)
        fixes = {**{k: v for k, v in fixes.items() if k != key}, key: {"text": text, "said": said[:300], "did": "; ".join(did)[:300]}}
        config.write_file(FIXES_FILE, json.dumps({k: fixes[k] for k in list(fixes)[-KEEP:]}, indent=1, ensure_ascii=False))
        data = saved()
        if key in data and not data[key].get("shown"):  # it did the wrong thing
            _save({k: v for k, v in data.items() if k != key})
    buddy.record(f"learning what you mean by '{text[:60]}'", tool="recipes", changed=False)


def meant(text: str) -> str:
    """What to tell the AI if you corrected this very request before, else ""."""
    fix = config.cached_json(FIXES_FILE).get(_key(text))
    if not fix:
        return ""
    did = f" What was right then: {fix['did']}." if fix["did"] else ""
    return f"(When I said this before, you got it wrong and I told you: \"{fix['said']}\".{did})"


# ---- using one ---------------------------------------------------------------------------------

def find(text: str, repeat: bool = False) -> tuple[str, dict] | None:
    """(key, recipe) for this request. repeat: you said "do that again", so right after is fine."""
    key = _key(text)
    recipe = saved().get(key)
    if not recipe or retired(recipe) or any(name not in tools.TOOLS or carry.marked(args) for name, args in recipe["steps"]):
        return None  # a mark can only be there by hand: what he carries now has nothing to do with it
    if not repeat and not recipe.get("shown") and time.time() - recipe["last"] < AGAIN:
        return None
    return key, recipe


def count(key: str, ok: bool) -> None:
    with _lock:
        data = saved()
        if key in data and not private.quiet():
            changed = {**data[key], "last": time.time()}
            changed["worked" if ok else "failed"] += 1
            _save({**data, key: changed})


def delete(key: str) -> None:
    with _lock:
        data = saved()
        gone = data.pop(key)
        _save(data)
    buddy.record(f"forgetting how to do '{gone['text'][:60]}'", lambda: _save({**saved(), key: gone}), tool="recipes")
