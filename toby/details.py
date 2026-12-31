"""What exactly will happen if you say yes: who, which text, how much, and what gets pressed.

The question itself is one sentence, and long texts are cut in it. rows() gives everything,
straight from the arguments the step will run with, so what you read is what happens.
"""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from dataclasses import dataclass, replace

from . import carry, tools

LABELS = {"to": "To", "cc": "Cc", "bcc": "Bcc", "chat": "To", "body": "Text", "message": "Text", "draft": "Already in the box"}
BUTTONS = {"gmail_send": "Send", "github_issue": "Submit", "github_comment": "Comment", "slack_send": "Send", "teams_send": "Send", "outlook_send": "Send", "onedrive_fetch": "Save", "drive_share": "Share", "tell_claude": "Send", "run_command": "Run, in PowerShell",
           "power": {"shutdown": "Shut down", "restart": "Restart", "sign_out": "Sign out", "sleep": "Sleep"}}
REPLIES = {"reply_here", "message_contact", "send_file", "send_to_phone"}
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
    if name.startswith(("gmail_", "outlook_")):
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


# ---- your yes ----------------------------------------------------------------------------------

OK_LASTS = 15 * 60  # seconds a yes counts, and how old a question may get before a yes to it is asked again
_run = uuid.uuid4().hex  # new at every start and never saved, so no yes outlives a restart


@dataclass(frozen=True)
class OK:
    """Your yes. It counts for this task as it is now, this skill with this account, and exactly what you saw, until it ends."""
    task: int
    changes: int  # how often you had changed the task by then
    skill: str
    account: str
    what: str  # who, which text, how much ... as a fingerprint, so no message is kept in here
    run: str
    ends: float

    def holds(self, task, name: str, seen) -> bool:
        """seen: the details of the step that wants to run now, as in ok_for()."""
        return time.monotonic() < self.ends and replace(ok_for(task, name, seen), ends=self.ends) == self


def ok_for(task, name: str, seen) -> OK:
    """What a yes to this question covers. Make it before you ask: the end time counts from then.
    seen: the step's args, or a part of them that stands for all of it (repeat()), or "" for every step of this skill."""
    seen = sorted(seen.items()) if isinstance(seen, dict) else seen
    return OK(task.id if task else 0, len(task.changes) if task else 0, name, _account(name),
              hashlib.sha256(repr(seen).encode("utf-8", "replace")).hexdigest(), _run, time.monotonic() + OK_LASTS)


def _account(name: str) -> str:
    """Whose account a skill works in: another sign-in is another account. "" when it needs none."""
    from .connectors import every, vault

    owner = next((c.name for c in every() if name in c.tools), "")
    signed_in = owner and vault.sign_in(owner)
    return hashlib.sha256((signed_in.get("id") or signed_in["refresh_token"]).encode()).hexdigest() if signed_in else ""


def end_all() -> None:
    """Every yes so far is over: he goes private, or someone else may be at the PC. Any thread."""
    global _run
    _run = uuid.uuid4().hex


# ---- an OK for the rest of the task ----------------------------------------------------------

def rest_ok(name: str, args: dict) -> bool:
    """Whether you may say yes to all steps like this one in the task: only when it's low-risk, and
    not when it picks its window as it runs, because then only the question shows where it goes."""
    return name in tools.TOOLS and tools.risk_of(name, args) == "write" and not tools.TOOLS[name].get("prepare")


def covered(task, name: str, args: dict) -> bool:
    """You already OK'd this kind of step for the rest of this task. A riskier call of the same skill still asks."""
    return bool(task) and rest_ok(name, args) and any(ok.holds(task, name, "") for ok in list(task.allowed))


def ok_rest(task, name: str) -> None:
    """You said yes to more steps of this skill in this task."""
    task.allowed.add(ok_for(task, name, ""))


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

    if tasks.from_afar():  # from your phone, a command always needs a yes at the PC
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
    """A step that can't be undone or hands on something from another app, whose question on one short line leaves something out. A small view
    then offers a look at the details instead of a yes."""
    name, question = entry.get("tool", ""), entry.get("question", "")
    if name not in tools.TOOLS or tools.risk_of(name, entry.get("args") or {}) != "sensitive" and carry.TAKEN not in question:
        return False
    return any(len(question) > SHORT or value not in question for label, value in of(entry) if label != "Button")
