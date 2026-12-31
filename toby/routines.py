"""Your routines: jobs you showed Toby once (showme.py) or that he learned (recipes.py), for you to look at and change.

    "my routines"                              → which there are
    "what does export the report do"           → its steps, one per line
    "try export the report without doing it"   → looks whether the buttons are there; presses nothing
    "remove step 2 from export the report"     → changed, with undo
    "delete the routine export the report"     → gone, with undo

A routine never presses a button that sends, submits or pays. It gets everything ready, stops there and says so (stops_at).
"""

from __future__ import annotations

import re
import time

from . import buddy, private, recipes, tools

SENDS = re.compile(r"\b(?:send|resend|post|publish|share|submit|turn in|hand in|reply|tweet|comment|apply|call|upload|go live|buy|pay|order"
                   r"|check ?out|purchase|subscribe|transfer|donate)\b", re.I)
_CALLED = r"(?:the |my )?(?:routine |steps (?:of|for) )?(?:called |named )?[\"“']?(?P<name>.+?)[\"”']?(?: routine)?"
LIST = re.compile(r"(?:(?:show|list|what are|which are) (?:me )?)?(?:all )?my routines|(?:what|which) routines (?:do i have|are there|do you know)")
SHOW = re.compile(rf"(?:what does {_CALLED} do(?: exactly)?|(?:show|tell) me (?:the )?(?:steps (?:of|for|in)|routine) (?P<b>.+))")
TRY = re.compile(rf"(?:(?:try|test|check) {_CALLED} without (?:doing|pressing|running|clicking) (?:it|anything)|(?:dry run|test run)(?: of| for)? (?P<b>.+))")
CUT = re.compile(rf"(?:remove|delete|skip|drop|leave out) step (?P<n>\d+) (?:from|of|in) {_CALLED}")
DELETE = re.compile(r"(?:delete|forget|remove) (?:the |my )?(?:routine|steps (?:of|for)) (?P<name>.+)|(?:delete|forget|remove) (?:the |my )?(?P<b>.+) routine")


def stops_at(name: str, args: dict) -> str:
    """The button of this step that sends, submits or pays; "" if there is none."""
    path = re.split(r"\s*[>›→]\s*", args.get("button", "")) if name == "click_button" else []
    return next((b for b in path if SENDS.search(b)), "")


def ready(button: str, left: int) -> str:
    """What a routine says when it stops before that button."""
    return (f"Everything is ready. I stopped before “{button}”: look it over, then press it yourself."
            + (f" After that {left} step{'s are' if left > 1 else ' is'} left." if left else ""))


def _find(name: str) -> tuple[str, dict] | None:
    key = recipes._key(name.strip(" \"'“”"))
    return (key, recipes.saved()[key]) if key in recipes.saved() else None


def _say(name: str, args: dict) -> str:
    return tools.TOOLS[name]["describe"](args) if name in tools.TOOLS else f"{name} (I can't do that any more)"


def show(recipe: dict) -> str:
    out = [f"“{recipe['text']}” has {len(recipe['steps'])} step{'s' * (len(recipe['steps']) != 1)}:"]
    for n, (name, args) in enumerate(recipe["steps"], 1):
        out.append(f"{n}. {_say(name, args)}" + (" (I stop before this one)" if stops_at(name, args) else ""))
    return "\n".join(out)


def test(recipe: dict) -> str:
    """Look whether it would work now. Presses, opens and changes nothing."""
    from .core import friendly

    out, after = [f"I only looked, and did nothing. “{recipe['text']}”:"], False
    for n, (name, args) in enumerate(recipe["steps"], 1):
        if stops_at(name, args):
            out.append(f"{n}. {_say(name, args)}: here I'd stop, and you press it.")
            break
        if name != "click_button":
            word = "I'd do this" if name in tools.TOOLS else "this can't work"
        else:
            try:
                tools._prepare_click({k: v for k, v in args.items() if k != "shown"})  # "shown" waits for a slow app
                word = "the button is there"
            except Exception as exc:  # an app that doesn't answer counts as not there
                word = "not there yet; it may come with the step before" if after else f"this wouldn't work now ({friendly(exc)})"
        out.append(f"{n}. {_say(name, args)}: {word}.")
        after = True
    return "\n".join(out)


def _change(key: str, new: dict | None, what: str) -> None:
    old = recipes.saved()[key]
    recipes._put_back(key, new)
    buddy.record(what, lambda: recipes._put_back(key, old), tool="recipes")


def understand(t: str) -> str | None:
    """The answer to one of the lines above (normalized text), or None. Only for names Toby knows: "delete the football routine"
    may be about something else."""
    if LIST.fullmatch(t):
        have = sorted(recipes.saved().values(), key=lambda r: (not r.get("shown"), -r["last"]))
        return ("You have no routines yet. Turn on Show me once in the settings, and show me a job." if not have else
                f"{len(have)} routine{'s' * (len(have) != 1)}: " + ", ".join(f"“{r['text']}”" for r in have[:10]) + (", and more on the Skills page" if len(have) > 10 else "")
                + ". Ask \"what does … do\" to see the steps.")
    for pattern, act in ((CUT, "cut"), (SHOW, "show"), (TRY, "try"), (DELETE, "delete")):
        m = pattern.fullmatch(t)
        found = _find(m.groupdict().get("b") or m["name"]) if m else None
        if not found:
            continue
        key, recipe = found
        if act == "show":
            return show(recipe)
        if act == "try":
            return test(recipe)
        if private.quiet():
            return private.NO
        if act == "delete" or len(recipe["steps"]) == 1:
            if act == "cut":
                return "That's its only step. Say \"delete the routine\" with its name if you don't need it."
            _change(key, None, f"deleting the routine '{recipe['text'][:60]}'")
            return f"“{recipe['text']}” is deleted. \"Undo that\" brings it back."
        n = int(m["n"])
        if not 1 <= n <= len(recipe["steps"]):
            return f"It has {len(recipe['steps'])} steps, so there is no step {n}."
        gone = recipe["steps"][n - 1]
        _change(key, {**recipe, "steps": [s for i, s in enumerate(recipe["steps"], 1) if i != n], "shown": True, "last": time.time()},
                f"taking a step out of '{recipe['text'][:60]}'")
        return f"Step {n} is out: {_say(*gone)}. " + show(recipes.saved()[key])
    return None
