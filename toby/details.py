"""What exactly will happen if you say yes: who, which text, how much, and what gets pressed.

The question itself is one sentence, and long texts are cut in it. rows() gives everything,
straight from the arguments the step will run with, so what you read is what happens.
"""

from __future__ import annotations

import re

from . import tools

LABELS = {"to": "To", "cc": "Cc", "bcc": "Bcc", "chat": "To", "body": "Text", "message": "Text", "draft": "Already in the box"}
BUTTONS = {"gmail_send": "Send", "tell_claude": "Send", "run_command": "Run, in PowerShell",
           "power": {"shutdown": "Shut down", "restart": "Restart", "sign_out": "Sign out", "sleep": "Sleep"}}
REPLIES = {"reply_here", "message_contact", "send_file"}
SHORT = 70  # letters of a question that every view has room for
SPOKEN_FOR = {"press_enter", "send", "box"}  # the Button row says it; box is only a number
NUMBER = r"\d(?:[\d.,]*\d)?"
MONEY = re.compile(rf"(?<!\w)(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)\s*{NUMBER}|{NUMBER}\s*(?:€|EUR\b|USD\b|rupees|dollars|euros?|pounds)")


def rows(name: str, args: dict) -> list[tuple[str, str]]:
    """[(label, value)], complete: nothing is cut here. For a step that can be undone, only what
    the question doesn't already say."""
    given = {k: v for k, v in args.items() if k not in SPOKEN_FOR}
    win = given.pop("win", None)
    if win:
        given["window"] = tools.shown_as(win)
    if name in REPLIES:
        unsure = f"{given.pop('chat', '')} (you said so; I can't see which chat is open)"
        given = {"to": given.pop("to", "") or unsure, **given}  # who comes first
    if name == "click_button" and given.get("path"):
        given["button"] = " › ".join(given.pop("path"))  # the names as the app shows them
    if name.startswith("gmail_"):
        from .connectors import gmail

        given.update({k: ", ".join(gmail._addresses(str(given[k]))) or given[k] for k in ("to", "cc", "bcc") if given.get(k)})
    out = []
    for key, value in given.items():
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            value = "\n".join(value)
        if isinstance(value, bool) or not isinstance(value, (str, int, float)) or value == "":
            continue
        out.append((LABELS.get(key, key.replace("_", " ").capitalize()), str(value)))
    money = list(dict.fromkeys(m[0].strip() for label, value in out if label in ("Text", "Subject") for m in MONEY.finditer(value)))
    if money:
        out.append(("Amount", ", ".join(money)))
    button = BUTTONS.get(name, "")
    if isinstance(button, dict):
        button = button.get(args.get("action"), "")
    if name == "type_into" and args.get("press_enter") and not args.get("box"):
        button = "Enter, which sends it in most apps"
    if name in REPLIES and args.get("send") is not False:
        button = "Send"
    if button:
        out.append(("Button", button))
    if tools.risk_of(name, args) != "sensitive":
        said = tools.TOOLS[name]["describe"](args).lower()
        out = [(label, value) for label, value in out if value.lower() not in said]
    return out


# ---- an OK for the rest of the task ----------------------------------------------------------

def rest_ok(name: str, args: dict) -> bool:
    """Whether you may say yes to all steps like this one in the task: only when it's low-risk, and
    not when it picks its window as it runs, because then only the question shows where it goes."""
    return name in tools.TOOLS and tools.risk_of(name, args) == "write" and not tools.TOOLS[name].get("prepare")


def covered(task, name: str, args: dict) -> bool:
    """You already OK'd this kind of step for the rest of this task. A riskier call of the same skill still asks."""
    return bool(task) and name in task.allowed and rest_ok(name, args)


def repeat(name: str, args: dict) -> tuple | None:
    """What one yes covers for the rest of the task, although it always asks: this very command, or a picture of this very
    window. None for all the others: paying, posting or deleting twice is something you say yes to twice."""
    if name == "run_command":
        return name, args.get("command")
    if name == "look_at_window" and args.get("win"):
        return name, args["win"].hwnd, args["win"].title
    return None


# Commands that only read, word for word. Any other one is asked about every time: no list could name all that change something.
JUST_READS = re.compile(r"ipconfig(?: /all)?|systeminfo|whoami|hostname|getmac|driverquery|git (?:status|log|branch)|pip list|winget list|"
                        r"get-(?:computerinfo|psdrive|location|netipaddress|netadapter|netipconfiguration)|"
                        r"(?:python|node|npm|git|java|pip) (?:--version|-v)|"
                        r"(?:dir|ls|get-childitem|tree|ping|tracert|nslookup|test-connection|netstat)(?: [\w .:/\\-]+)?", re.I | re.A)


def for_good(name: str, args: dict) -> str:
    """What one yes covers from then on, until you forget it in /settings: this very command. "" for all the others:
    a picture of the same app can show something else next time."""
    from . import tasks

    task = tasks.current()
    if task and task.afar:  # from your phone, a command always needs a yes at the PC
        return ""
    command = args.get("command", "") if name == "run_command" else ""
    return f"{name}: {command}" if JUST_READS.fullmatch(command) else ""


# ---- for the screen: a question that is waiting (overlay.confirm) ------------------------------

def of(entry: dict) -> list[tuple[str, str]]:
    """The details of a waiting question. For a plan or a rule: what its steps would do with, as far as the list of steps
    in the question doesn't say it."""
    name, args = entry.get("tool", ""), entry.get("args") or {}
    if name not in tools.TOOLS:
        return []
    steps = args.get("calls") if name == "plan" else (args.get("rule") or {}).get("steps") if name == "automation" else None
    shown = entry.get("question", "").lower()
    return ([] if name == "plan" else rows(name, args)) + [
        (f"Step {n}: {label}", value) for n, step in enumerate(steps or [], 1) for label, value in rows(step["tool"], step["args"])
        if label != "Button" and value.lower() not in shown]


def may_ok_rest(entry: dict | None) -> bool:
    return bool(entry and entry.get("of") and rest_ok(entry["tool"], entry["args"]))


def must_read(entry: dict) -> bool:
    """A step that can't be undone, whose question on one short line leaves something out. A small view
    then offers a look at the details instead of a yes."""
    name, question = entry.get("tool", ""), entry.get("question", "")
    if name not in tools.TOOLS or tools.risk_of(name, entry.get("args") or {}) != "sensitive":
        return False
    return any(len(question) > SHORT or value not in question for label, value in of(entry) if label != "Button")
